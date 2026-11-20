"""Paso 16 (5.3): tests de la tool `siguiente_paso_armado` y su persistencia en SqliteSaver."""

import json

from langchain_core.messages import ToolMessage

import armado
from agente import crear_agente, crear_checkpointer, new_thread, saved_state
from mcp_tienda.armado.entrevista import siguiente as siguiente_entrevista
from mcp_tienda.armado.guiado import LUGARES_SECUNDARIOS
from mcp_tienda.catalogo import Catalogo
from mcp_tienda.cliente import ClienteTienda
from mcp_tienda.modelos import Producto
from tests.conftest import TABLA_GAMAS
from tests.falsos import llamada, modelo_con, texto
from tools import Context, crear_tools

PERFIL_1080P = siguiente_entrevista({
    "uso": "Jugar", "monitor": "Un monitor común (1080p)", "transmitir": "No",
    "multitarea": "Lo normal", "archivos": "No tanto", "mejora": "No",
})["perfil"]

PERFIL_OFICINA = siguiente_entrevista({
    "uso": "Oficina o estudio", "multitarea": "Lo normal", "archivos": "No tanto", "mejora": "No",
})["perfil"]


def test_paso_inicial_y_persistencia_en_sqlite(cliente, tmp_path):
    ruta_db = tmp_path / "memoria.db"
    agente_1 = crear_agente(
        modelo_con(llamada("siguiente_paso_armado", {}, "p1"), texto("Elegí procesador."), texto("Elegí procesador.")),
        cliente,
        crear_checkpointer(ruta_db),
    )
    cfg = new_thread()
    agente_1.update_state(cfg, {
        "entrevista": {"respuestas": {}, "pendiente": None, "perfil": PERFIL_1080P, "presupuesto": 2_500_000},
        "configuracion": armado.nueva(2_500_000, "Juegos en 1080p"),
    })
    res_1 = agente_1.invoke({"messages": [("user", "Empecemos")]}, cfg, context=Context(turn=1))

    msg = next(m for m in res_1["messages"] if isinstance(m, ToolMessage) and m.name == "siguiente_paso_armado")
    datos = json.loads(msg.content)
    assert datos["completa"] is False
    assert datos["lugar"] == "cpu"
    assert 3 <= len(datos["opciones"]) <= 4
    assert msg.artifact["productos"] and all("atributos" in p for p in msg.artifact["productos"])
    assert res_1["paso_armado"]["activo"] is True and res_1["paso_armado"]["lugar"] == "cpu"

    # Reabre con otro agente y la misma memoria.db: `paso_armado` persiste y acepta el código elegido.
    codigo_cpu = datos["productos"][0]["codigo"]
    agente_2 = crear_agente(
        modelo_con(llamada("siguiente_paso_armado", {"eleccion": codigo_cpu}, "p2"), texto("Elegí placa."), texto("Elegí placa.")),
        cliente,
        crear_checkpointer(ruta_db),
    )
    agente_2.invoke({"messages": [("user", codigo_cpu)]}, cfg, context=Context(turn=2))
    estado = saved_state(cfg, agente_2)
    assert estado["configuracion"]["componentes"]["cpu"]["codigo"] == codigo_cpu
    assert estado["paso_armado"]["lugar"] == "motherboard"
    assert estado["paso_armado"]["presupuesto_restante"] < 2_500_000


