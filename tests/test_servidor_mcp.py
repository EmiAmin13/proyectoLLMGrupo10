"""Paso 3: servidor MCP de la tienda y puente sincrónico.

Los tests levantan el servidor real (`python -m mcp_tienda.servidor`) por stdio, una sola vez,
sobre el catálogo de prueba temporal, y le hablan a través de mcp_tienda/cliente.py.
"""

import json

from langchain_core.messages import ToolMessage

from agente import crear_agente, eventos
from mcp_tienda.armado.candidatos import filtros_compatibles
from tests.falsos import llamada, modelo_con, texto
from tools import Context, crear_tools

ARMADO = {"cpu": "CPU002", "motherboard": "MOT003", "ram": "RAM003", "gpu": "GPU003",
          "almacenamiento": "ALM003", "fuente": "FUE006", "gabinete": "GAB004"}


def test_el_servidor_expone_solo_las_tres_tools(cliente):
    nombres = sorted(t.name for t in cliente.tools())
    assert nombres == ["buscar_productos", "obtener_producto", "verificar_compatibilidad"]


def test_no_existe_ninguna_tool_para_confirmar(cliente):
    """El pedido lo confirma siempre el usuario: el agente no tiene con qué hacerlo."""
    for tool in crear_tools(cliente):
        assert "confirm" not in tool.name.lower(), tool.name
        assert "pedido" not in tool.name.lower(), tool.name


def test_buscar_productos_texto_corto_al_modelo_y_datos_completos_al_artifact(cliente):
    texto_modelo, datos = cliente.llamar("buscar_productos", categoria="cables",
                                         atributos={"conector_a": "HDMI", "largo_m": 2})
    para_el_modelo = json.loads(texto_modelo)
    assert [p["codigo"] for p in para_el_modelo["productos"]] == ["CAB002"]
    assert "descripcion" not in para_el_modelo["productos"][0]   # el modelo no carga con la descripción
    completo = datos["productos"][0]                              # la interfaz sí la recibe, sin HTML
    assert completo["codigo"] == "CAB002" and completo["descripcion"] and "<" not in completo["descripcion"]
    assert {"precio", "stock", "atributos", "imagen", "url"} <= set(completo)


def test_las_tools_son_sincronicas_y_devuelven_toolmessage_con_artifact(cliente):
    buscar = next(t for t in cliente.tools() if t.name == "buscar_productos")
    mensaje = buscar.invoke({"type": "tool_call", "id": "1", "name": "buscar_productos",
                             "args": {"categoria": "ups", "limite": 2}})
    assert isinstance(mensaje, ToolMessage)
    assert isinstance(mensaje.content, str) and json.loads(mensaje.content)["cantidad"] == 2
    assert len(mensaje.artifact["productos"]) == 2


def test_obtener_producto(cliente):
    resumen, datos = cliente.llamar_json("obtener_producto", codigo="GPU003")
    assert resumen["codigo"] == "GPU003" and "<" not in resumen["descripcion_texto_externo"]
    assert datos["producto"]["precio"] == resumen["precio"]


def test_los_errores_vuelven_como_dato(cliente):
    assert "error" in cliente.llamar_json("obtener_producto", codigo="NOEXISTE")[0]
    assert "error" in cliente.llamar_json("buscar_productos", categoria="cpu", atributos={"color": "rojo"})[0]
    assert "error" in cliente.llamar_json("verificar_compatibilidad", cpu="GPU001")[0]
    assert "error" in cliente.llamar_json("buscar_productos", compatible_con={"cpu": "CPU002"})[0]


def test_un_argumento_invalido_no_corta_el_turno(cliente):
    """Pasó con qwen3:4b: pidió categoria="placa de video" y el turno terminaba en una excepción."""
    buscar = next(t for t in cliente.tools() if t.name == "buscar_productos")
    mensaje = buscar.invoke({"type": "tool_call", "id": "1", "name": "buscar_productos",
                             "args": {"categoria": "placa de video"}})
    assert isinstance(mensaje, ToolMessage) and mensaje.status == "error"
    assert "gpu" in mensaje.content   # el modelo ve las categorías válidas y puede corregir la llamada


def test_verificar_compatibilidad_y_total_los_calcula_el_servidor(cliente, catalogo):
    reporte, datos = cliente.llamar_json("verificar_compatibilidad", **ARMADO)
    assert reporte["estado_general"] == "compatible"
    assert reporte["total"] == sum(catalogo.obtener(c).precio for c in ARMADO.values())
    assert set(datos["componentes"]) == set(ARMADO)


