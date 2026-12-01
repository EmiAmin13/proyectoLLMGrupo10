"""Fase 6b del plan V2: problemas de datos del catálogo que no se arreglan con un modelo mejor.

1. Monitores y cámaras salen de «otros» con un clasificador por reglas (nombre + categoría de la tienda).
2. Los estabilizadores y protectores cargados como UPS llevan `tipo`, y `categoria=ups` filtra tipo=ups.
3. 1 TB se guarda como 1000 pero se pide como 1024: los filtros de capacidad comparan con ±3 %.
"""

import json

import pytest
import yaml

from evaluacion.calidad_catalogo import ETIQUETADOS_6B, PRECISION_MINIMA, evaluar_clasificacion
from mcp_tienda import servidor
from mcp_tienda.catalogo import Catalogo
from mcp_tienda.esquemas import normalizar_categoria
from mcp_tienda.ingesta.cargar import procesar, reclasificar
from mcp_tienda.ingesta.clasificador import clasificar
from mcp_tienda.ingesta.extraccion import extraer_atributos, tipo_de_ups
from mcp_tienda.modelos import Producto, ProductoCrudoAMN


def _clasificar(nombre: str, categoria_origen: str) -> str:
    return clasificar(nombre, categoria_origen, normalizar_categoria(categoria_origen))


# --- 1. Clasificador de monitores y cámaras -----------------------------------------------------------

@pytest.mark.parametrize("nombre, origen, esperado", [
    ('MON.27"   VGA/HDMI     T35F      SAMSUNG', "Monitores LCD, LED y CRT", "monitores"),
    ('MON.LFD 43"   HDMIx3/DP QM43B 24/7 SAMSU', "Monitores LFD", "monitores"),
    ("CAM.IP WLESS TAPO C310      2K/  /EXT", "Camaras IP y Accesorios Seg.", "camaras"),
    ("CAMARA CCTV    PLEX                 600L", "Camaras de Seguridad y Placas", "camaras"),
    ("WEBCAM 1080p LOGITECH C920s PRO", "Camaras Web (WebCam)", "camaras"),
    ("LOGITECH VIDEO CONFERENCIA RALLY PLUS", "Camaras Web (WebCam)", "camaras"),
    ("CAMARA ACTION CAM NISUTA 4K  CA4K  Wi-Fi", "Camaras Digitales y Portaretr.", "camaras"),
    # Accesorios y productos parecidos: quedan en «otros».
    ("LENTE P/CAMARA SEGURIDAD 2,8mm G.ANGULAR", "Camaras IP y Accesorios Seg.", "otros"),
    ("EXTENSOR VIDEO BALUN BNC           P/UTP", "Camaras IP y Accesorios Seg.", "otros"),
    ("CAPTURADORA PCI  P/ 4 CAMARAS     30 FPS", "Camaras de Seguridad y Placas", "otros"),
    ("SOPORTE P/CAMARA DE VIGILANCIA", "Camaras de Seguridad y Placas", "otros"),
    ("TAPA DE PRIVACIDAD P/WEBCAM", "Camaras Web (WebCam)", "otros"),
    ("ESTUCHE P/CAMARA CASELOGIC TBC-301", "Fundas PC/Impr/Camara Tripode", "otros"),
    ("TEC+MOU+AURIC+WEBCAM TRUST QOBY      USB", "Teclados", "otros"),
    ("SOPORTE MONITOR IT-STE          INTELAID", "Accesorios y Adaptadores", "otros"),
    ('FUNDA P/MONITOR 15" LCD             EACH', "Fundas PC/Impr/Camara Tripode", "otros"),
    ("FUENTE MON P/SAMSUNG     45W 14,8V 3,05A", "Accesorios para Notebooks", "otros"),
    ("MONOPOD BLT C/TRIPODE              1,58m", "Accesorios para celulares", "otros"),
    ("MICROSCOPIO DIG. USB 200x C/LUZ   NISUTA", "Camaras de Seguridad y Placas", "otros"),
])
def test_clasificador_monitores_y_camaras(nombre, origen, esperado):
    assert _clasificar(nombre, origen) == esperado


def test_clasificador_no_toca_categorias_con_esquema_propio():
    assert clasificar("CABLE USB A a CAMARA CANON", "Cables Externos USB", "cables") == "cables"
    assert clasificar("UPS APC BACK 650VA", "Estabilizadores, UPS y Protec.", "ups") == "ups"


def test_ingesta_amn_lleva_el_monitor_a_su_categoria_con_atributos():
    crudo = ProductoCrudoAMN(
        codigo="AR27FI", nombre='MON.GAMER 27"   HDMIx2/DPx2 210Hz ARKHAM', categoria="Monitores LCD, LED y CRT",
        precio=500000, stock=3,
        descripcion="CONECTOR: HDMIx2, DPx2     -FORM: 16:9 WIDE\nRESOL.: 2560x1440 210Hz    -PANEL: FAST IPS QHD 2K")
    producto = procesar(crudo)
    assert producto.categoria == "monitores"
    assert producto.atributos == {"pulgadas": 27.0, "resolucion": "QHD", "hz": 210, "panel": "IPS"}


