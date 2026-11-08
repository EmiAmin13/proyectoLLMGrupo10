"""Tests del agente.

- Cableado (siempre corre): un modelo falso con respuestas fijas prueba que el agente llama a las
  tools, que las tools responden bien y que la evaluación mide lo que tiene que medir.
- Smoke con Ollama (marcado `ollama`): el LLM local resuelve un pedido simple. Se saltea si no
  hay un servidor Ollama con el modelo configurado.
"""

import json
import os
import urllib.request

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from agente.agente import crear_agente
from agente.tools import crear_tools
from evaluacion.agente_simple import evaluar_pedido


class ModeloFalso(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def _llamada(nombre: str, args: dict, id_: str = "c1") -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": nombre, "args": args, "id": id_}])


def test_agente_llama_a_buscar_y_responde(catalogo):
    modelo = ModeloFalso(messages=iter([
        _llamada("buscar_productos", {"categoria": "cables", "atributos": {"conector_a": "HDMI", "largo_m": 2}}),
        AIMessage(content="Te recomiendo el CAB002 (Cable Ugreen HDMI 2 m), $18.500, stock 13."),
    ]))
    r = evaluar_pedido(crear_agente(modelo=modelo, catalogo=catalogo), catalogo,
                       {"pedido": "Necesito un cable HDMI de 2 metros", "codigos_validos": ["CAB002"]})
    assert r["exito"] and r["llamadas"] == 1 and r["llamadas_con_error"] == 0


def test_evaluacion_detecta_codigo_inventado_y_llamada_con_error(catalogo):
    modelo = ModeloFalso(messages=iter([
        _llamada("buscar_productos", {"categoria": "cables", "atributos": {"color": "rojo"}}),
        AIMessage(content="Te recomiendo el CAB999 y el CAB002."),
    ]))
    r = evaluar_pedido(crear_agente(modelo=modelo, catalogo=catalogo), catalogo,
                       {"pedido": "cable rojo", "codigos_validos": ["CAB002"]})
    assert not r["exito"]
    assert r["codigos_inventados"] == ["CAB999"]
    assert r["llamadas_con_error"] == 1


def test_tools_devuelven_errores_como_dato(catalogo):
    buscar, obtener, verificar = crear_tools(catalogo)
    assert "error" in json.loads(buscar.invoke({"atributos": {"color": "rojo"}, "categoria": "cpu"}))
    assert "error" in json.loads(obtener.invoke({"codigo": "NOEXISTE"}))
    assert "error" in json.loads(verificar.invoke({"cpu": "GPU001"}))


def test_obtener_producto_marca_descripcion_como_texto_externo(catalogo):
    _, obtener, _ = crear_tools(catalogo)
    datos = json.loads(obtener.invoke({"codigo": "GPU003"}))
    assert "descripcion_texto_externo" in datos and "<" not in datos["descripcion_texto_externo"]


def test_verificar_compatibilidad_tool(catalogo):
    _, _, verificar = crear_tools(catalogo)
    datos = json.loads(verificar.invoke({
        "cpu": "CPU002", "motherboard": "MOT003", "ram": "RAM003", "gpu": "GPU003",
        "almacenamiento": "ALM003", "fuente": "FUE006", "gabinete": "GAB004"}))
    assert datos["estado_general"] == "compatible"
    assert datos["total"] == sum(catalogo.obtener(c).precio for c in
                                 ["CPU002", "MOT003", "RAM003", "GPU003", "ALM003", "FUE006", "GAB004"])


def _ollama_disponible() -> bool:
    url = os.getenv("AMN_OLLAMA_URL", "http://localhost:11434")
    modelo = os.getenv("AMN_MODELO", "qwen3:4b")
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=2) as respuesta:
            modelos = [m["name"] for m in json.load(respuesta)["models"]]
    except OSError:
        return False
    return any(m == modelo or m.startswith(f"{modelo}:") for m in modelos)


@pytest.mark.ollama
@pytest.mark.skipif(not _ollama_disponible(), reason="No hay Ollama con el modelo configurado")
def test_smoke_llm_local_resuelve_pedido_simple(catalogo):
    r = evaluar_pedido(crear_agente(catalogo=catalogo), catalogo,
                       {"pedido": "Necesito un cable HDMI de 2 metros", "codigos_validos": ["CAB002"]})
    assert r["llamadas"] >= 1, "el modelo respondió sin buscar en el catálogo"
    assert not r["codigos_inventados"], r["respuesta"]
    assert r["exito"], r["respuesta"]
