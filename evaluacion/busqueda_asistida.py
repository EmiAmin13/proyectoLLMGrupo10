"""Búsqueda asistida (fase B1 de PLAN_V2.md): ¿el cliente encuentra lo que necesita aunque no sepa
cómo se llama?

Mide sobre `evaluacion/conjuntos/busqueda_necesidades.yaml`, contra el catálogo de AMN_CATALOGO_DB:

  --validar   cada pedido tiene al menos un producto con stock que lo resuelve (si no, el pedido
              está mal escrito o el catálogo no lo tiene: no sirve para evaluar).
  --sin-llm   Recall@5 de `buscar_productos` sola, en dos versiones:
                · consulta: con los argumentos que mandaría un vendedor que conoce el catálogo;
                · literal:  con el texto del cliente tal cual (lo que haría el buscador de la página).
              Si «consulta» falla, el problema es del catálogo o de la búsqueda, no del agente.
  (por defecto) el agente completo, hasta 3 turnos por pedido. Si el agente pregunta, el cliente
              simulado contesta con `respuesta` (o con «mostrame opciones» si el pedido era claro).

Uso:
  uv run python -m evaluacion.busqueda_asistida --validar
  uv run python -m evaluacion.busqueda_asistida --sin-llm
  uv run python -m evaluacion.busqueda_asistida [salida.json] [--modelo local|gemini]
                                                [--repeticiones N] [--solo id1,id2]

Salida por defecto: evaluacion/resultados/busqueda_asistida_<modelo|sin_llm>.json
"""
import json
import re
import sqlite3
import statistics
import sys
import tempfile
import time
import traceback
from collections import defaultdict
from pathlib import Path
from uuid import uuid4

import yaml

CONJUNTO = Path(__file__).parent / "conjuntos" / "busqueda_necesidades.yaml"
RESULTADOS = Path(__file__).parent / "resultados"
MAX_TURNOS = 3
K = 5
# Tools cuyos resultados se dibujan como tarjetas de producto en la interfaz.
TOOLS_CON_TARJETAS = {"buscar_productos", "buscar_pieza_armado", "obtener_producto", "siguiente_paso_armado"}
SIN_RESPUESTA = "No sé bien, mostrame opciones que sirvan"


# ---------------------------------------------------------------------------
# Conjunto y juez
# ---------------------------------------------------------------------------

def cargar_conjunto(ruta: Path = CONJUNTO) -> list[dict]:
    """Lee los pedidos y verifica que tengan los campos obligatorios."""
    casos = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    ids = set()
    for c in casos:
        faltan = {"id", "grupo", "pedido", "debe_preguntar", "sirve", "consulta"} - set(c)
        if faltan:
            raise ValueError(f"Al pedido {c.get('id')!r} le faltan campos: {sorted(faltan)}")
        desconocidas = set(c["sirve"]) - {"nombre", "alguno", "excluye", "origen"}
        if desconocidas:   # p. ej. `no:`, que YAML lee como False
            raise ValueError(f"El pedido {c['id']!r} tiene claves desconocidas en `sirve`: {desconocidas}")
        if c["debe_preguntar"] and not c.get("respuesta"):
            raise ValueError(f"El pedido {c['id']!r} debe preguntar pero no tiene `respuesta`")
        if c["id"] in ids:
            raise ValueError(f"Id repetido: {c['id']!r}")
        ids.add(c["id"])
    return casos


def sirve(criterio: dict, nombre: str, origen: str = "") -> bool:
    """¿Un producto con este nombre y categoría de la tienda resuelve el pedido?"""
    nombre = " ".join(nombre.split())
    if criterio.get("origen") and origen.strip() not in [o.strip() for o in criterio["origen"]]:
        return False
    if not all(re.search(p, nombre, re.IGNORECASE) for p in criterio.get("nombre", [])):
        return False
    if criterio.get("alguno") and not any(re.search(p, nombre, re.IGNORECASE) for p in criterio["alguno"]):
        return False
    return not any(re.search(p, nombre, re.IGNORECASE) for p in criterio.get("excluye", []))


