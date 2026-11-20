"""Paso 16 (5.1): evitar cero candidatos cuando faltan atributos en el catálogo.

Reproduce el caso detectado en la demo con «juegos a 1440p» (`CPU004` sin `generacion`
y placas AM4 sin atributos de escalabilidad), verificando que:
- no se oculten candidatos por datos faltantes (`sin_dato`);
- cada producto devuelto informe qué regla/atributo quedó sin datos (`notas_compatibilidad`);
- las piezas que sí incumplen un filtro o una regla sigan descartándose;
- si realmente no hay candidatos, se devuelva `sin_candidatos=True` con motivo y sugerencia.
"""

import json
from pathlib import Path

import pytest

from mcp_tienda import servidor
from mcp_tienda.catalogo import Catalogo
from mcp_tienda.config import RAIZ
from mcp_tienda.modelos import Producto

CATALOGO_REAL = RAIZ / "datos" / "catalogo_real.sqlite"


def _p(codigo: str, nombre: str, categoria: str, precio: float, stock: int = 5, **atributos) -> Producto:
    return Producto(
        codigo=codigo,
        nombre=nombre,
        categoria=categoria,
        categoria_origen=categoria,
        precio=precio,
        stock=stock,
        atributos=atributos,
    )


def test_cpu004_sin_generacion_devuelve_placas_am4_con_nota_sin_datos(tmp_path, monkeypatch):
    ruta = tmp_path / "sin_datos.sqlite"
    Catalogo(ruta).recrear([
        _p("CPU004", "Micro AMD Ryzen 7 5700X", "cpu", 198_000, socket="AM4", video_integrado="no", incluye_cooler="no"),
        _p("MOT001", "ASUS PRIME A520M-K SAM4", "motherboard", 92_000, socket="AM4", tipo_ram="DDR4", formato="Micro-ATX"),
        _p("MOT003", "GIGABYTE B550M DS3H AM4", "motherboard", 135_000, socket="AM4", tipo_ram="DDR4", formato="Micro-ATX"),
        _p("MOT010", "ASUS PRIME B760M 1700", "motherboard", 145_000, socket="LGA1700", tipo_ram="DDR4", formato="Micro-ATX"),
    ])
    monkeypatch.setenv("AMN_CATALOGO_DB", str(ruta))

    # Simula lo que pide «juegos a 1440p» cuando además hay filtros de placa escalable sin informar en el catálogo.
    res = servidor.buscar_productos(
        categoria="motherboard",
        compatible_con={"cpu": "CPU004"},
        para_lugar="motherboard",
        atributos={"ranuras_ram__min": 4, "ranuras_m2__min": 2},
    )
    datos = json.loads(res.content[0].text)
    codigos = [p["codigo"] for p in datos["productos"]]
    assert codigos == ["MOT001", "MOT003"]
    assert "MOT010" not in codigos
    for prod in datos["productos"]:
        notas = " ".join(prod.get("notas_compatibilidad", []))
        assert "generación sin datos" in notas
        assert "ranuras_ram" in notas

    # La verificación final sigue marcando generación como sin_datos (sin datos no hay afirmación).
    rep = json.loads(servidor.verificar_compatibilidad(cpu="CPU004", motherboard="MOT003").content[0].text)
    gen = next(r for r in rep["resultados"] if r["regla"] == "generacion_cpu_placa")
    assert gen["estado"] == "sin_datos"


def test_relajar_sin_dato_igual_excluye_productos_que_incumplen(tmp_path, monkeypatch):
    ruta = tmp_path / "incumple.sqlite"
    Catalogo(ruta).recrear([
        _p("CPU002", "Ryzen 5 5600", "cpu", 150_000, socket="AM4", generacion="3"),
        _p("MOT_CHICA", "Placa AM4 2 slots", "motherboard", 90_000, socket="AM4", generaciones=["3"], ranuras_ram=2, ranuras_m2=1),
        _p("MOT_SIN_DATO", "Placa AM4 sin dato slots", "motherboard", 110_000, socket="AM4", generaciones=["3"]),
    ])
    monkeypatch.setenv("AMN_CATALOGO_DB", str(ruta))

    res = servidor.buscar_productos(
        categoria="motherboard",
        compatible_con={"cpu": "CPU002"},
        para_lugar="motherboard",
        atributos={"ranuras_ram__min": 4, "ranuras_m2__min": 2},
    )
    datos = json.loads(res.content[0].text)
    assert [p["codigo"] for p in datos["productos"]] == ["MOT_SIN_DATO"]
    assert any("ranuras_ram sin datos" in n for n in datos["productos"][0]["notas_compatibilidad"])


def test_sin_candidatos_devuelve_respuesta_cerrada_y_sugerencia(tmp_path, monkeypatch):
    ruta = tmp_path / "vacio.sqlite"
    Catalogo(ruta).recrear([
        _p("CPU_AM5", "Ryzen 5 7600", "cpu", 250_000, socket="AM5", generacion="7000"),
        _p("MOT_1700", "Placa 1700", "motherboard", 120_000, socket="LGA1700", generaciones=["12"]),
    ])
    monkeypatch.setenv("AMN_CATALOGO_DB", str(ruta))

    res = servidor.buscar_productos(
        categoria="motherboard",
        compatible_con={"cpu": "CPU_AM5"},
        para_lugar="motherboard",
    )
    datos = json.loads(res.content[0].text)
    assert datos["cantidad"] == 0
    assert datos["sin_candidatos"] is True
    assert "CPU_AM5" in datos["motivo"]
    assert "procesador" in datos["sugerencia"].lower()


@pytest.mark.skipif(not CATALOGO_REAL.exists(), reason="Falta datos/catalogo_real.sqlite")
def test_catalogo_real_cpu_sin_generacion_o_filtros_faltantes_no_da_cero(monkeypatch):
    monkeypatch.setenv("AMN_CATALOGO_DB", str(CATALOGO_REAL))
    cat = Catalogo(CATALOGO_REAL)
    cpu_am4 = next(
        (p for p in cat.buscar(categoria="cpu", solo_con_stock=True, limite=100) if p.atributos.get("socket") == "AM4"),
        None,
    )
    assert cpu_am4 is not None
    res = servidor.buscar_productos(
        categoria="motherboard",
        compatible_con={"cpu": cpu_am4.codigo},
        para_lugar="motherboard",
        atributos={"ranuras_ram__min": 4, "ranuras_m2__min": 2},
    )
    datos = json.loads(res.content[0].text)
    assert datos["cantidad"] >= 1
