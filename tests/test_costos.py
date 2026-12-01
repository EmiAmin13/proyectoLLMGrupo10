"""costos.py y el registro de tokens/costo en evaluacion/casos_de_uso.py, con mensajes falsos (sin red)."""

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from costos import MedidorDeUso, cargar_precios, costo_de_llamada, precio_de_modelo, sumar_uso


def respuesta(entrada: int, salida: int, cache: int = 0, escritura: int = 0, modelo: str | None = None) -> AIMessage:
    """AIMessage como el que devuelve un proveedor: input_tokens ya incluye los de la caché."""
    detalle = {}
    if cache:
        detalle["cache_read"] = cache
    if escritura:
        detalle["cache_creation"] = escritura
    uso = {"input_tokens": entrada, "output_tokens": salida, "total_tokens": entrada + salida}
    if detalle:
        uso["input_token_details"] = detalle
    return AIMessage(content="hola", usage_metadata=uso,
                     response_metadata={"model_name": modelo} if modelo else {})


# --- Tabla de precios ---

def test_tabla_de_precios_con_fecha_y_los_tres_candidatos():
    precios = cargar_precios()
    assert str(precios["fecha"]) == "2026-11-29"
    modelos = precios["modelos"]
    assert modelos["gemini-3.8-flash"].items() >= {"entrada": 0.75, "entrada_cache": 0.075, "salida": 3.75}.items()
    assert modelos["claude-haiku-5-5"].items() >= {"entrada": 0.10, "entrada_cache": 0.01, "salida": 0.50}.items()
    assert modelos["claude-sonnet-5-5"].items() >= {"entrada": 2.00, "entrada_cache": 0.10, "salida": 10.00}.items()


@pytest.mark.parametrize("nombre, esperado", [
    ("gemini-3.8-flash", "gemini-3.8-flash"),
    ("models/gemini-3.8-flash", "gemini-3.8-flash"),          # así lo devuelve a veces Gemini
    ("claude-haiku-5-5-20261015", "claude-haiku-5-5"),         # Claude agrega la fecha
    ("Claude-Sonnet-5-5", "claude-sonnet-5-5"),
    ("qwen3:4b", "qwen3"),
])
def test_precio_por_nombre_exacto_o_prefijo(nombre, esperado):
    assert precio_de_modelo(nombre) == cargar_precios()["modelos"][esperado]


def test_modelo_sin_precio():
    assert precio_de_modelo("gpt-6-luna") is None
    # Otro modelo cuyo nombre empieza igual no hereda el precio (ni el 0 del modelo local).
    assert precio_de_modelo("gemini-3.8-flash-lite") is None
    assert precio_de_modelo("claude-haiku-5-5-turbo") is None
    assert precio_de_modelo("qwen3-coder-api") is None
    assert precio_de_modelo(None) is None


# --- Cálculo del costo ---

def test_input_tokens_sin_la_cache_no_se_subestima():
    """Si un proveedor informa la caché aparte de input_tokens, no se recorta a cero en silencio."""
    precio = {"entrada": 1.0, "entrada_cache": 0.1, "salida": 0.0}
    uso = {"input_tokens": 1000, "output_tokens": 0, "input_token_details": {"cache_read": 5000}}
    assert costo_de_llamada(uso, precio) == pytest.approx((1000 * 1.0 + 5000 * 0.1) / 1e6)


def test_costo_sin_cache():
    precio = {"entrada": 0.75, "entrada_cache": 0.075, "salida": 3.75}
    uso = {"input_tokens": 1_000_000, "output_tokens": 1_000_000}
    assert costo_de_llamada(uso, precio) == pytest.approx(0.75 + 3.75)


def test_la_entrada_leida_de_cache_se_cobra_al_precio_de_cache():
    precio = {"entrada": 0.75, "entrada_cache": 0.075, "salida": 3.75}
    # 6.000 de entrada, 5.000 de ellos de la caché, 200 de salida
    uso = {"input_tokens": 6000, "output_tokens": 200, "input_token_details": {"cache_read": 5000}}
    esperado = (1000 * 0.75 + 5000 * 0.075 + 200 * 3.75) / 1_000_000
    assert costo_de_llamada(uso, precio) == pytest.approx(esperado)


