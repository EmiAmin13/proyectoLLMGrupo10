"""Evaluación de búsqueda asistida (fase B1): el conjunto, el juez y las métricas, sin LLM.

El agente corre con un modelo falso contra el servidor MCP real sobre el catálogo de prueba.
"""

import pytest
import yaml
from langgraph.checkpoint.memory import InMemorySaver

from agente import crear_agente
from evaluacion.busqueda_asistida import (
    CONJUNTO, Juez, cargar_conjunto, correr_pedido, media_y_desvio, recall_tool, resumen_agente, sirve,
)
from tests.falsos import llamada, modelo_con, texto

CABLE_HDMI = {"id": "hdmi", "grupo": "cables", "pedido": "Quiero ver la notebook en la tele", "debe_preguntar": False,
              "sirve": {"nombre": ["HDMI"], "excluye": ["DisplayPort"]}, "consulta": {"texto": "hdmi"}}


# ---------------------------------------------------------------------------
# Conjunto
# ---------------------------------------------------------------------------

def test_el_conjunto_tiene_unos_60_pedidos_bien_formados():
    casos = cargar_conjunto()
    assert len(casos) >= 60
    assert {c["grupo"] for c in casos} >= {"cables", "energia", "camaras", "monitores", "almacenamiento",
                                            "perifericos", "redes", "notebooks"}
    ambiguos = [c for c in casos if c["debe_preguntar"]]
    assert 8 <= len(ambiguos) <= len(casos) // 3   # hay de los dos tipos, la mayoría son claros


def test_el_conjunto_no_usa_la_clave_no_que_yaml_lee_como_false(tmp_path):
    # `no:` en YAML 1.1 es el booleano False: la exclusión se perdería sin avisar.
    ruta = tmp_path / "malo.yaml"
    ruta.write_text(yaml.safe_dump([{**CABLE_HDMI, "sirve": {"nombre": ["HDMI"], False: ["DP"]}}]), encoding="utf-8")
    with pytest.raises(ValueError, match="claves desconocidas"):
        cargar_conjunto(ruta)
    assert "\n  sirve: {" in CONJUNTO.read_text(encoding="utf-8")


def test_pedido_ambiguo_sin_respuesta_es_un_error(tmp_path):
    ruta = tmp_path / "malo.yaml"
    ruta.write_text(yaml.safe_dump([{**CABLE_HDMI, "debe_preguntar": True}]), encoding="utf-8")
    with pytest.raises(ValueError, match="respuesta"):
        cargar_conjunto(ruta)


# ---------------------------------------------------------------------------
# Juez
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("nombre, origen, esperado", [
    ("CABLE HDMI 2.0 NISUTA 1,8m", "", True),
    ("cable hdmi noga", "", True),                          # sin distinguir mayúsculas
    ("CABLE DP a HDMI 1,8m", "", False),                    # excluido
    ("ADAPT.VIDEO HDMI a VGA", "", False),                  # no empieza con CABLE
    ("CABLE  HDMI   NOGA", "Cables Externos Varios", True), # espacios repetidos y origen aceptado
    ("CABLE HDMI NOGA", "Juegos para PC", False),           # origen no aceptado
])
def test_criterio_sirve(nombre, origen, esperado):
    criterio = {"nombre": ["^CABLE", "HDMI"], "alguno": ["HDMI", "DVI"], "excluye": [r"\bDP\b", " a "],
                "origen": ["Cables Externos Varios", ""]}
    assert sirve(criterio, nombre, origen) is esperado


def test_el_juez_decide_con_el_catalogo(catalogo):
    juez = Juez(catalogo.ruta_db)
    utiles = juez.que_sirven(CABLE_HDMI, solo_con_stock=False)
    assert "CAB002" in utiles and "CAB006" not in utiles   # CAB006 es DisplayPort a HDMI
    assert juez.sirve(CABLE_HDMI, "CAB002") and not juez.sirve(CABLE_HDMI, "NO-EXISTE")


