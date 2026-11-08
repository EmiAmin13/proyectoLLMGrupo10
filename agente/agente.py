"""Armado del agente LangChain con el LLM local (Ollama).

El modelo se elige por variable de entorno (AMN_MODELO), así el código no queda atado a uno.
"""

import json
import os

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from agente.prompts import construir_prompt
from agente.tools import crear_tools
from mcp_tienda.catalogo import Catalogo
from mcp_tienda.config import RAIZ  # noqa: F401  (carga el .env)


def crear_modelo() -> BaseChatModel:
    from langchain_ollama import ChatOllama

    return ChatOllama(
        model=os.getenv("AMN_MODELO", "qwen3:4b"),
        base_url=os.getenv("AMN_OLLAMA_URL", "http://localhost:11434"),
        temperature=0,
        # Qwen3 «piensa» antes de responder; apagado es más rápido. AMN_RAZONAMIENTO=1 lo prende.
        reasoning=os.getenv("AMN_RAZONAMIENTO", "0") == "1",
    )


def crear_agente(modelo: BaseChatModel | None = None, catalogo: Catalogo | None = None):
    return create_agent(
        modelo or crear_modelo(),
        tools=crear_tools(catalogo),
        system_prompt=construir_prompt(),
    )


def _es_error(respuesta: ToolMessage | None) -> bool:
    if respuesta is None or respuesta.status == "error":
        return True
    try:
        datos = json.loads(respuesta.content)
    except (TypeError, ValueError):
        return False
    return isinstance(datos, dict) and "error" in datos


def llamadas_a_tools(mensajes: list[BaseMessage]) -> list[dict]:
    """Lista de llamadas a tools de una conversación, con su resultado y si dio error."""
    resultados = {m.tool_call_id: m for m in mensajes if isinstance(m, ToolMessage)}
    llamadas = []
    for m in mensajes:
        if isinstance(m, AIMessage):
            for llamada in m.tool_calls:
                respuesta = resultados.get(llamada["id"])
                contenido = respuesta.content if respuesta else ""
                llamadas.append({
                    "tool": llamada["name"],
                    "argumentos": llamada["args"],
                    "resultado": contenido,
                    "error": _es_error(respuesta),
                })
            for invalida in getattr(m, "invalid_tool_calls", []) or []:
                llamadas.append({"tool": invalida.get("name"), "argumentos": invalida.get("args"),
                                 "resultado": invalida.get("error"), "error": True})
    return llamadas