class Juez:
    """Decide con el catálogo (no con lo que dice el modelo) si un código resuelve un pedido."""

    def __init__(self, ruta_db: Path):
        self._conn = sqlite3.connect(str(ruta_db))
        self._productos = {
            codigo: {"nombre": nombre, "origen": origen or "", "stock": stock}
            for codigo, nombre, origen, stock in self._conn.execute(
                "SELECT codigo, nombre, categoria_origen, stock FROM productos")
        }

    def sirve(self, caso: dict, codigo: str) -> bool:
        p = self._productos.get(codigo)
        return bool(p) and sirve(caso["sirve"], p["nombre"], p["origen"])

    def que_sirven(self, caso: dict, solo_con_stock: bool = True) -> list[str]:
        return [c for c, p in self._productos.items()
                if (p["stock"] > 0 or not solo_con_stock) and sirve(caso["sirve"], p["nombre"], p["origen"])]


def ruta_catalogo() -> Path:
    from mcp_tienda.config import ruta_catalogo_db
    return ruta_catalogo_db()


# ---------------------------------------------------------------------------
# Validación del conjunto
# ---------------------------------------------------------------------------

def validar(casos: list[dict], juez: Juez) -> list[dict]:
    filas = []
    for c in casos:
        con_stock = juez.que_sirven(c)
        filas.append({"id": c["id"], "con_stock": len(con_stock), "total": len(juez.que_sirven(c, False)),
                      "ejemplos": [juez._productos[x]["nombre"] for x in con_stock[:3]]})
    return filas


# ---------------------------------------------------------------------------
# Nivel 1: la tool sola
# ---------------------------------------------------------------------------

def recall_tool(casos: list[dict], cliente, juez: Juez) -> list[dict]:
    """Por pedido: ¿algún producto útil en los primeros K resultados? Con la consulta ideal y literal."""
    filas = []
    for c in casos:
        fila = {"id": c["id"], "grupo": c["grupo"]}
        for modo, args in (("consulta", c["consulta"]), ("literal", {"texto": c["pedido"]})):
            _, datos = cliente.llamar_json("buscar_productos", **args, limite=K)
            codigos = [p["codigo"] for p in (datos or {}).get("productos", [])][:K]
            fila[modo] = any(juez.sirve(c, x) for x in codigos)
            fila[f"{modo}_codigos"] = codigos
        filas.append(fila)
    return filas


# ---------------------------------------------------------------------------
# Nivel 2: el agente completo
# ---------------------------------------------------------------------------

def _hizo_pregunta(textos: list[str], hubo_botones: bool) -> bool:
    return hubo_botones or any("?" in t for t in textos)


