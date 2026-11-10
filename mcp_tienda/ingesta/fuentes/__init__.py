"""Fuentes de catálogo intercambiables. Todas cumplen el contrato de base.FuenteCatalogo."""

import os

from mcp_tienda.ingesta.fuentes.api import FuenteAPI
from mcp_tienda.ingesta.fuentes.base import FuenteCatalogo
from mcp_tienda.ingesta.fuentes.export_csv import FuenteCSV
from mcp_tienda.ingesta.fuentes.prueba import FuentePrueba


def obtener_fuente(nombre: str, archivo: str | None = None) -> FuenteCatalogo:
    if nombre == "prueba":
        return FuentePrueba()
    if nombre == "csv":
        if not archivo:
            raise ValueError("La fuente csv necesita --archivo")
        return FuenteCSV(archivo)
    if nombre == "api":
        return FuenteAPI(os.getenv("AMN_API_URL", ""), os.getenv("AMN_API_TOKEN"))
    raise ValueError(f"Fuente desconocida: {nombre}")


__all__ = ["FuenteAPI", "FuenteCSV", "FuenteCatalogo", "FuentePrueba", "obtener_fuente"]
