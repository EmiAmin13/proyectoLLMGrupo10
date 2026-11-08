import pytest

from mcp_tienda.armado.reglas import verificar_compatibilidad
from mcp_tienda.modelos import Configuracion, Producto


def producto(categoria: str, codigo: str = None, precio: float = 1000, **atributos) -> Producto:
    return Producto(codigo=codigo or categoria.upper(), nombre=codigo or categoria, categoria=categoria,
                    categoria_origen=categoria, precio=precio, stock=1, atributos=atributos)


def armado_valido(**reemplazos) -> dict:
    base = {
        "cpu": producto("cpu", socket="AM4", nucleos=6, tdp_w=65),
        "motherboard": producto("motherboard", socket="AM4", tipo_ram="DDR4", formato="Micro-ATX"),
        "ram": producto("ram", tipo="DDR4", capacidad_gb=16, frecuencia_mhz=3200),
        "gpu": producto("gpu", vram_gb=8, consumo_w=115, largo_mm=227),
        "almacenamiento": producto("almacenamiento", tipo="NVMe", capacidad_gb=1000),
        "fuente": producto("fuente", potencia_w=550, certificacion="80 Plus Bronze"),
        "gabinete": producto("gabinete", formatos_admitidos=["Micro-ATX", "Mini-ITX"], largo_max_gpu_mm=350),
    }
    base.update(reemplazos)
    return base


def estados(config: Configuracion) -> dict[str, str]:
    return {r.regla: r.estado for r in verificar_compatibilidad(config).resultados}


def test_armado_valido_cumple_todo():
    config = Configuracion(componentes=armado_valido())
    reporte = verificar_compatibilidad(config)
    assert reporte.estado_general == "compatible"
    assert set(estados(config).values()) == {"cumple"}
    assert config.total == 7000


@pytest.mark.parametrize("reemplazo, regla", [
    ({"cpu": producto("cpu", socket="AM5", tdp_w=65)}, "socket_cpu_placa"),
    ({"ram": producto("ram", tipo="DDR5")}, "tipo_ram"),
    ({"fuente": producto("fuente", potencia_w=300)}, "potencia_fuente"),
    ({"gabinete": producto("gabinete", formatos_admitidos=["Mini-ITX"], largo_max_gpu_mm=400)},
     "formato_placa_gabinete"),
    ({"gpu": producto("gpu", consumo_w=115, largo_mm=360)}, "largo_gpu_gabinete"),
])
def test_cada_regla_detecta_su_incompatibilidad(reemplazo, regla):
    config = Configuracion(componentes=armado_valido(**reemplazo))
    e = estados(config)
    assert e[regla] == "no_cumple"
    assert verificar_compatibilidad(config).estado_general == "incompatible"


def test_potencia_con_margen():
    # Consumo 65 + 115 + 75 = 255 W; con 30 % de margen hacen falta 331,5 W.
    justa = Configuracion(componentes=armado_valido(fuente=producto("fuente", potencia_w=332)))
    corta = Configuracion(componentes=armado_valido(fuente=producto("fuente", potencia_w=331)))
    assert estados(justa)["potencia_fuente"] == "cumple"
    assert estados(corta)["potencia_fuente"] == "no_cumple"


def test_sin_gpu_no_evalua_largo_y_calcula_consumo_sin_gpu():
    componentes = armado_valido()
    del componentes["gpu"]
    config = Configuracion(componentes=componentes)
    e = estados(config)
    assert "largo_gpu_gabinete" not in e
    detalle = next(r.detalle for r in verificar_compatibilidad(config).resultados if r.regla == "potencia_fuente")
    assert "GPU 0" in detalle


@pytest.mark.parametrize("reemplazo, regla", [
    ({"cpu": producto("cpu", socket=None, tdp_w=65)}, "socket_cpu_placa"),
    ({"motherboard": producto("motherboard", socket="AM4", tipo_ram=None, formato="Micro-ATX")}, "tipo_ram"),
    ({"gpu": producto("gpu", consumo_w=None, largo_mm=227)}, "potencia_fuente"),
    ({"gabinete": producto("gabinete", formatos_admitidos=["Micro-ATX"], largo_max_gpu_mm=None)},
     "largo_gpu_gabinete"),
])
def test_falta_un_atributo_da_sin_datos_nunca_cumple(reemplazo, regla):
    config = Configuracion(componentes=armado_valido(**reemplazo))
    resultado = next(r for r in verificar_compatibilidad(config).resultados if r.regla == regla)
    assert resultado.estado == "sin_datos"
    assert "no informa" in resultado.detalle
    assert verificar_compatibilidad(config).estado_general == "sin_confirmar"


def test_falta_pieza_obligatoria_da_sin_datos():
    componentes = armado_valido()
    del componentes["fuente"]
    resultado = next(r for r in verificar_compatibilidad(Configuracion(componentes=componentes)).resultados
                     if r.regla == "potencia_fuente")
    assert resultado.estado == "sin_datos" and "fuente" in resultado.detalle


def test_cooler_socket():
    ok = Configuracion(componentes=armado_valido(cooler=producto("cooler", sockets=["AM4", "AM5"])))
    mal = Configuracion(componentes=armado_valido(cooler=producto("cooler", sockets=["LGA1700"])))
    assert estados(ok)["socket_cooler"] == "cumple"
    assert estados(mal)["socket_cooler"] == "no_cumple"


def test_producto_en_lugar_equivocado_se_rechaza():
    with pytest.raises(ValueError):
        Configuracion(componentes={"cpu": producto("gpu")})


def test_armado_real_del_catalogo(catalogo):
    codigos = {"cpu": "CPU002", "motherboard": "MOT003", "ram": "RAM003", "gpu": "GPU003",
               "almacenamiento": "ALM003", "fuente": "FUE006", "gabinete": "GAB004"}
    config = Configuracion(componentes={s: catalogo.obtener(c) for s, c in codigos.items()})
    assert verificar_compatibilidad(config).estado_general == "compatible"