def correr_pedido(agente, caso: dict, juez: Juez) -> dict:
    """Una conversación de hasta MAX_TURNOS. Termina apenas aparece una tarjeta útil."""
    from agente import afirmaciones_sin_respaldo, montos_sin_respaldo, saved_state, stream_turn

    config = {"configurable": {"thread_id": str(uuid4())}}
    turnos, mensaje, turno_util, error = [], caso["pedido"], None, None
    inicio_total = time.perf_counter()
    for n in range(1, MAX_TURNOS + 1):
        inicio = time.perf_counter()
        llamadas, textos, mostrados, botones, opciones = {}, [], [], False, []
        try:
            for ev in stream_turn(mensaje, config, n, agente):
                if ev["tipo"] == "llamada":
                    llamadas[ev["id"]] = ev["nombre"]
                elif ev["tipo"] == "texto":
                    textos.append(ev["texto"])
                elif ev["tipo"] == "resultado" and isinstance(ev.get("datos"), dict):
                    datos, tool = ev["datos"], llamadas.get(ev["id"], "")
                    if tool in TOOLS_CON_TARJETAS:
                        mostrados += [p["codigo"] for p in datos.get("productos") or []]
                        if datos.get("producto"):
                            mostrados.append(datos["producto"]["codigo"])
                    if "opciones" in datos:
                        botones, opciones = True, datos.get("opciones") or []
                        textos.append(f"[PREGUNTA] {datos.get('pregunta', '')} {opciones}")
        except Exception as e:  # noqa: BLE001
            error = f"{type(e).__name__}: {e}"
            traceback.print_exc()
        utiles = [x for x in mostrados if juez.sirve(caso, x)]
        turnos.append({"usuario": mensaje, "tools": list(llamadas.values()), "respuesta": "\n".join(textos),
                       "mostrados": mostrados, "utiles": utiles, "pregunto": _hizo_pregunta(textos, botones),
                       "segundos": round(time.perf_counter() - inicio, 1)})
        if utiles and turno_util is None:
            turno_util = n
        if error or turno_util:
            break
        # Lo que contesta el cliente simulado: su respuesta si la tiene; si no, que le muestren opciones.
        mensaje = caso.get("respuesta") or SIN_RESPUESTA
    mensajes = saved_state(config, agente).get("messages", [])
    primero = turnos[0]
    tools_todas = [t for x in turnos for t in x["tools"]]
    return {
        "id": caso["id"], "grupo": caso["grupo"], "debe_preguntar": caso["debe_preguntar"],
        "encontro": turno_util is not None,
        "turno_util": turno_util,
        # «Preguntó primero»: en el primer turno preguntó y no mostró productos todavía.
        "pregunto_primero": primero["pregunto"] and not primero["mostrados"],
        "uso_guia": "consultar_caracteristicas" in tools_todas,
        "montos_sin_respaldo": len(montos_sin_respaldo(mensajes)),
        "afirmaciones_sin_respaldo": len(afirmaciones_sin_respaldo(mensajes)),
        "llamadas_tools": len(tools_todas),
        "segundos": round(time.perf_counter() - inicio_total, 1),
        "error": error,
        "turnos": turnos,
    }


# ---------------------------------------------------------------------------
# Resumen
# ---------------------------------------------------------------------------

def _tasa(valores: list[bool]) -> float | None:
    return round(sum(valores) / len(valores), 3) if valores else None


def resumen_agente(filas: list[dict]) -> dict:
    """Métricas de la sección 0.4 de PLAN_V2.md sobre una repetición."""
    ambiguos = [f for f in filas if f["debe_preguntar"]]
    claros = [f for f in filas if not f["debe_preguntar"]]
    turnos = [f["turno_util"] for f in filas if f["turno_util"]]
    por_grupo = defaultdict(list)
    for f in filas:
        por_grupo[f["grupo"]].append(f["encontro"])
    return {
        "pedidos": len(filas),
        "encontro": _tasa([f["encontro"] for f in filas]),
        "pregunta_cuando_hace_falta": _tasa([f["pregunto_primero"] for f in ambiguos]),
        "pregunta_de_mas": _tasa([f["pregunto_primero"] for f in claros]),
        "mediana_turnos_hasta_util": statistics.median(turnos) if turnos else None,
        "uso_guia": _tasa([f["uso_guia"] for f in filas]),
        "montos_sin_respaldo": sum(f["montos_sin_respaldo"] for f in filas),
        "afirmaciones_sin_respaldo": sum(f["afirmaciones_sin_respaldo"] for f in filas),
        "errores": sum(1 for f in filas if f["error"]),
        "llamadas_tools_media": round(statistics.mean(f["llamadas_tools"] for f in filas), 2) if filas else None,
        "segundos_p50": statistics.median(f["segundos"] for f in filas) if filas else None,
        "encontro_por_grupo": {g: _tasa(v) for g, v in sorted(por_grupo.items())},
    }


def media_y_desvio(resumenes: list[dict]) -> dict:
    """Media ± desvío de cada métrica numérica entre repeticiones."""
    salida = {}
    for clave in resumenes[0]:
        valores = [r[clave] for r in resumenes if isinstance(r.get(clave), (int, float))]
        if len(valores) == len(resumenes):
            salida[clave] = {"media": round(statistics.mean(valores), 3),
                             "desvio": round(statistics.stdev(valores), 3) if len(valores) > 1 else 0.0}
    return salida


