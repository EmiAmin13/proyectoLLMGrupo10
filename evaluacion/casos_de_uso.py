"""Casos de uso de punta a punta: corre cada pedido de la guía (docs/GUIA_DE_USO.md) y registra
qué tools usó el agente en cada turno, la respuesta, las fuentes, los tokens y el costo.

Uso:
    uv run python -m evaluacion.casos_de_uso [salida.json] [--modelo local|gemini|api]
        [--solo id1,id2] [--repeticiones N] [--continuar]
    uv run python -m evaluacion.casos_de_uso --tabla a.json [b.json ...]

Sin salida: evaluacion/resultados/casos_de_uso_<modelo>.json. Al terminar escribe al lado la tabla
<salida>.md con tokens, costo y latencia por caso. `--tabla` solo rehace las tablas (y, con varios
JSON, la comparación entre modelos en evaluacion/resultados/comparacion_modelos.md), sin llamar a nadie.

`--continuar` reusa las repeticiones que ya estaban en el JSON sin error: si la corrida se corta
(cuota, red), al repetir el comando no se paga dos veces lo que ya se midió.

Necesita el modelo elegido, el RAG indexado y Tavily.
Turno "@1" = elegir la primera opción de la pregunta pendiente; "@auto" = repetir @1 hasta 14 veces
mientras haya pregunta pendiente (para recorrer el armado guiado).

Formato del JSON: {"_meta": {...}, "<caso>": [[turnos de la repetición 1], [turnos de la 2], ...]}.
Cada turno trae tokens_entrada, tokens_cache, tokens_salida, llamadas_modelo y costo_usd.
"""
import json
import math
import re
import statistics
import sys
import tempfile
import time
import traceback
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from agente import crear_agente, crear_checkpointer, stream_turn
from costos import MedidorDeUso, cargar_precios
from model import get_model, nombre_del_modelo

CARPETA_RESULTADOS = Path("evaluacion/resultados")
CAMPOS_DE_USO = ("tokens_entrada", "tokens_cache", "tokens_escritura_cache", "tokens_salida",
                 "llamadas_modelo", "costo_usd", "modelos_sin_precio")

CASOS = [
    # --- Capacidad 4: explicar (RAG) ---
    ("rag_gama_media", ["¿Qué es una PC de gama media?"]),
    ("rag_ups", ["¿Cómo elijo una UPS para mi PC?"]),
    ("rag_cable", ["¿Qué cable necesito para conectar la notebook al monitor?"]),
    ("rag_camara", ["¿Qué cámara me conviene para la entrada del local?"]),
    ("rag_discos", ["¿Cuál es la diferencia entre un SSD NVMe y un HDD?"]),
    ("rag_monitor", ["¿Qué monitor elijo para diseño gráfico?"]),
    ("rag_compat", ["¿Cómo sé si un procesador es compatible con una motherboard?"]),
    ("rag_actividad", ["¿Qué componente importa más para editar video?"]),
    ("rag_ups_vs_estab", ["¿Cuál es la diferencia entre una UPS y un estabilizador?"]),
    # --- Capacidad 3: interpretar uso (web + RAG) ---
    ("web_fortnite", ["¿Qué requisitos tiene Fortnite y en qué gama de PC entra?"]),
    ("web_autocad", ["¿Qué PC necesito para usar AutoCAD? Decime los requisitos."]),
    ("web_cyberpunk", ["¿Qué placa de video necesito para jugar Cyberpunk 2077?"]),
    # --- Capacidad 1: búsqueda en el catálogo ---
    ("cat_ups", ["Busco una UPS para una PC de 500 W"]),
    ("cat_hdmi", ["Necesito un cable HDMI de 2 metros"]),
    ("cat_ssd", ["Quiero un SSD de 1 TB"]),
    ("cat_camara", ["Mostrame cámaras de seguridad para exterior"]),
    ("cat_vago", ["Quiero un cable", "@1"]),
    ("cat_combo", ["¿Cómo elijo una UPS para mi PC?", "Mostrame las que tengan en stock"]),
    # --- Capacidad 2: armado ---
    ("armado_juegos", ["Quiero armar una PC para jugar", "@auto"]),
    # --- Combinados y variantes ---
    ("x_web_rag", ["Quiero jugar Fortnite. ¿Qué gama de PC necesito y qué significa esa gama?"]),
    ("x_armado_fortnite", ["Quiero armar una PC para jugar Fortnite", "@1", "@1"]),
    ("x_armado_pregunta", ["Quiero armar una PC para jugar", "@1", "¿Cuál es la diferencia entre DDR4 y DDR5?"]),
    ("x_armado_explica", ["Quiero armar una PC para jugar", "@auto", "¿Por qué elegiste esa placa de video? ¿Alcanza para 1080p?"]),
    ("x_ssd", ["Mostrame discos SSD NVMe"]),
    ("x_monitor", ["Mostrame monitores para diseño gráfico"]),
    ("x_ups", ["Mostrame UPS que sirvan para una PC de 500 W"]),
]


