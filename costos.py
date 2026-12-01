"""Tokens y costo de las llamadas al modelo de chat.

Cada respuesta del modelo (AIMessage) trae `usage_metadata` con lo que el proveedor cobró:
tokens de entrada, cuántos de esos salieron de la caché y tokens de salida. Acá se suman por
turno y se pasan a dólares con la tabla `datos/precios_modelos.yaml`.

El costo lo calcula el código, no el modelo (igual que los precios de la tienda).

Uso típico (evaluacion/casos_de_uso.py):

    medidor = MedidorDeUso(modelo_por_defecto="gemini-3.8-flash")
    config = {"configurable": {...}, "callbacks": [medidor]}
    ...corre el turno...
    uso = medidor.resumen()      # tokens_entrada, tokens_cache, tokens_salida, llamadas_modelo, costo_usd
    medidor.reiniciar()

El medidor es un callback de LangChain: se entera de **cada** llamada al modelo, incluidos los
reintentos que hacen los middlewares y que no quedan en el historial. Por eso mide mejor el gasto
que leer los mensajes guardados en el estado.
"""
from __future__ import annotations

import re
import threading
from functools import cache
from pathlib import Path
from typing import Any, Iterable

import yaml
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, LLMResult

RUTA_PRECIOS = Path(__file__).parent / "datos" / "precios_modelos.yaml"
POR_MILLON = 1_000_000


@cache
def cargar_precios(ruta: Path = RUTA_PRECIOS) -> dict:
    """La tabla de precios entera: {"fecha": ..., "modelos": {nombre: {entrada, entrada_cache, ...}}}."""
    return yaml.safe_load(Path(ruta).read_text(encoding="utf-8"))


def precio_de_modelo(nombre: str | None, precios: dict | None = None) -> dict | None:
    """Fila de precios de un modelo, por nombre exacto o por el prefijo más largo; None si no está.

    Los proveedores devuelven nombres con agregados («models/gemini-3.8-flash»,
    «claude-haiku-5-5-20261015»), por eso se compara por prefijo. El prefijo solo vale si lo que
    sigue es una versión o fecha que empieza con número («-20261015», «:4b»): así
    «gemini-3.8-flash-lite» no toma el precio de «gemini-3.8-flash» y queda como «sin precio».
    """
    if not nombre:
        return None
    modelos = (precios or cargar_precios())["modelos"]
    nombre = nombre.removeprefix("models/").lower()
    candidatos = [clave for clave in modelos
                  if re.fullmatch(re.escape(clave) + r"([-:@][0-9][0-9a-z.]*)*", nombre)]
    return modelos[max(candidatos, key=len)] if candidatos else None


def _tokens(uso: dict) -> tuple[int, int, int, int]:
    """(entrada sin caché, leídos de caché, escritos en caché, salida) de un usage_metadata.

    En LangChain `input_tokens` ya incluye los de la caché (tanto Gemini como Claude), así que los
    de entrada «normales» son la resta.
    """
    detalle = uso.get("input_token_details") or {}
    cache_leida = int(detalle.get("cache_read") or 0)
    cache_escrita = int(detalle.get("cache_creation") or 0)
    entrada = int(uso.get("input_tokens") or 0)
    sin_cache = entrada - cache_leida - cache_escrita
    if sin_cache < 0:
        # El proveedor informó input_tokens sin incluir la caché: se cobra la entrada entera como
        # normal. Mejor sobrestimar el costo que subestimarlo.
        sin_cache = entrada
    return sin_cache, cache_leida, cache_escrita, int(uso.get("output_tokens") or 0)


def costo_de_llamada(uso: dict, precio: dict) -> float:
    """Costo en USD de una llamada al modelo, según su usage_metadata y la fila de precios."""
    sin_cache, cache_leida, cache_escrita, salida = _tokens(uso)
    escritura = precio.get("escritura_cache", precio["entrada"])
    return (sin_cache * precio["entrada"]
            + cache_leida * precio["entrada_cache"]
            + cache_escrita * escritura
            + salida * precio["salida"]) / POR_MILLON


def _nombre_del_modelo(mensaje: AIMessage) -> str | None:
    metadatos = mensaje.response_metadata or {}
    return metadatos.get("model_name") or metadatos.get("model")


def uso_vacio() -> dict:
    return {"tokens_entrada": 0, "tokens_cache": 0, "tokens_escritura_cache": 0, "tokens_salida": 0,
            "llamadas_modelo": 0, "costo_usd": 0.0, "modelos": [], "modelos_sin_precio": []}


def sumar_uso(mensajes: Iterable[BaseMessage], modelo_por_defecto: str | None = None,
              precios: dict | None = None) -> dict:
    """Suma el usage_metadata de los AIMessage de una lista y calcula el costo.

    - `tokens_entrada` es el total de entrada (con caché incluida), como lo informa el proveedor.
    - `tokens_cache` son los que se leyeron de la caché (se cobran más barato).
    - `llamadas_modelo` cuenta las respuestas del modelo que trajeron usage_metadata.
    - Si un modelo no está en la tabla, su costo no se suma y su nombre queda en `modelos_sin_precio`:
      mejor un costo incompleto y avisado que uno inventado.

    `modelo_por_defecto` se usa cuando la respuesta no dice qué modelo la generó.
    """
    total = uso_vacio()
    for mensaje in mensajes:
        if not isinstance(mensaje, AIMessage) or not mensaje.usage_metadata:
            continue
        uso = dict(mensaje.usage_metadata)
        sin_cache, cache_leida, cache_escrita, salida = _tokens(uso)
        total["tokens_entrada"] += int(uso.get("input_tokens") or 0)
        total["tokens_cache"] += cache_leida
        total["tokens_escritura_cache"] += cache_escrita
        total["tokens_salida"] += salida
        total["llamadas_modelo"] += 1

        nombre = _nombre_del_modelo(mensaje) or modelo_por_defecto or "desconocido"
        if nombre not in total["modelos"]:
            total["modelos"].append(nombre)
        precio = precio_de_modelo(nombre, precios)
        if precio is None:
            if nombre not in total["modelos_sin_precio"]:
                total["modelos_sin_precio"].append(nombre)
            continue
        total["costo_usd"] += costo_de_llamada(uso, precio)
    total["costo_usd"] = round(total["costo_usd"], 6)
    return total


class MedidorDeUso(BaseCallbackHandler):
    """Callback que guarda cada respuesta del modelo para sumarla después con `sumar_uso`.

    Se pasa en `config["callbacks"]` del turno; el agente no cambia en nada.
    """

    def __init__(self, modelo_por_defecto: str | None = None, precios: dict | None = None):
        self.modelo_por_defecto = modelo_por_defecto
        self.precios = precios
        self.mensajes: list[AIMessage] = []
        self._candado = threading.Lock()   # las tools corren en hilos; el modelo, por las dudas, también

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        for generaciones in response.generations:
            for generacion in generaciones:
                if isinstance(generacion, ChatGeneration) and isinstance(generacion.message, AIMessage):
                    with self._candado:
                        self.mensajes.append(generacion.message)

    def resumen(self) -> dict:
        with self._candado:
            mensajes = list(self.mensajes)
        return sumar_uso(mensajes, self.modelo_por_defecto, self.precios)

    def reiniciar(self) -> None:
        with self._candado:
            self.mensajes.clear()