def test_recorrido_completo_y_ver_otras_en_piezas_secundarias(cliente):
    estado_base = {
        "entrevista": {"respuestas": {}, "pendiente": None, "perfil": PERFIL_OFICINA, "presupuesto": 1_500_000},
        "configuracion": armado.nueva(1_500_000, "Oficina y estudio"),
    }
    res = crear_agente(modelo_con(llamada("siguiente_paso_armado", {}, "p0"), texto("ok"), texto("ok")), cliente).invoke(
        {"messages": [("user", "arranco")], **estado_base}, context=Context(turn=1)
    )
    vio_otras = False
    for turno in range(2, 16):
        paso = res["paso_armado"]
        if paso.get("completa"):
            break
        lugar = paso["lugar"]
        botones = paso["botones"]
        if lugar in LUGARES_SECUNDARIOS and "Ver otras opciones" in botones and not vio_otras:
            eleccion = "Ver otras opciones"
            vio_otras = True
        else:
            eleccion = botones[0]
        res = crear_agente(
            modelo_con(llamada("siguiente_paso_armado", {"eleccion": eleccion}, f"p{turno}"), texto("ok"), texto("ok")),
            cliente,
        ).invoke(
            {
                "messages": [("user", eleccion)],
                "entrevista": res["entrevista"],
                "configuracion": res["configuracion"],
                "paso_armado": res["paso_armado"],
            },
            context=Context(turn=turno),
        )
        if eleccion == "Ver otras opciones":
            assert res["paso_armado"]["lugar"] == lugar
            assert len(res["paso_armado"]["botones"]) >= 1
            assert "Ver otras opciones" not in res["paso_armado"]["botones"]

    assert res["paso_armado"]["completa"] is True
    assert armado.faltantes(res["configuracion"]) == []
    assert res["configuracion"]["reporte"]["estado_general"] != "incompatible"


def test_eleccion_invalida_devuelve_error_sin_avanzar_ni_corromper_estado(cliente):
    inicio = crear_agente(
        modelo_con(llamada("siguiente_paso_armado", {}, "p1"), texto("ok"), texto("ok")), cliente
    ).invoke({
        "messages": [("user", "arranco")],
        "entrevista": {"respuestas": {}, "pendiente": None, "perfil": PERFIL_OFICINA, "presupuesto": 1_000_000},
        "configuracion": armado.nueva(1_000_000, "Oficina y estudio"),
    }, context=Context(turn=1))

    err_res = crear_agente(
        modelo_con(llamada("siguiente_paso_armado", {"eleccion": "NOEXISTE_123"}, "p2"), texto("ok"), texto("ok")), cliente
    ).invoke({
        "messages": [("user", "NOEXISTE_123")],
        "entrevista": inicio["entrevista"],
        "configuracion": inicio["configuracion"],
        "paso_armado": inicio["paso_armado"],
    }, context=Context(turn=2))

    tool_err = next(m for m in reversed(err_res["messages"]) if isinstance(m, ToolMessage) and m.name == "siguiente_paso_armado")
    datos_err = json.loads(tool_err.content)
    assert "error" in datos_err and "NOEXISTE_123" in datos_err["error"]
    assert err_res["paso_armado"] == inicio["paso_armado"]
    assert err_res["configuracion"]["componentes"] == {}


def test_sin_candidatos_informa_motivo_y_sugerencia_y_no_hay_tool_confirmar(cliente, tmp_path):
    ruta = tmp_path / "sin_mb.sqlite"
    Catalogo(ruta).recrear([
        Producto(codigo="CPU_SOLA", nombre="Ryzen 5 7600", categoria="cpu", categoria_origen="cpu",
                 precio=250_000, stock=5, atributos={"socket": "AM5", "generacion": "7000"}),
        Producto(codigo="MOT_1700", nombre="Placa 1700", categoria="motherboard", categoria_origen="motherboard",
                 precio=120_000, stock=5, atributos={"socket": "LGA1700", "generaciones": ["12"]}),
    ])
    aislado = ClienteTienda(catalogo_db=ruta, entorno={"AMN_TABLA_GAMAS": str(TABLA_GAMAS)})
    try:
        config_cpu = armado.poner_componente(armado.nueva(2_000_000, "Juegos 1080p"), "cpu", "CPU_SOLA", aislado)
        res = crear_agente(
            modelo_con(llamada("siguiente_paso_armado", {}, "p1"), texto("Sin placas compatibles."), texto("Sin placas.")),
            aislado,
        ).invoke({
            "messages": [("user", "ver")],
            "entrevista": {"respuestas": {}, "pendiente": None, "perfil": PERFIL_1080P, "presupuesto": 2_000_000},
            "configuracion": config_cpu,
        }, context=Context(turn=1))
        assert res["paso_armado"]["sin_candidatos"] is True
        assert "CPU_SOLA" in res["paso_armado"]["motivo"]
        assert res["paso_armado"]["sugerencia"]
    finally:
        aislado.cerrar()

    nombres = [t.name.lower() for t in crear_tools(cliente)]
    assert not [n for n in nombres if "confirm" in n or "pdf" in n]
