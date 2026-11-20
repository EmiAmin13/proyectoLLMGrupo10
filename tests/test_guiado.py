"""Paso 16 (5.2): selección determinista de candidatos por presupuesto sin gama dura."""

from pathlib import Path

import pytest

import armado
from mcp_tienda.armado.entrevista import siguiente
from mcp_tienda.armado.guiado import (candidatos_para_paso, etiqueta_opcion, lugares_del_armado,
                                      presupuesto_de_la_pieza, siguiente_lugar_faltante)
from mcp_tienda.armado.gamas import clasificar_gama
from mcp_tienda.cliente import ClienteTienda
from mcp_tienda.config import RAIZ
from tests.conftest import TABLA_GAMAS

CATALOGO_REAL = RAIZ / "datos" / "catalogo_real.sqlite"

PERFIL_OFICINA = siguiente({
    "uso": "Oficina o estudio", "multitarea": "Lo normal", "archivos": "No tanto", "mejora": "No",
})["perfil"]

PERFIL_1440P = siguiente({
    "uso": "Jugar", "monitor": "Un monitor 2K (1440p)", "transmitir": "No",
    "multitarea": "Lo normal", "archivos": "No tanto", "mejora": "No",
})["perfil"]

PERFIL_EDICION = siguiente({
    "uso": "Diseño o edición de video", "tipo_de_trabajo": "Edición de video",
    "multitarea": "Sí, muchos", "archivos": "Sí, muchos", "mejora": "Sí",
})["perfil"]


def test_presupuesto_de_la_pieza_recalcula_con_lo_elegido():
    inicial_gpu = presupuesto_de_la_pieza("gpu", 2_800_000, {}, perfil=PERFIL_1440P)
    # CPU muy barata deja más presupuesto libre -> sube el objetivo de la GPU respecto a una CPU cara.
    con_cpu_barata = presupuesto_de_la_pieza(
        "gpu", 2_800_000, {"cpu": {"precio": 150_000}}, perfil=PERFIL_1440P
    )
    con_cpu_cara = presupuesto_de_la_pieza(
        "gpu", 2_800_000, {"cpu": {"precio": 1_200_000}}, perfil=PERFIL_1440P
    )
    assert inicial_gpu["objetivo"] is not None
    assert con_cpu_barata["restante"] == 2_650_000
    assert con_cpu_cara["restante"] == 1_600_000
    assert con_cpu_barata["objetivo"] > con_cpu_cara["objetivo"]


def test_lugares_y_siguiente_faltante_dependen_de_cpu_y_perfil(cliente):
    cfg = armado.nueva(1_000_000, "Oficina")
    assert siguiente_lugar_faltante(cfg, PERFIL_OFICINA) == "cpu"
    assert "gpu" not in lugares_del_armado(cfg, PERFIL_OFICINA)

    # CPU004 no trae cooler ni video integrado -> agrega cooler y gpu al camino.
    cfg = armado.poner_componente(cfg, "cpu", "CPU004", cliente)
    lugares = lugares_del_armado(cfg, PERFIL_OFICINA)
    assert "gpu" in lugares and "cooler" in lugares
    assert siguiente_lugar_faltante(cfg, PERFIL_OFICINA) == "motherboard"


def test_candidatos_cpu_sin_gama_dura_ofrecen_intel_y_amd(cliente, monkeypatch):
    monkeypatch.setenv("AMN_TABLA_GAMAS", str(TABLA_GAMAS))
    cfg = armado.nueva(2_800_000, "Juegos 1080p")
    perfil = siguiente({
        "uso": "Jugar", "monitor": "Un monitor común (1080p)", "transmitir": "No",
        "multitarea": "Lo normal", "archivos": "No tanto", "mejora": "No",
    })["perfil"]

    res = candidatos_para_paso("cpu", cfg, perfil, None, cliente)
    assert res["sin_candidatos"] is False
    prods = res["productos"]
    assert 3 <= len(prods) <= 4
    marcas = {p.get("marca") for p in prods}
    assert {"Intel", "AMD"} <= marcas or any("Intel" in p["nombre"] for p in prods) and any("AMD" in p["nombre"] for p in prods)

    # Sin filtro duro de gama: con presupuesto alto, un perfil medio puede incluir gamas vecinas si entran.
    gamas = {clasificar_gama(p["nombre"], "cpu", TABLA_GAMAS) for p in prods} - {None}
    assert gamas   # clasificó opciones de la tabla


def test_candidatos_prioriza_requisito_del_juego_y_calcula_ram_doble(cliente):
    cfg = armado.poner_componente(armado.nueva(5_000_000, "Edición de video"), "cpu", "CPU006", cliente)
    cfg = armado.poner_componente(cfg, "motherboard", "MOT007", cliente)

    reqs = {"codigos_en_tienda": ["GPU004"]}
    res_gpu = candidatos_para_paso("gpu", cfg, PERFIL_EDICION, reqs, cliente)
    assert res_gpu["productos"][0]["codigo"] == "GPU004"

    res_ram = candidatos_para_paso("ram", cfg, PERFIL_EDICION, None, cliente)
    assert res_ram["productos"]
    for p in res_ram["productos"]:
        assert p["cantidad_sugerida"] * p["atributos"]["capacidad_gb"] >= 32
        assert "[" + p["codigo"] + "]" in etiqueta_opcion(p, "ram", p["cantidad_sugerida"])


@pytest.mark.skipif(not CATALOGO_REAL.exists(), reason="Falta datos/catalogo_real.sqlite")
def test_recorrido_guiado_completo_en_catalogo_real():
    tabla_real = RAIZ / "rag" / "docs" / "tabla_cpu_gpu_por_gama.md"
    real = ClienteTienda(catalogo_db=CATALOGO_REAL, entorno={"AMN_TABLA_GAMAS": str(tabla_real)})
    try:
        for nombre_caso, presupuesto, perfil in (
            ("1440p", 4_500_000, PERFIL_1440P),
            ("oficina", 1_000_000, PERFIL_OFICINA),
        ):
            cfg = armado.nueva(presupuesto, perfil["nombre"])
            while (lugar := siguiente_lugar_faltante(cfg, perfil)) is not None:
                paso = candidatos_para_paso(lugar, cfg, perfil, None, real)
                assert not paso["sin_candidatos"], f"{nombre_caso} sin candidatos en {lugar}: {paso}"
                elegido = paso["productos"][0]
                cant = elegido.get("cantidad_sugerida", 1) if lugar == "ram" else 1
                cfg = armado.poner_componente(cfg, lugar, elegido["codigo"], real, cantidad=cant)
            assert armado.faltantes(cfg) == []
            assert cfg["reporte"]["estado_general"] in ("compatible", "sin_confirmar")
            assert not armado.motivos_para_no_confirmar(cfg), f"{nombre_caso}: {armado.motivos_para_no_confirmar(cfg)}"
    finally:
        real.cerrar()
