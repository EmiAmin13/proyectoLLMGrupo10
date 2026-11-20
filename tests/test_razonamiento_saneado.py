"""Paso 16 (5.7): saneamiento del razonamiento que el modelo deja como respuesta final."""

from langchain_core.messages import AIMessage

from agente import MENSAJE_FALLBACK_RAZONAMIENTO, crear_agente, eventos, separar_razonamiento
from servicio import eventos_publicos
from tests.falsos import modelo_con, texto
from tools import Context


def test_separa_razonamiento_con_y_sin_cierre_think():
    pensado, resp = separar_razonamiento("Wait let me think...\n</think>\n¡Hola! Te recomiendo esa placa.")
    assert "Wait let me think" in pensado
    assert resp == "¡Hola! Te recomiendo esa placa."

    pensado_sin_cierre, resp_vacia = separar_razonamiento("<think>Still checking attributes")
    assert "Still checking" in pensado_sin_cierre
    assert resp_vacia == ""


def test_monologo_ingles_sin_etiquetas_se_separa_y_no_sale_en_chat_web():
    cot = "Thinking Process:\n\n1. Understand the Goal: The user wants to check the motherboard tool.\n2. Let me check..."
    pensado, visible = separar_razonamiento(cot)
    assert pensado == cot and visible == ""

    cot_okay = "Okay, the user wants a 1440p PC. Let me check the tool outputs for the motherboard candidates."
    assert separar_razonamiento(cot_okay) == (cot_okay, "")

    internos = list(eventos([AIMessage(content=cot_okay)]))
    assert [e["tipo"] for e in internos] == ["razonamiento"]
    assert list(eventos_publicos(internos, depurar=False)) == []


def test_respuesta_normal_en_espanol_con_nombres_en_ingles_pasa_intacta():
    normal = "Te recomiendo el Ryzen 7 5700X y una RTX 5060 para jugar Call of Duty o Fortnite en 1440p."
    assert separar_razonamiento(normal) == ("", normal)


def test_si_reintento_tambien_deja_solo_razonamiento_devuelve_fallback_amable(cliente):
    modelo = modelo_con(
        texto("<think>Thinking about CPU004..."),
        texto("Okay, the user asked for 1440p. I need to call another tool according to budget."),
    )
    res = crear_agente(modelo, cliente).invoke({"messages": [("user", "hola")]}, context=Context(turn=1))
    ultimo = res["messages"][-1]
    assert ultimo.content == MENSAJE_FALLBACK_RAZONAMIENTO
    assert "Okay, the user asked for 1440p" in ultimo.additional_kwargs.get("reasoning_content", "")

    internos = list(eventos([ultimo]))
    publicos = list(eventos_publicos(internos, depurar=False))
    assert [e["texto"] for e in publicos if e["tipo"] == "texto"] == [MENSAJE_FALLBACK_RAZONAMIENTO]