def test_recall_de_la_tool_separa_consulta_ideal_y_texto_literal(cliente, catalogo):
    caso = {**CABLE_HDMI, "pedido": "una ups para la tele"}   # el texto literal lleva a otra categoría
    fila = recall_tool([caso], cliente, Juez(catalogo.ruta_db))[0]
    assert fila["consulta"] is True and fila["literal"] is False


# ---------------------------------------------------------------------------
# El agente completo
# ---------------------------------------------------------------------------

def _agente(cliente, *mensajes):
    return crear_agente(modelo=modelo_con(*mensajes), cliente=cliente, checkpointer=InMemorySaver())


def test_pedido_claro_resuelto_en_el_primer_turno(cliente, catalogo):
    agente = _agente(cliente, llamada("buscar_productos", {"texto": "hdmi", "categoria": "cables"}),
                     texto("Te sirve un cable HDMI."))
    fila = correr_pedido(agente, CABLE_HDMI, Juez(catalogo.ruta_db))
    assert fila["encontro"] and fila["turno_util"] == 1 and not fila["pregunto_primero"]
    assert len(fila["turnos"]) == 1 and fila["turnos"][0]["utiles"]
    assert fila["error"] is None and fila["montos_sin_respaldo"] == 0


def test_pedido_ambiguo_pregunta_y_despues_encuentra(cliente, catalogo):
    caso = {**CABLE_HDMI, "debe_preguntar": True, "respuesta": "La tele tiene HDMI"}
    agente = _agente(
        cliente,
        llamada("preguntar_al_usuario", {"pregunta": "¿Qué entradas tiene la tele?", "opciones": ["HDMI", "VGA"]}),
        llamada("buscar_productos", {"texto": "hdmi", "categoria": "cables"}, "c2"),
        texto("Este cable HDMI te sirve."),
    )
    fila = correr_pedido(agente, caso, Juez(catalogo.ruta_db))
    assert fila["pregunto_primero"] and fila["encontro"] and fila["turno_util"] == 2
    assert fila["turnos"][1]["usuario"] == "La tele tiene HDMI"   # contesta el cliente simulado


def test_si_nunca_muestra_algo_util_corta_a_los_tres_turnos(cliente, catalogo):
    agente = _agente(cliente, texto("¿Para qué lo querés?"), texto("¿Y qué tele tenés?"), texto("¿Algo más?"))
    fila = correr_pedido(agente, CABLE_HDMI, Juez(catalogo.ruta_db))
    assert not fila["encontro"] and fila["turno_util"] is None and len(fila["turnos"]) == 3
    assert fila["pregunto_primero"]   # en un pedido claro, esto cuenta como «pregunta de más»


# ---------------------------------------------------------------------------
# Resumen
# ---------------------------------------------------------------------------

def _fila(id_, grupo, debe, encontro, turno, pregunto, segundos=2.0):
    return {"id": id_, "grupo": grupo, "debe_preguntar": debe, "encontro": encontro, "turno_util": turno,
            "pregunto_primero": pregunto, "uso_guia": False, "montos_sin_respaldo": 0,
            "afirmaciones_sin_respaldo": 0, "llamadas_tools": 2, "segundos": segundos, "error": None}


def test_resumen_con_las_metricas_del_plan():
    filas = [_fila("a", "cables", False, True, 1, False), _fila("b", "cables", False, False, None, True),
             _fila("c", "ups", True, True, 2, True), _fila("d", "ups", True, True, 3, False)]
    r = resumen_agente(filas)
    assert r["encontro"] == 0.75
    assert r["pregunta_cuando_hace_falta"] == 0.5 and r["pregunta_de_mas"] == 0.5
    assert r["mediana_turnos_hasta_util"] == 2
    assert r["encontro_por_grupo"] == {"cables": 0.5, "ups": 1.0}


def test_media_y_desvio_entre_repeticiones():
    md = media_y_desvio([{"encontro": 0.8, "texto": "x"}, {"encontro": 0.6, "texto": "y"}])
    assert md == {"encontro": {"media": 0.7, "desvio": 0.141}}
