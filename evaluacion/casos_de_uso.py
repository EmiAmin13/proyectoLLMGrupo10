"""Casos de uso de punta a punta: corre cada pedido de la guía (docs/GUIA_DE_USO.md) y registra
qué tools usó el agente en cada turno, la respuesta y las fuentes.

Uso:  uv run python -m evaluacion.casos_de_uso [salida.json] [--modelo local|gemini] [--solo id1,id2]
(sin salida: evaluacion/resultados/casos_de_uso.json). Necesita Ollama, el RAG indexado y Tavily.
Turno "@1" = elegir la primera opción de la pregunta pendiente; "@auto" = repetir @1 hasta 14 veces
mientras haya pregunta pendiente (para recorrer el armado guiado).
"""
import json
import sys
import tempfile
import time
import traceback
from pathlib import Path
from uuid import uuid4

from agente import crear_agente, crear_checkpointer, stream_turn
from model import get_model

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


def correr_caso(agente, nombre, turnos):
    config = {"configurable": {"thread_id": str(uuid4())}}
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
        salida.append(t)
        print(f"  [{nombre} t{n}] {mensaje[:50]!r} -> {t['tools']} ({t['segundos']}s){' ERROR' if error else ''}",
              flush=True)
        if error:
            break
    return salida


def main():
    args = sys.argv[1:]
    destino = Path(args[0]) if args and not args[0].startswith("--") else Path("evaluacion/resultados/casos_de_uso.json")
    opcion = args[args.index("--modelo") + 1] if "--modelo" in args else "local"
    solo = set(args[args.index("--solo") + 1].split(",")) if "--solo" in args else None
    carpeta = Path(tempfile.mkdtemp())
    agente = crear_agente(modelo=get_model(opcion=opcion), checkpointer=crear_checkpointer(carpeta / "m.db"))
    resultados = {}
    if destino.exists():
        resultados = json.loads(destino.read_text(encoding="utf-8"))
    for nombre, turnos in CASOS:
        if solo and nombre not in solo:
            continue
        print(f"== {nombre}", flush=True)
        resultados[nombre] = correr_caso(agente, nombre, turnos)
        destino.write_text(json.dumps(resultados, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