def test_escritura_de_cache_de_claude():
    precio = cargar_precios()["modelos"]["claude-haiku-5-5"]
    uso = {"input_tokens": 7000, "output_tokens": 100,
           "input_token_details": {"cache_creation": 6000, "cache_read": 0}}
    esperado = (1000 * 0.10 + 6000 * 0.125 + 100 * 0.50) / 1_000_000
    assert costo_de_llamada(uso, precio) == pytest.approx(esperado)


def test_sin_precio_de_escritura_se_cobra_como_entrada():
    precio = {"entrada": 1.0, "entrada_cache": 0.1, "salida": 2.0}
    uso = {"input_tokens": 1000, "output_tokens": 0, "input_token_details": {"cache_creation": 1000}}
    assert costo_de_llamada(uso, precio) == pytest.approx(1000 * 1.0 / 1_000_000)


def test_costos_de_un_armado_de_referencia():
    """Una llamada típica del agente (≈ 6.000 de entrada fija, 85 % en caché, 300 de salida)."""
    uso = {"input_tokens": 6000, "output_tokens": 300, "input_token_details": {"cache_read": 5100}}
    modelos = cargar_precios()["modelos"]
    assert costo_de_llamada(uso, modelos["gemini-3.8-flash"]) == pytest.approx(
        (900 * 0.75 + 5100 * 0.075 + 300 * 3.75) / 1e6)
    assert costo_de_llamada(uso, modelos["claude-haiku-5-5"]) == pytest.approx(
        (900 * 0.10 + 5100 * 0.01 + 300 * 0.50) / 1e6)
    assert costo_de_llamada(uso, modelos["claude-sonnet-5-5"]) == pytest.approx(
        (900 * 2.00 + 5100 * 0.10 + 300 * 10.00) / 1e6)


# --- Suma del usage de un turno ---

def test_suma_solo_los_ai_message_con_usage():
    mensajes = [
        HumanMessage("quiero una UPS"),
        respuesta(6000, 50, cache=5000, modelo="gemini-3.8-flash"),
        ToolMessage("resultado", tool_call_id="t1"),
        respuesta(6500, 300, cache=6000, modelo="gemini-3.8-flash"),
        AIMessage("sin usage"),       # p. ej. un mensaje armado por un middleware
    ]
    uso = sumar_uso(mensajes)
    assert uso["tokens_entrada"] == 12500
    assert uso["tokens_cache"] == 11000
    assert uso["tokens_salida"] == 350
    assert uso["llamadas_modelo"] == 2
    assert uso["modelos"] == ["gemini-3.8-flash"] and uso["modelos_sin_precio"] == []
    esperado = ((1000 + 500) * 0.75 + 11000 * 0.075 + 350 * 3.75) / 1e6
    assert uso["costo_usd"] == pytest.approx(esperado, abs=1e-6)


def test_sin_mensajes_todo_en_cero():
    uso = sumar_uso([])
    assert uso["llamadas_modelo"] == 0 and uso["costo_usd"] == 0 and uso["tokens_entrada"] == 0


def test_modelo_por_defecto_cuando_la_respuesta_no_dice_cual():
    uso = sumar_uso([respuesta(1_000_000, 0)], modelo_por_defecto="claude-haiku-5-5")
    assert uso["costo_usd"] == pytest.approx(0.10)
    assert uso["modelos"] == ["claude-haiku-5-5"]


def test_modelo_sin_precio_no_inventa_costo_y_avisa():
    uso = sumar_uso([respuesta(1000, 100, modelo="gpt-6-luna"),
                     respuesta(1_000_000, 0, modelo="claude-haiku-5-5")])
    assert uso["modelos_sin_precio"] == ["gpt-6-luna"]
    assert uso["costo_usd"] == pytest.approx(0.10)       # solo el que tiene precio
    assert uso["tokens_entrada"] == 1_001_000            # los tokens se cuentan igual


# --- Medidor (callback) ---

def _resultado_llm(*mensajes: AIMessage) -> LLMResult:
    return LLMResult(generations=[[ChatGeneration(message=m)] for m in mensajes])


