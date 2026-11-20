"""Paso 16 (5.4): tests del middleware `armado_guiado` conduciendo el armado por código."""

import pytest
from langchain_core.messages import ToolMessage

import agente as modulo_agente
import armado
from agente import crear_agente, crear_checkpointer, new_thread, saved_state, stream_turn
from tests.falsos import ModeloFalso, texto
from tools import Context


class ModeloQueAnota(ModeloFalso):
    recibidos: list = []

    def _generate(self, messages, *args, **kwargs):
        self.recibidos.append(list(messages))
        return super()._generate(messages, *args, **kwargs)

    def _stream(self, messages, *args, **kwargs):
        self.recibidos.append(list(messages))
        yield from super()._stream(messages, *args, **kwargs)


@pytest.fixture(autouse=True)
def _entorno(tmp_path, monkeypatch):
    monkeypatch.setattr(modulo_agente, "CONV_FILE", tmp_path / "conversaciones.txt")


def _ultima_pregunta(estado: dict) -> dict:
    msg = next(m for m in reversed(estado["messages"]) if isinstance(m, ToolMessage) and m.name == "preguntar_al_usuario")
    return msg.artifact


def test_recorrido_completo_con_botones_y_una_sola_llamada_al_modelo(cliente, tmp_path):
    modelo = ModeloQueAnota(messages=iter([
        texto("¡Listo! Tu PC quedó armada y compatible. Podés usar Cambiar o Confirmar pedido."),
    ]))
    agente = crear_agente(modelo, cliente, crear_checkpointer(tmp_path / "memoria.db"))
    config = new_thread()

    # Con presupuesto en el mensaje y pistas («para oficina»), la entrevista se acorta sola.
    list(stream_turn("Necesito una PC para oficina: planillas y mail. Tengo un millón.", config, 1, agente))
    for turno, opcion in enumerate(["Lo normal", "No tanto", "No"], start=2):
        list(stream_turn(opcion, config, turno, agente))

    estado = saved_state(config, agente)
    assert estado["configuracion"]["presupuesto"] == 1_000_000
    assert estado["paso_armado"]["activo"] is True
    assert estado["paso_armado"]["lugar"] == "cpu"
    # Durante toda la entrevista y el arranque del primer paso guiado: 0 llamadas al modelo.
    assert modelo.recibidos == []

    # Completa el armado eligiendo siempre el primer botón (incluye gabinete/fuente de propuesta única).
    turno = 5
    while not (estado.get("paso_armado") or {}).get("completa") and turno < 20:
        turno += 1
        elegido = _ultima_pregunta(estado)["opciones"][0]
        list(stream_turn(elegido, config, turno, agente))
        estado = saved_state(config, agente)

    assert estado["paso_armado"]["completa"] is True
    assert armado.faltantes(estado["configuracion"]) == []
    # Solo se llamó al modelo una vez: al finalizar el armado completo.
    assert len(modelo.recibidos) == 1
    assert "El armado guiado se completó" in modelo.recibidos[0][-1].text

    # Los botones Cambiar y Confirmar siguen operando sobre el armado resultante sin pasar por el modelo.
    lugar_cambiar = next(iter(estado["configuracion"]["componentes"]))
    alts = armado.alternativas(estado["configuracion"], lugar_cambiar, cliente)
    if alts:
        nueva = armado.poner_componente(estado["configuracion"], lugar_cambiar, alts[0]["codigo"], cliente)
        assert nueva["version"] == estado["configuracion"]["version"] + 1


def test_texto_libre_simple_y_preferencia_de_marca_se_resuelven_por_codigo(cliente, tmp_path):
    modelo = ModeloQueAnota(messages=iter([
        texto("La opción más potente rinde mejor en multitarea; elegí una cuando quieras."),
    ]))
    agente = crear_agente(modelo, cliente, crear_checkpointer(tmp_path / "memoria.db"))
    config = new_thread()

    # Arranca con preferencia Intel explícita en el pedido.
    list(stream_turn("Quiero armar una PC para oficina. Tengo 1.200.000 y prefiero Intel.", config, 1, agente))
    for turno, opcion in enumerate(["Lo normal", "No tanto", "No"], start=2):
        list(stream_turn(opcion, config, turno, agente))

    estado = saved_state(config, agente)
    assert estado["paso_armado"]["lugar"] == "cpu"
    assert all("intel" in op["nombre"].lower() for op in estado["paso_armado"]["opciones"])
    assert modelo.recibidos == []

    # Pedidos simples en texto («más barata», «más potente») recalcularán por código sin llamar al modelo.
    list(stream_turn("Quiero algo más barato", config, 5, agente))
    estado = saved_state(config, agente)
    assert estado["paso_armado"]["ajuste_precio"] == "mas_barata"
    assert modelo.recibidos == []

    list(stream_turn("Mostrame algo más potente", config, 6, agente))
    estado = saved_state(config, agente)
    assert estado["paso_armado"]["ajuste_precio"] == "mas_potente"
    assert modelo.recibidos == []

    # Pregunta libre real sí pasa al modelo con aviso del paso actual, sin perder el paso activo.
    list(stream_turn("¿Por qué conviene elegir la opción más cara?", config, 7, agente))
    estado = saved_state(config, agente)
    assert len(modelo.recibidos) == 1
    assert "paso actual: cpu" in modelo.recibidos[0][-1].text
    assert estado["paso_armado"]["activo"] is True


def test_presupuesto_elegido_luego_de_la_entrevista_inicia_armado_guiado(cliente, tmp_path):
    from tests.falsos import llamada

    modelo = ModeloQueAnota(messages=iter([
        llamada("preguntar_al_usuario", {
            "pregunta": "¿Cuál es tu presupuesto?",
            "opciones": ["Gama baja (cerca de $ 1.000.000)", "Otro monto"],
        }, "p_pres"),
    ]))
    agente = crear_agente(modelo, cliente, crear_checkpointer(tmp_path / "memoria.db"))
    config = new_thread()

    list(stream_turn("Quiero armar una PC para oficina", config, 1, agente))
    for turno, opcion in enumerate(["Lo normal", "No tanto", "No"], start=2):
        list(stream_turn(opcion, config, turno, agente))

    assert len(modelo.recibidos) == 1
    # El usuario toca el botón de presupuesto: arranca el armado guiado por código sin volver al modelo.
    list(stream_turn("Gama baja (cerca de $ 1.000.000)", config, 5, agente))
    estado = saved_state(config, agente)
    assert len(modelo.recibidos) == 1
    assert estado["configuracion"]["presupuesto"] == 1_000_000
    assert estado["paso_armado"]["activo"] is True and estado["paso_armado"]["lugar"] == "cpu"