def correr_caso(agente, nombre, turnos, medidor: MedidorDeUso | None = None):
    """Corre los turnos de un caso en una conversación nueva. Con `medidor`, suma tokens y costo por turno."""
    medidor = medidor or MedidorDeUso()
    # El medidor va como callback: ve cada llamada al modelo sin que el agente cambie en nada.
    config = {"configurable": {"thread_id": str(uuid4())}, "callbacks": [medidor]}
    salida = []
    pendiente = None
    cola = list(turnos)
    n = 0
    auto_restante = 0
    while cola or auto_restante:
        if auto_restante:
            if not pendiente:
                break
            mensaje = pendiente[0]
            auto_restante -= 1
        else:
            mensaje = cola.pop(0)
            if mensaje == "@auto":
                auto_restante = 14
                continue
            if mensaje == "@1":
                if not pendiente:
                    break
                mensaje = pendiente[0]
        n += 1
        medidor.reiniciar()
        inicio = time.perf_counter()
        tools, textos, fuentes, error = [], [], [], None
        pendiente = None
        try:
            for ev in stream_turn(mensaje, config, n, agente):
                if ev["tipo"] == "llamada":
                    tools.append({"tool": ev["nombre"], "args": ev["args"]})
                elif ev["tipo"] == "texto":
                    textos.append(ev["texto"])
                elif ev["tipo"] == "resultado" and isinstance(ev.get("datos"), dict) and "opciones" in ev["datos"]:
                    pendiente = ev["datos"]["opciones"]
                    textos.append("[PREGUNTA] " + ev["datos"].get("pregunta", "") + " " + str(pendiente))
                elif ev["tipo"] == "fuentes":
                    fuentes = ev["fuentes"]
        except Exception as e:  # noqa: BLE001
            error = f"{type(e).__name__}: {e}"
            traceback.print_exc()
        t = {"usuario": mensaje, "tools": [x["tool"] for x in tools], "args": tools,
             "respuesta": "\n".join(textos), "fuentes": fuentes, "error": error,
             "segundos": round(time.perf_counter() - inicio, 1)}
        uso = medidor.resumen()
        t.update({campo: uso[campo] for campo in CAMPOS_DE_USO})
        salida.append(t)
        print(f"  [{nombre} t{n}] {mensaje[:50]!r} -> {t['tools']} ({t['segundos']}s, "
              f"{t['llamadas_modelo']} llamadas, {t['tokens_entrada']}+{t['tokens_salida']} tokens, "
              f"US$ {t['costo_usd']:.4f}){' ERROR' if error else ''}", flush=True)
        if error:
            break
    return salida


# --- Resumen y tablas -----------------------------------------------------------------------------

def _repeticiones(resultados: dict) -> dict[str, list[list[dict]]]:
    """{caso: [turnos de cada repetición]}, sin la clave _meta.

    Acepta también el formato viejo (una sola lista de turnos por caso), como
    casos_de_uso_qwen3_4b.json, para poder compararlo.
    """
    if isinstance(resultados.get("casos"), dict):   # formato viejo: {"modelo", "fecha", "casos": {...}}
        resultados = resultados["casos"]
    casos = {}
    for nombre, valor in resultados.items():
        if nombre.startswith("_") or not valor:
            continue
        casos[nombre] = valor if isinstance(valor[0], list) else [valor]
    return casos


def _percentil(valores: list[float], p: float) -> float:
    """Percentil por el método «más cercano», suficiente para unas decenas de turnos."""
    if not valores:
        return 0.0
    ordenados = sorted(valores)
    return ordenados[max(0, math.ceil(p / 100 * len(ordenados)) - 1)]


def _media_y_desvio(valores: list[float]) -> tuple[float, float]:
    if not valores:
        return 0.0, 0.0
    return statistics.fmean(valores), (statistics.stdev(valores) if len(valores) > 1 else 0.0)