def test_extraccion_monitor_panel_que_no_dice_tipo_queda_sin_datos():
    a = extraer_atributos("monitores", 'MON.18,5" VGA/HDMI     193V5/55  PHILIPS',
                          "RESOL.: 1366x768  60Hz -PANEL: LCD TFT")
    assert a == {"pulgadas": 18.5, "resolucion": "HD", "hz": 60, "panel": None}


@pytest.mark.parametrize("nombre, desc, esperado", [
    ("CAM.IP WLESS TAPO C216      2K/PT/EXT/IA", "EXTERIOR IP65\nRESOLUCION: 2304x1296p,30fps\nCONEXION: Wi-Fi",
     {"tipo": "seguridad", "resolucion": "2K", "ubicacion": "exterior", "conexion": "WiFi"}),
    ("CAM.IP WLESS TAPO C100     FHD/  /INT", "RESOLUCION: 1920x1080p,15fps",
     {"tipo": "seguridad", "resolucion": "FHD", "ubicacion": "interior", "conexion": "WiFi"}),
    ("CAMARA CCTV    PLEX                 600L", "CCD SONY 600 TVL - BNC\nNORMAS: PAL (752x582), NTSC (768x494)",
     {"tipo": "seguridad", "resolucion": "SD", "ubicacion": None, "conexion": "BNC"}),
    ("WEBCAM  720p LOGITECH C270", "720p HD - USB 2.0",
     {"tipo": "web", "resolucion": "HD", "ubicacion": "interior", "conexion": "USB"}),
    ("WEBCAM 2160p LOGITECH MX BRIO    GRAFITO", "RESOLUCION VIDEO 4K/30fps - FHD/60fps",
     {"tipo": "web", "resolucion": "4K", "ubicacion": "interior", "conexion": None}),
])
def test_extraccion_camaras(nombre, desc, esperado):
    assert extraer_atributos("camaras", nombre, desc) == esperado


def test_conjunto_etiquetado_a_mano_cumple_la_precision():
    """Criterio de salida de la fase 6b: precisión >= 95 % sobre 30 productos etiquetados a mano."""
    r = evaluar_clasificacion(yaml.safe_load(ETIQUETADOS_6B.read_text(encoding="utf-8"))["productos"])
    assert r["productos"] == 30
    assert r["precision"] >= PRECISION_MINIMA, r["errores"]
    assert r["recall"] >= PRECISION_MINIMA, r["errores"]


# --- 2. Tipo de UPS -----------------------------------------------------------------------------------

@pytest.mark.parametrize("nombre, esperado", [
    ("UPS APC BACK         650VA INTERACT  USB", "ups"),
    ("APC Back-UPS BX600MI", "ups"),
    ("UPS FORZA MINI P/ROUTER + POWERBANK", "ups"),
    ("ESTABILIZADOR  1200 VA FVR-1202A   FORZA", "estabilizador"),
    ("PROTECTOR DE TENSION FVP-1202B 1T  FORZA", "zapatilla"),
    ("ZAPATILLA 220V x4 C/LLAVE  1,5m", "zapatilla"),
    ("Lyonn CTB-800", None),   # el nombre no lo dice: sin datos, no se adivina
])
def test_tipo_de_ups(nombre, esperado):
    assert tipo_de_ups(nombre) == esperado
    assert extraer_atributos("ups", nombre, "")["tipo"] == esperado


# --- 3. Capacidad 1000 / 1024 / 960 -------------------------------------------------------------------

def _producto(codigo: str, categoria: str, nombre: str = "", precio: float = 1000, **atributos) -> Producto:
    return Producto(codigo=codigo, nombre=nombre or codigo, categoria=categoria, categoria_origen=categoria,
                    precio=precio, stock=5, atributos=atributos)


@pytest.fixture
def base_chica(tmp_path, monkeypatch) -> Catalogo:
    """Una base mínima con los casos de la fase 6b. El servidor MCP la lee por AMN_CATALOGO_DB."""
    ruta = tmp_path / "catalogo.sqlite"
    catalogo = Catalogo(ruta)
    catalogo.recrear([
        _producto("SSD1000", "almacenamiento", "SSD 1TB NV3", tipo="NVMe", capacidad_gb=1000),
        _producto("SSD1024", "almacenamiento", "SSD 1TB", tipo="NVMe", capacidad_gb=1024),
        _producto("SSD960", "almacenamiento", "SSD 960GB", tipo="SSD SATA", capacidad_gb=960),
        _producto("SSD2000", "almacenamiento", "SSD 2TB", tipo="NVMe", capacidad_gb=2000),
        _producto("UPS650", "ups", "UPS APC 650VA", precio=100, tipo="ups", va=650),
        _producto("UPSSIN", "ups", "Lyonn CTB-800", precio=200, tipo=None, va=800),
        _producto("EST1200", "ups", "ESTABILIZADOR 1200 VA", precio=50, tipo="estabilizador", va=1200),
        _producto("PROT01", "ups", "PROTECTOR DE TENSION", precio=30, tipo="zapatilla", va=None),
        _producto("MON27", "monitores", 'MON.27" FHD', pulgadas=27.0, resolucion="FHD", hz=75, panel="IPS"),
        _producto("MON22", "monitores", 'MON.21,5" FHD', pulgadas=21.5, resolucion="FHD", hz=60, panel="TN"),
        _producto("CAMEXT", "camaras", "CAM.IP EXT", tipo="seguridad", resolucion="2K", ubicacion="exterior",
                  conexion="WiFi"),
        _producto("CAMINT", "camaras", "CAM.IP INT", tipo="seguridad", resolucion="FHD", ubicacion="interior",
                  conexion="WiFi"),
    ])
    monkeypatch.setenv("AMN_CATALOGO_DB", str(ruta))
    return catalogo


