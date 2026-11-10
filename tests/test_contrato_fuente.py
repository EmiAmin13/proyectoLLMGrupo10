"""Test de contrato: el examen que tiene que aprobar cualquier fuente para entrar al sistema.

Cuando la API esté implementada, se corre con AMN_API_URL (y AMN_API_TOKEN) definidos.
"""

import os

import pytest

from mcp_tienda.ingesta.fuentes import FuenteAPI, FuenteCSV, FuentePrueba
from mcp_tienda.ingesta.fuentes.export_csv import parsear_precio
from mcp_tienda.modelos import ProductoCrudo

CSV_EJEMPLO = """Código;Producto;Detalle;Rubro;Marca;Precio;Stock
P-1001;Fuente Corsair CV650;650W 80 Plus Bronze;Fuentes;Corsair;$ 89.000,00;5
P-1002;Cable HDMI 2 m;HDMI macho a HDMI macho;Cables;Netmak;6.500;0
"""


def _fuente_csv(tmp_path):
    ruta = tmp_path / "export.csv"
    ruta.write_text(CSV_EJEMPLO, encoding="utf-8")
    columnas = {"codigo": "Código", "nombre": "Producto", "descripcion": "Detalle", "categoria": "Rubro",
                "marca": "Marca", "precio": "Precio", "stock": "Stock"}
    return FuenteCSV(ruta, columnas=columnas, separador=";")


def _fuentes(tmp_path):
    fuentes = [FuentePrueba(), _fuente_csv(tmp_path)]
    if os.getenv("AMN_API_URL"):
        fuentes.append(FuenteAPI(os.environ["AMN_API_URL"], os.getenv("AMN_API_TOKEN")))
    return fuentes


@pytest.fixture(params=["prueba", "csv", "api"])
def fuente(request, tmp_path):
    if request.param == "api" and not os.getenv("AMN_API_URL"):
        pytest.skip("Sin AMN_API_URL: la fuente API todavía no está disponible")
    return {f.nombre: f for f in _fuentes(tmp_path)}[request.param]


def test_contrato(fuente):
    productos = list(fuente.iterar_productos())
    assert productos, "la fuente no devolvió productos"
    assert all(isinstance(p, ProductoCrudo) for p in productos)
    codigos = [p.codigo for p in productos]
    assert len(codigos) == len(set(codigos)), "hay códigos repetidos"
    assert all(p.precio > 0 and p.stock >= 0 and p.nombre.strip() for p in productos)
    assert all(p.categoria.strip() for p in productos), "todo producto necesita categoría de origen"


def test_csv_mapea_columnas(tmp_path):
    productos = list(_fuente_csv(tmp_path).iterar_productos())
    assert productos[0].precio == 89000.0 and productos[0].stock == 5
    assert productos[1].precio == 6500.0 and productos[1].categoria == "Cables"


@pytest.mark.parametrize("texto, esperado", [
    ("$ 145.000,50", 145000.5), ("145000", 145000.0), ("145.000", 145000.0), ("145,5", 145.5),
    ("1.234.567", 1234567.0),
])
def test_parsear_precio_argentino(texto, esperado):
    assert parsear_precio(texto) == esperado


def test_fuente_api_avisa_que_falta():
    with pytest.raises(NotImplementedError):
        list(FuenteAPI("https://ejemplo.invalid").iterar_productos())