def resumen_de_corrida(resultados: dict) -> dict:
    """Números de una corrida: por caso (medias entre repeticiones) y totales por repetición."""
    casos = _repeticiones(resultados)
    por_caso = {}
    segundos_de_turnos = []
    costo_por_repeticion: dict[int, float] = {}
    entrada_total = cache_total = 0
    sin_precio = set()
    for nombre, repes in casos.items():
        costos, entradas, caches, salidas, llamadas, errores = [], [], [], [], [], 0
        for i, turnos in enumerate(repes):
            costo = sum(t.get("costo_usd", 0) or 0 for t in turnos)
            costos.append(costo)
            entradas.append(sum(t.get("tokens_entrada", 0) or 0 for t in turnos))
            caches.append(sum(t.get("tokens_cache", 0) or 0 for t in turnos))
            salidas.append(sum(t.get("tokens_salida", 0) or 0 for t in turnos))
            llamadas.append(sum(t.get("llamadas_modelo", 0) or 0 for t in turnos))
            errores += sum(1 for t in turnos if t.get("error"))
            segundos_de_turnos += [t.get("segundos", 0) for t in turnos]
            costo_por_repeticion[i] = costo_por_repeticion.get(i, 0.0) + costo
            for t in turnos:
                sin_precio.update(t.get("modelos_sin_precio") or [])
        entrada_total += sum(entradas)
        cache_total += sum(caches)
        costo_medio, costo_desvio = _media_y_desvio(costos)
        por_caso[nombre] = {
            "repeticiones": len(repes),
            "turnos": statistics.fmean(len(t) for t in repes),
            "llamadas_modelo": statistics.fmean(llamadas),
            "tokens_entrada": statistics.fmean(entradas),
            "tokens_cache": statistics.fmean(caches),
            "tokens_salida": statistics.fmean(salidas),
            "costo_usd": costo_medio,
            "costo_desvio": costo_desvio,
            "errores": errores,
        }
    total_medio, total_desvio = _media_y_desvio(list(costo_por_repeticion.values()))
    meta = resultados.get("_meta") or {
        # formato viejo: los datos de la corrida estaban sueltos arriba
        "nombre_modelo": resultados.get("modelo"), "fecha": resultados.get("fecha"), "repeticiones": 1}
    return {
        "meta": meta,
        "por_caso": por_caso,
        "costo_total_usd": total_medio,           # los casos de una repetición, en promedio
        "costo_total_desvio": total_desvio,
        "segundos_p50": _percentil(segundos_de_turnos, 50),
        "segundos_p95": _percentil(segundos_de_turnos, 95),
        "turnos": len(segundos_de_turnos),
        "proporcion_cache": cache_total / entrada_total if entrada_total else 0.0,
        "errores": sum(c["errores"] for c in por_caso.values()),
        "modelos_sin_precio": sorted(sin_precio),
    }


def _usd(valor: float) -> str:
    return f"{valor:.4f}"