def test_avisa_cuantos_productos_quedaron_afuera_por_no_informar_el_dato(cliente, catalogo):
    """«Sin datos no hay afirmación»: un CPU que no dice sus núcleos no aparece, pero se avisa."""
    respuesta, _ = cliente.llamar_json("buscar_productos", categoria="cpu", atributos={"nucleos": 8},
                                       solo_con_stock=False, limite=20)
    cpus = catalogo.buscar(categoria="cpu", solo_con_stock=False, limite=50)
    sin_nucleos = [p for p in cpus if p.atributos["nucleos"] is None]
    assert sin_nucleos, "el catálogo de prueba tiene CPU sin el dato de núcleos"
    assert respuesta["sin_dato"] == len(sin_nucleos)
    assert all(p["atributos"]["nucleos"] == 8 for p in respuesta["productos"])
    assert "no informan" in respuesta["notas"][-1]


def test_compatible_con_devuelve_solo_candidatos_que_encajan(cliente, catalogo):
    elegido = {"cpu": "CPU002", "ram": "RAM003", "gabinete": "GAB005"}   # AM4, DDR4, gabinete Mini-ITX
    respuesta, datos = cliente.llamar_json("buscar_productos", categoria="motherboard", compatible_con=elegido,
                                           solo_con_stock=False, limite=20)
    assert datos["filtros_aplicados"] == {"socket": "AM4", "tipo_ram": "DDR4", "formato__en": ["Mini-ITX"]}
    assert respuesta["productos"], "hay una placa AM4 DDR4 Mini-ITX en el catálogo de prueba"
    for p in respuesta["productos"]:
        # Cada candidato, puesto en el armado, pasa las reglas que se pueden evaluar.
        reporte, _ = cliente.llamar_json("verificar_compatibilidad", motherboard=p["codigo"], **elegido)
        estados = {r["regla"]: r["estado"] for r in reporte["resultados"]}
        assert estados["socket_cpu_placa"] == estados["tipo_ram"] == estados["formato_placa_gabinete"] == "cumple"


def test_filtros_compatibles_fuente_y_gpu(catalogo):
    piezas = {s: catalogo.obtener(c) for s, c in ARMADO.items()}
    # Fuente: consumo 65 + 115 + 75 = 255 W; con 30 % de margen hacen falta 332 W.
    assert filtros_compatibles("fuente", piezas)[0] == {"potencia_w__min": 332}
    # GPU: lo que deja libre la fuente de 650 W y lo que entra en el gabinete.
    filtros, notas = filtros_compatibles("gpu", piezas)
    assert filtros == {"largo_mm__max": 360, "consumo_w__max": 360} and notas == []


def test_filtros_compatibles_avisa_si_falta_el_dato(catalogo):
    cpu_sin_tdp = next(p for p in catalogo.buscar(categoria="cpu", solo_con_stock=False, limite=50)
                       if p.atributos["tdp_w"] is None)
    filtros, notas = filtros_compatibles("fuente", {"cpu": cpu_sin_tdp})
    assert filtros == {} and "tdp_w" in notas[0]


def test_busqueda_de_texto_primero_todas_las_palabras(catalogo):
    """«fuente corsair»: primero las fuentes Corsair; después, lo que coincide con una sola palabra."""
    resultados = catalogo.buscar(texto="fuente corsair", solo_con_stock=False, limite=10)
    con_ambas = [p for p in resultados if p.categoria == "fuente" and (p.marca or "").lower() == "corsair"]
    assert len(con_ambas) == 3
    assert resultados[:3] == con_ambas
    assert len(resultados) > 3   # se completa con coincidencias parciales


def test_el_agente_usa_el_catalogo_por_mcp_y_el_artifact_llega_a_los_eventos(cliente):
    modelo = modelo_con(llamada("buscar_productos", {"categoria": "ups", "atributos": {"va__min": 1500}}),
                        texto("Te recomiendo la UPS006."))
    mensajes = crear_agente(modelo, cliente).invoke({"messages": [("user", "una UPS grande")]},
                                                    context=Context(turn=1))["messages"]
    resultado = next(e for e in eventos(mensajes) if e["tipo"] == "resultado")
    assert json.loads(resultado["texto"])["cantidad"] >= 1
    assert all(p["atributos"]["va"] >= 1500 for p in resultado["datos"]["productos"])