def resumen_tool(filas: list[dict]) -> dict:
    por_grupo = defaultdict(lambda: {"consulta": [], "literal": []})
    for f in filas:
        por_grupo[f["grupo"]]["consulta"].append(f["consulta"])
        por_grupo[f["grupo"]]["literal"].append(f["literal"])
    return {
        "pedidos": len(filas),
        f"recall@{K}_consulta": _tasa([f["consulta"] for f in filas]),
        f"recall@{K}_literal": _tasa([f["literal"] for f in filas]),
        "por_grupo": {g: {m: _tasa(v) for m, v in d.items()} for g, d in sorted(por_grupo.items())},
        "fallan_con_consulta": [f["id"] for f in filas if not f["consulta"]],
    }


# ---------------------------------------------------------------------------
# Programa
# ---------------------------------------------------------------------------

def _argumento(args: list[str], nombre: str, defecto=None):
    return args[args.index(nombre) + 1] if nombre in args else defecto


def main():
    args = sys.argv[1:]
    casos = cargar_conjunto()
    solo = _argumento(args, "--solo")
    if solo:
        casos = [c for c in casos if c["id"] in set(solo.split(","))]
    juez = Juez(ruta_catalogo())
    salida_arg = Path(args[0]) if args and not args[0].startswith("--") else None

    if "--validar" in args:
        filas = validar(casos, juez)
        for f in filas:
            marca = "OK " if f["con_stock"] else "SIN"
            print(f"{marca} {f['id']:<26} con stock {f['con_stock']:>3} / {f['total']:>3}  {f['ejemplos'][:2]}")
        malos = [f["id"] for f in filas if not f["con_stock"]]
        print(f"\n{len(filas) - len(malos)}/{len(filas)} pedidos con al menos un producto útil con stock.")
        sys.exit(1 if malos else 0)

    RESULTADOS.mkdir(parents=True, exist_ok=True)
    if "--sin-llm" in args:
        from mcp_tienda.cliente import ClienteTienda
        cliente = ClienteTienda()
        try:
            filas = recall_tool(casos, cliente, juez)
        finally:
            cliente.cerrar()
        resultado = {"catalogo": str(ruta_catalogo()), "resumen": resumen_tool(filas), "pedidos": filas}
        destino = salida_arg or RESULTADOS / "busqueda_asistida_sin_llm.json"
        destino.write_text(json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(resultado["resumen"], ensure_ascii=False, indent=1))
        return

    from agente import crear_agente, crear_checkpointer
    from model import get_model

    opcion = _argumento(args, "--modelo", "local")
    repeticiones = int(_argumento(args, "--repeticiones", "1"))
    destino = salida_arg or RESULTADOS / f"busqueda_asistida_{opcion}.json"
    agente = crear_agente(modelo=get_model(opcion=opcion),
                          checkpointer=crear_checkpointer(Path(tempfile.mkdtemp()) / "m.db"))
    corridas = []
    for r in range(1, repeticiones + 1):
        filas = []
        for c in casos:
            print(f"== [rep {r}] {c['id']}", flush=True)
            fila = correr_pedido(agente, c, juez)
            print(f"   encontró={fila['encontro']} turno={fila['turno_util']} "
                  f"preguntó={fila['pregunto_primero']} ({fila['segundos']}s)", flush=True)
            filas.append(fila)
            parcial = {"modelo": opcion, "catalogo": str(ruta_catalogo()),
                       "corridas": corridas + [{"repeticion": r, "resumen": resumen_agente(filas), "pedidos": filas}]}
            destino.write_text(json.dumps(parcial, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        corridas.append({"repeticion": r, "resumen": resumen_agente(filas), "pedidos": filas})
    resultado = {"modelo": opcion, "catalogo": str(ruta_catalogo()), "corridas": corridas,
                 "media_y_desvio": media_y_desvio([c["resumen"] for c in corridas])}
    destino.write_text(json.dumps(resultado, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(resultado["media_y_desvio"] if repeticiones > 1 else corridas[0]["resumen"],
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