def tabla_de_corrida(resultados: dict) -> str:
    """Tabla en Markdown con tokens, costo y latencia de una corrida."""
    r = resumen_de_corrida(resultados)
    meta = r["meta"]
    lineas = [
        f"# Casos de uso — {meta.get('nombre_modelo') or meta.get('modelo') or 'modelo sin nombre'}",
        "",
        f"- Fecha de la corrida: {meta.get('fecha', '—')}; precios del {meta.get('precios_fecha', '—')}.",
        f"- Repeticiones: {meta.get('repeticiones', '—')}; turnos medidos: {r['turnos']}; turnos con error: {r['errores']}.",
        f"- Costo de los casos de una repetición: **US$ {_usd(r['costo_total_usd'])}** "
        f"(desvío entre repeticiones {_usd(r['costo_total_desvio'])}).",
        f"- Segundos por turno: p50 {r['segundos_p50']:.1f}, p95 {r['segundos_p95']:.1f}.",
        f"- Entrada leída de la caché: {r['proporcion_cache']:.0%}.",
    ]
    if r["modelos_sin_precio"]:
        lineas.append(f"- **Ojo:** sin precio en datos/precios_modelos.yaml (no suman costo): "
                      f"{', '.join(r['modelos_sin_precio'])}.")
    lineas += [
        "",
        "Medias por caso entre repeticiones (tokens y costo del caso entero, sumando sus turnos):",
        "",
        "| Caso | Rep. | Turnos | Llamadas | Entrada | Caché | Salida | US$ | Desvío US$ | Errores |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for nombre, c in r["por_caso"].items():
        lineas.append(f"| {nombre} | {c['repeticiones']} | {c['turnos']:.1f} | {c['llamadas_modelo']:.1f} | "
                      f"{c['tokens_entrada']:.0f} | {c['tokens_cache']:.0f} | {c['tokens_salida']:.0f} | "
                      f"{_usd(c['costo_usd'])} | {_usd(c['costo_desvio'])} | {c['errores']} |")
    return "\n".join(lineas) + "\n"


def tabla_comparativa(corridas: dict[str, dict]) -> str:
    """Una fila por modelo con los números de la sección 1.4 de PLAN_V2 que salen de esta evaluación."""
    lineas = [
        "# Prueba comparativa de modelos (casos de uso)",
        "",
        "Criterios de PLAN_V2 §1.4 que salen de acá: costo (≤ US$ 0,10 por armado con caché) y latencia "
        "(p95 ≤ 8 s). El armado es el caso `armado_juegos` (entrevista + armado guiado completo).",
        "",
        "| Modelo | Rep. | Turnos | Errores | US$ todos los casos | Desvío | US$ armado_juegos | p50 s | p95 s | Caché |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for nombre, resultados in corridas.items():
        r = resumen_de_corrida(resultados)
        armado = r["por_caso"].get("armado_juegos", {})
        lineas.append(
            f"| {r['meta'].get('nombre_modelo') or nombre} | {r['meta'].get('repeticiones', '—')} | {r['turnos']} | "
            f"{r['errores']} | {_usd(r['costo_total_usd'])} | {_usd(r['costo_total_desvio'])} | "
            f"{_usd(armado['costo_usd']) if armado else '—'} | {r['segundos_p50']:.1f} | "
            f"{r['segundos_p95']:.1f} | {r['proporcion_cache']:.0%} |")
    return "\n".join(lineas) + "\n"


def _escribir_tabla(destino: Path, resultados: dict) -> Path:
    ruta = destino.with_suffix(".md")
    ruta.write_text(tabla_de_corrida(resultados), encoding="utf-8")
    return ruta


def _rehacer_tablas(rutas: list[Path]) -> None:
    corridas = {}
    for ruta in rutas:
        resultados = json.loads(ruta.read_text(encoding="utf-8"))
        corridas[ruta.stem] = resultados
        print(f"Tabla: {_escribir_tabla(ruta, resultados)}")
    if len(corridas) > 1:
        comparacion = CARPETA_RESULTADOS / "comparacion_modelos.md"
        comparacion.write_text(tabla_comparativa(corridas), encoding="utf-8")
        print(f"Comparación: {comparacion}")


# --- Programa -------------------------------------------------------------------------------------

def _valor(args: list[str], opcion: str, por_defecto=None):
    return args[args.index(opcion) + 1] if opcion in args else por_defecto


def _repeticion_completa(turnos) -> bool:
    return bool(turnos) and not any(t.get("error") for t in turnos)


def main():
    args = sys.argv[1:]
    if "--tabla" in args:
        _rehacer_tablas([Path(a) for a in args[args.index("--tabla") + 1:] if not a.startswith("--")])
        return

    opcion = _valor(args, "--modelo", "local")
    solo = set(_valor(args, "--solo").split(",")) if "--solo" in args else None
    repeticiones = int(_valor(args, "--repeticiones", "1"))
    continuar = "--continuar" in args
    nombre_modelo = nombre_del_modelo(opcion)
    if args and not args[0].startswith("--"):
        destino = Path(args[0])
    else:
        destino = CARPETA_RESULTADOS / f"casos_de_uso_{re.sub(r'[^A-Za-z0-9.-]+', '_', nombre_modelo)}.json"

    carpeta = Path(tempfile.mkdtemp())
    agente = crear_agente(modelo=get_model(opcion=opcion), checkpointer=crear_checkpointer(carpeta / "m.db"))
    medidor = MedidorDeUso(modelo_por_defecto=nombre_modelo)
    resultados = json.loads(destino.read_text(encoding="utf-8")) if destino.exists() else {}
    previas = _repeticiones(resultados)
    resultados["_meta"] = {"modelo": opcion, "nombre_modelo": nombre_modelo, "repeticiones": repeticiones,
                           "fecha": datetime.now().isoformat(timespec="seconds"),
                           "precios_fecha": str(cargar_precios()["fecha"])}
    for nombre, turnos in CASOS:
        if solo and nombre not in solo:
            continue
        hechas = [r for r in previas.get(nombre, []) if _repeticion_completa(r)] if continuar else []
        hechas = hechas[:repeticiones]
        for i in range(len(hechas), repeticiones):
            print(f"== {nombre} (repetición {i + 1}/{repeticiones})", flush=True)
            hechas.append(correr_caso(agente, nombre, turnos, medidor))
            resultados[nombre] = hechas
            destino.write_text(json.dumps(resultados, ensure_ascii=False, indent=1, default=str),
                               encoding="utf-8")
        resultados[nombre] = hechas
    destino.write_text(json.dumps(resultados, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"Resultados: {destino}\nTabla: {_escribir_tabla(destino, resultados)}")


if __name__ == "__main__":
    main()
