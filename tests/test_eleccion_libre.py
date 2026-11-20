"""Armado guiado: el usuario escribe la opción con sus palabras en vez de tocar el botón.

Caso de la prueba manual: «Quiero las 2 de 16GB fury beast black» pasaba al modelo, que contestaba
«¡Confirmado! Elegiste…» sin ninguna tool, y la RAM nunca se agregaba al armado.
"""

import pytest
from langchain_core.messages import ToolMessage

import agente as modulo_agente
from agente import _extraer_eleccion_paso, crear_agente, crear_checkpointer, new_thread, saved_state, stream_turn
from tests.falsos import ModeloFalso, texto

PASO_RAM = {"activo": True, "lugar": "ram", "pregunta": "Elegí tu memoria RAM:", "opciones": [
    {"codigo": "FB16K", "nombre": "MEM DDR5 16GB 6000 KINGSTON FURY BEAST BLACK", "etiqueta": "2× 16GB DDR5 6000 FURY BEAST BLACK", "boton": "2× 16GB DDR5 6000 FURY BEAST BLACK"},
    {"codigo": "FB16W", "nombre": "MEM DDR5 16GB 6000 KINGSTON FURY BEAST WHITE", "etiqueta": "2× 16GB DDR5 6000 FURY BEAST WHITE", "boton": "2× 16GB DDR5 6000 FURY BEAST WHITE"},
    {"codigo": "XPG32", "nombre": "MEM DDR5 32GB 5600 XPG LANCER", "etiqueta": "1× 32GB DDR5 5600 XPG LANCER", "boton": "1× 32GB DDR5 5600 XPG LANCER"},
]}
PASO_RAM["botones"] = [op["boton"] for op in PASO_RAM["opciones"]]


@pytest.mark.parametrize("pedido, esperado", [
    ("Quiero las 2 de 16GB fury beast black", "2× 16GB DDR5 6000 FURY BEAST BLACK"),
    ("dame la xpg lancer de 32", "1× 32GB DDR5 5600 XPG LANCER"),
    ("la segunda", "2× 16GB DDR5 6000 FURY BEAST WHITE"),
    ("FB16K", "2× 16GB DDR5 6000 FURY BEAST BLACK"),
])
def test_reconoce_la_opcion_escrita_con_otras_palabras(pedido, esperado):
    assert _extraer_eleccion_paso(pedido, PASO_RAM) == esperado


@pytest.mark.parametrize("pedido", ["quiero la fury beast", "¿cuál conviene para jugar?", "quiero un segundo disco"])
def test_si_no_queda_clara_no_adivina(pedido):
    # «fury beast» empata entre la negra y la blanca: no se elige ninguna.
    assert _extraer_eleccion_paso(pedido, PASO_RAM) is None


@pytest.fixture(autouse=True)
def _entorno(tmp_path, monkeypatch):
    monkeypatch.setattr(modulo_agente, "CONV_FILE", tmp_path / "conversaciones.txt")


def _ultima_pregunta(estado: dict) -> dict:
    return next(m for m in reversed(estado["messages"])
                if isinstance(m, ToolMessage) and m.name == "preguntar_al_usuario").artifact


def test_si_el_modelo_dice_confirmado_sin_tool_se_vuelve_a_preguntar(cliente, tmp_path):
    modelo = ModeloFalso(messages=iter([texto("¡Confirmado! Elegiste la fury beast. Ahora avanzamos a la GPU.")]))
    agente = crear_agente(modelo, cliente, crear_checkpointer(tmp_path / "memoria.db"))
    config = new_thread()
    agente.update_state(config, {"paso_armado": PASO_RAM})

    list(stream_turn("quiero la fury beast", config, 1, agente))   # ambiguo: pasa al modelo
    estado = saved_state(config, agente)
    pregunta = _ultima_pregunta(estado)
    assert pregunta["pregunta"].startswith("Todavía no registré esa elección")
    assert pregunta["opciones"] == PASO_RAM["botones"]
    assert not any("Confirmado" in m.text for m in estado["messages"] if m.type == "ai")


def test_continuar_sin_elegir_vuelve_a_mostrar_las_opciones(cliente, tmp_path):
    modelo = ModeloFalso(messages=iter([texto("No debería llamarse")]))
    agente = crear_agente(modelo, cliente, crear_checkpointer(tmp_path / "memoria.db"))
    config = new_thread()
    agente.update_state(config, {"paso_armado": PASO_RAM})

    list(stream_turn("quiero continuar con el resto de componentes", config, 1, agente))
    pregunta = _ultima_pregunta(saved_state(config, agente))
    assert pregunta["pregunta"].startswith("Para seguir, elegí primero esta pieza")
    assert pregunta["opciones"] == PASO_RAM["botones"]
