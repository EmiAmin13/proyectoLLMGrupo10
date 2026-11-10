"""Filtros para buscar solo candidatos compatibles con lo que ya está elegido.

Es la otra cara de las reglas de `reglas.py`: en vez de verificar un armado terminado, traduce
lo ya elegido a filtros de búsqueda. Así el modelo (o el botón «Cambiar») elige entre productos
que ya se sabe que encajan, y no tiene que razonar la compatibilidad.

Si a una pieza elegida le falta el dato, esa restricción no se puede aplicar: se avisa en `notas`
y la verificación final dirá «sin datos».
"""

import math

from mcp_tienda.armado.reglas import CONSUMO_BASE_W, MARGEN_FUENTE
from mcp_tienda.modelos import Producto


def filtros_compatibles(
    categoria: str, componentes: dict[str, Producto], margen: float = MARGEN_FUENTE
) -> tuple[dict, list[str]]:
    """Devuelve (filtros de atributos, notas) para buscar un producto de `categoria`.

    La pieza que hoy ocupa ese lugar se ignora: es la que se va a reemplazar.
    """
    otros = {slot: p for slot, p in componentes.items() if slot != categoria}
    filtros: dict = {}
    notas: list[str] = []

    def dato(slot: str, atributo: str):
        """Valor del atributo de una pieza elegida; None si no está elegida o no informa el dato."""
        if slot not in otros:
            return None
        valor = otros[slot].atributos.get(atributo)
        if valor is None:
            notas.append(f"{otros[slot].codigo} ({slot}) no informa '{atributo}': no se pudo filtrar por eso")
        return valor

    def potencia_disponible(*consumidores: tuple[str, str]) -> float | None:
        """Watts que quedan para la pieza buscada, según la fuente y el resto de los consumos."""
        potencia = dato("fuente", "potencia_w")
        if potencia is None:
            return None
        consumo = CONSUMO_BASE_W
        for slot, atributo in consumidores:
            if slot in otros:
                valor = dato(slot, atributo)
                if valor is None:
                    return None
                consumo += valor
        return potencia / (1 + margen) - consumo

    if categoria == "cpu":
        if (socket := dato("motherboard", "socket")) is not None:
            filtros["socket"] = socket
        if (sockets := dato("cooler", "sockets")) is not None:
            filtros["socket__en"] = sockets
        if (maximo := potencia_disponible(("gpu", "consumo_w"))) is not None:
            filtros["tdp_w__max"] = math.floor(maximo)

    elif categoria == "motherboard":
        if (socket := dato("cpu", "socket")) is not None:
            filtros["socket"] = socket
        if (tipo := dato("ram", "tipo")) is not None:
            filtros["tipo_ram"] = tipo
        if (formatos := dato("gabinete", "formatos_admitidos")) is not None:
            filtros["formato__en"] = formatos

    elif categoria == "ram":
        if (tipo := dato("motherboard", "tipo_ram")) is not None:
            filtros["tipo"] = tipo

    elif categoria == "gpu":
        if (largo := dato("gabinete", "largo_max_gpu_mm")) is not None:
            filtros["largo_mm__max"] = largo
        if (maximo := potencia_disponible(("cpu", "tdp_w"))) is not None:
            filtros["consumo_w__max"] = math.floor(maximo)

    elif categoria == "fuente":
        if "cpu" in otros:
            tdp = dato("cpu", "tdp_w")
            consumo_gpu = dato("gpu", "consumo_w") if "gpu" in otros else 0
            if tdp is not None and consumo_gpu is not None:
                filtros["potencia_w__min"] = math.ceil((tdp + consumo_gpu + CONSUMO_BASE_W) * (1 + margen))

    elif categoria == "gabinete":
        if (formato := dato("motherboard", "formato")) is not None:
            filtros["formatos_admitidos"] = formato
        if (largo := dato("gpu", "largo_mm")) is not None:
            filtros["largo_max_gpu_mm__min"] = largo

    elif categoria == "cooler":
        if (socket := dato("cpu", "socket")) is not None:
            filtros["sockets"] = socket

    return filtros, list(dict.fromkeys(notas))