def _codigos(productos) -> set[str]:
    return {p.codigo for p in productos}


@pytest.mark.parametrize("pedido", [1000, 1024])
def test_capacidad_1tb_iguala_1000_y_1024_pero_no_960(base_chica, pedido):
    r = base_chica.buscar(categoria="almacenamiento", atributos={"capacidad_gb": pedido}, limite=20)
    assert _codigos(r) == {"SSD1000", "SSD1024"}


def test_capacidad_960_no_es_1tb(base_chica):
    r = base_chica.buscar(categoria="almacenamiento", atributos={"capacidad_gb": 960}, limite=20)
    assert _codigos(r) == {"SSD960"}


def test_capacidad_minima_usa_la_misma_tolerancia(base_chica):
    r = base_chica.buscar(categoria="almacenamiento", atributos={"capacidad_gb__min": 1024}, limite=20)
    assert _codigos(r) == {"SSD1000", "SSD1024", "SSD2000"}
    r = base_chica.buscar(categoria="almacenamiento", atributos={"capacidad_gb__max": 1000}, limite=20)
    assert _codigos(r) == {"SSD1000", "SSD1024", "SSD960"}


def test_atributos_sin_tolerancia_comparan_exacto(base_chica):
    r = base_chica.buscar(categoria="ups", atributos={"va": 640}, limite=20)
    assert r == []


# --- buscar_productos (servidor MCP) ------------------------------------------------------------------

def _buscar(**kwargs) -> dict:
    return json.loads(servidor.buscar_productos(**kwargs).content[0].text)


def test_buscar_ups_excluye_estabilizadores_y_lo_avisa(base_chica):
    r = _buscar(categoria="ups", limite=10)
    assert {p["codigo"] for p in r["productos"]} == {"UPS650", "UPSSIN"}   # sin dato de tipo: no se esconde
    assert any("Se excluyeron 2 estabilizadores" in n for n in r["notas"])


def test_buscar_ups_respeta_el_pedido_de_estabilizador(base_chica):
    r = _buscar(categoria="ups", atributos={"tipo": "estabilizador"})
    assert [p["codigo"] for p in r["productos"]] == ["EST1200"]
    r = _buscar(categoria="ups", texto="estabilizador")
    assert "EST1200" in {p["codigo"] for p in r["productos"]}
    assert not any("Se excluyeron" in n for n in r.get("notas", []))


def test_buscar_productos_acepta_monitores_y_camaras(base_chica):
    r = _buscar(categoria="monitores", atributos={"pulgadas__min": 24})
    assert [p["codigo"] for p in r["productos"]] == ["MON27"]
    r = _buscar(categoria="camaras", atributos={"ubicacion": "exterior"})
    assert [p["codigo"] for p in r["productos"]] == ["CAMEXT"]


def test_buscar_ssd_de_1024_encuentra_el_de_1000(base_chica):
    """El caso cat_ssd: el modelo pide 1024 GB y el NV3 de 1 TB está guardado como 1000."""
    r = _buscar(categoria="almacenamiento", texto="ssd", atributos={"capacidad_gb": 1024}, limite=10)
    assert "SSD1000" in {p["codigo"] for p in r["productos"]}


# --- Reclasificar una base ya cargada -----------------------------------------------------------------

def test_reclasificar_mueve_de_otros_y_completa_tipo_de_ups():
    monitor = Producto(codigo="M1", nombre='MON.24"   VGA/HDMI     LS24D300  SAMSUNG', categoria="otros",
                       categoria_origen="Monitores LCD, LED y CRT", precio=1, stock=1,
                       descripcion="RESOL.: 1920x1080 100Hz-PANEL: IPS FHD")
    assert reclasificar(monitor).categoria == "monitores"
    assert reclasificar(monitor).atributos["hz"] == 100
    estabilizador = Producto(codigo="E1", nombre="ESTABILIZADOR  1000 VA POWERSAFE 2I  TRV", categoria="ups",
                             categoria_origen="Estabilizadores, UPS y Protec.", precio=1, stock=1)
    assert reclasificar(estabilizador).atributos["tipo"] == "estabilizador"
    cpu = Producto(codigo="C1", nombre="Ryzen 5 5600", categoria="cpu", categoria_origen="Micros", precio=1, stock=1,
                   atributos={"socket": "AM4"})
    assert reclasificar(cpu) is cpu   # las piezas de PC no se tocan (necesitan la descripción interna)