def test_medidor_junta_cada_llamada_y_se_reinicia():
    medidor = MedidorDeUso(modelo_por_defecto="gemini-3.8-flash")
    medidor.on_llm_end(_resultado_llm(respuesta(1000, 10)))
    medidor.on_llm_end(_resultado_llm(respuesta(2000, 20, cache=1500)))   # p. ej. un reintento
    uso = medidor.resumen()
    assert uso["llamadas_modelo"] == 2 and uso["tokens_entrada"] == 3000 and uso["tokens_cache"] == 1500
    medidor.reiniciar()
    assert medidor.resumen()["llamadas_modelo"] == 0


# --- Integración con el agente real y un modelo falso ---

def test_casos_de_uso_registra_tokens_y_costo_por_turno(cliente, tmp_path):
    """El agente de verdad (middlewares incluidos) con un modelo falso que informa usage_metadata."""
    from agente import crear_agente, crear_checkpointer
    from evaluacion.casos_de_uso import correr_caso
    from tests.falsos import ModeloFalso

    modelo = ModeloFalso(messages=iter([
        respuesta(6000, 40, cache=5000, modelo="claude-haiku-5-5"),
        respuesta(6200, 60, cache=6000, modelo="claude-haiku-5-5"),
    ]))
    agente = crear_agente(modelo=modelo, cliente=cliente, checkpointer=crear_checkpointer(tmp_path / "m.db"))
    turnos = correr_caso(agente, "prueba", ["Hola", "¿Tienen UPS?"],
                         MedidorDeUso(modelo_por_defecto="claude-haiku-5-5"))

    assert [t["llamadas_modelo"] for t in turnos] == [1, 1]
    assert [t["tokens_entrada"] for t in turnos] == [6000, 6200]
    assert [t["tokens_cache"] for t in turnos] == [5000, 6000]
    assert [t["tokens_salida"] for t in turnos] == [40, 60]
    assert turnos[0]["costo_usd"] == pytest.approx((1000 * 0.10 + 5000 * 0.01 + 40 * 0.50) / 1e6, abs=1e-6)
    assert all(t["error"] is None for t in turnos)


# --- Tablas ---

def _turno(costo, entrada, cache, salida, segundos, error=None):
    return {"costo_usd": costo, "tokens_entrada": entrada, "tokens_cache": cache, "tokens_salida": salida,
            "llamadas_modelo": 1, "segundos": segundos, "error": error}


def test_resumen_y_tablas_con_repeticiones():
    from evaluacion.casos_de_uso import resumen_de_corrida, tabla_comparativa, tabla_de_corrida

    resultados = {
        "_meta": {"modelo": "api", "nombre_modelo": "claude-haiku-5-5", "repeticiones": 2},
        "armado_juegos": [[_turno(0.01, 6000, 5000, 100, 2.0), _turno(0.02, 7000, 6000, 200, 4.0)],
                          [_turno(0.03, 6000, 5000, 100, 3.0)]],
        "rag_ups": [[_turno(0.001, 6000, 0, 100, 1.0)], [_turno(0.003, 6000, 0, 100, 9.0, error="boom")]],
    }
    r = resumen_de_corrida(resultados)
    assert r["por_caso"]["armado_juegos"]["costo_usd"] == pytest.approx(0.03)      # (0.03 + 0.03) / 2
    assert r["por_caso"]["rag_ups"]["errores"] == 1
    assert r["costo_total_usd"] == pytest.approx((0.031 + 0.033) / 2)
    assert r["turnos"] == 5 and r["segundos_p50"] == 3.0 and r["segundos_p95"] == 9.0
    assert r["proporcion_cache"] == pytest.approx(16000 / 31000)

    assert "| armado_juegos | 2 |" in tabla_de_corrida(resultados)
    comparacion = tabla_comparativa({"haiku": resultados})
    assert "| claude-haiku-5-5 | 2 | 5 | 1 |" in comparacion


def test_resumen_acepta_el_formato_viejo_de_una_repeticion():
    from evaluacion.casos_de_uso import resumen_de_corrida

    plano = {"rag_ups": [{"segundos": 5.0, "error": None}]}
    r = resumen_de_corrida(plano)
    assert r["por_caso"]["rag_ups"]["repeticiones"] == 1 and r["costo_total_usd"] == 0

    envuelto = {"modelo": "ollama qwen3:4b", "fecha": "2026-11-20", "casos": plano}   # casos_de_uso_qwen3_4b.json
    r = resumen_de_corrida(envuelto)
    assert r["meta"]["nombre_modelo"] == "ollama qwen3:4b" and r["turnos"] == 1
