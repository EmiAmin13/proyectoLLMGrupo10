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


# --- Segunda prueba manual: «No quiero un disco duro, prefiero un disco m.2» -------------------

@pytest.mark.parametrize("pedido, tipo", [
    ("No quiero un disco duro, prefiero un disco m.2", "m2"),
    ("dame uno nvme", "nvme"),
    ("mejor un ssd", "ssd"),
    ("quiero un disco rígido grande", "hdd"),
    ("¿cuál conviene?", None),
])
def test_reconoce_el_tipo_de_disco_pedido(pedido, tipo):
    from agente import _tipo_disco_pedido
    assert _tipo_disco_pedido(pedido) == tipo


def test_el_disco_principal_no_es_un_hdd_y_se_respeta_el_tipo_pedido():
    from mcp_tienda.armado.guiado import _filtrar_tipo_disco
    pool = [{"codigo": "HDD2T", "atributos": {"tipo": "HDD"}},
            {"codigo": "NV512", "atributos": {"tipo": "NVMe"}},
            {"codigo": "SATA1", "atributos": {"tipo": "SSD SATA"}}]
    sin_pedido, _ = _filtrar_tipo_disco(pool, "almacenamiento", None, None, {}, {})
    assert [p["codigo"] for p in sin_pedido] == ["NV512", "SATA1"]
    m2, aviso = _filtrar_tipo_disco(pool, "almacenamiento", "m2", None, {}, {})
    assert [p["codigo"] for p in m2] == ["NV512"] and aviso is None
    # El segundo disco sí puede ser un HDD (archivos grandes).
    extra, _ = _filtrar_tipo_disco(pool, "almacenamiento_extra", None, None, {}, {})
    assert len(extra) == 3


def test_el_control_vale_para_todas_las_respuestas_del_turno(cliente, tmp_path):
    """El modelo consulta algo y DESPUÉS arma su propia pregunta con opciones: se descarta."""
    from tests.falsos import llamada
    modelo = ModeloFalso(messages=iter([
        llamada("obtener_producto", {"codigo": "FB16K"}, "o1"),
        llamada("preguntar_al_usuario", {"pregunta": "Elegí tu disco M.2:", "opciones": ["512GB M.2 NVMe SSD"]}, "p1"),
    ]))
    agente = crear_agente(modelo, cliente, crear_checkpointer(tmp_path / "memoria.db"))
    config = new_thread()
    agente.update_state(config, {"paso_armado": PASO_RAM})

    list(stream_turn("¿qué diferencia hay entre la negra y la blanca?", config, 1, agente))
    pregunta = _ultima_pregunta(saved_state(config, agente))
    assert pregunta["opciones"] == PASO_RAM["botones"]
    assert pregunta["pregunta"].startswith("Todavía no registré esa elección")


def test_los_foros_no_cuentan_como_fuente_de_requisitos():
    import tools
    assert tools._dominio_permitido("https://www.epicgames.com/help/fortnite/requisitos")
    assert tools._dominio_permitido("https://news.blizzard.com/es-es/diablo-iv")
    assert not tools._dominio_permitido("https://us.forums.blizzard.com/en/d4/t/requisitos/1")
