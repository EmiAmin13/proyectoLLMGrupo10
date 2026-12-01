"""model.py: el proveedor y el modelo salen del .env; el resto del código no se entera."""

import pytest

from model import OPCION_GEMINI, OPCION_LOCAL, es_error_de_cuota, get_embeddings, get_model, opciones_de_modelo


@pytest.fixture(autouse=True)
def _entorno_limpio(monkeypatch):
    for variable in ["MODEL_PROVIDER", "MODEL_NAME", "MODEL_NUM_CTX", "MODEL_RAZONAMIENTO",
                     "MODEL_KEEP_ALIVE", "MODEL_NUM_GPU",
                     "OLLAMA_BASE_URL", "LMSTUDIO_BASE_URL", "EMBEDDINGS_PROVIDER", "EMBEDDINGS_MODEL",
                     "GOOGLE_API_KEY", "GEMINI_MODEL",
                     "API_PROVIDER", "API_MODEL", "API_MAX_TOKENS", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"]:
        monkeypatch.delenv(variable, raising=False)


@pytest.fixture
def con_gemini(monkeypatch):
    """Gemini configurado con una clave de mentira: alcanza para armar el modelo sin llamar a la API."""
    monkeypatch.setenv("GOOGLE_API_KEY", "clave-de-prueba")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-de-prueba")


def test_sin_clave_de_gemini_solo_esta_el_modelo_local():
    assert list(opciones_de_modelo()) == [OPCION_LOCAL]
    with pytest.raises(RuntimeError, match="GOOGLE_API_KEY"):
        get_model(opcion=OPCION_GEMINI)


def test_con_clave_aparece_gemini_y_se_arma_sin_tocar_el_local(con_gemini):
    assert opciones_de_modelo() == {OPCION_LOCAL: "Local (qwen3:4b)", OPCION_GEMINI: "Gemini (gemini-de-prueba)"}
    gemini = get_model(opcion=OPCION_GEMINI)
    assert type(gemini).__name__ == "ChatGoogleGenerativeAI"
    assert gemini.model.endswith("gemini-de-prueba") and gemini.temperature == 0
    assert type(get_model()).__name__ == "ChatOllama"   # el local sigue siendo el de siempre


def test_gemini_acepta_los_esquemas_de_todas_las_tools(con_gemini, cliente):
    """Gemini es más estricto con los esquemas de las tools: tienen que poder convertirse."""
    from tools import crear_tools

    tools = crear_tools(cliente)
    get_model(opcion=OPCION_GEMINI).bind_tools(tools)   # falla acá si algún esquema no se puede convertir


def test_opcion_desconocida():
    with pytest.raises(ValueError, match="desconocido"):
        get_model(opcion="otro")


def test_errores_de_cuota():
    assert es_error_de_cuota(RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded"))
    assert not es_error_de_cuota(RuntimeError("se cortó la conexión"))


def test_por_defecto_ollama_con_contexto_explicito():
    modelo = get_model()
    assert type(modelo).__name__ == "ChatOllama"
    assert modelo.model == "qwen3:4b"
    assert modelo.num_ctx == 8192
    assert modelo.temperature == 0
    assert modelo.reasoning is False


def test_cambiar_al_modelo_afinado_es_solo_cambiar_el_env(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "amn-qwen3-lora")
    monkeypatch.setenv("MODEL_NUM_CTX", "4096")
    modelo = get_model()
    assert modelo.model == "amn-qwen3-lora" and modelo.num_ctx == 4096


def test_nombre_explicito_gana_al_env(monkeypatch):
    """Lo usa la evaluación para comparar base contra afinado en la misma corrida."""
    monkeypatch.setenv("MODEL_NAME", "amn-qwen3-lora")
    assert get_model("qwen3:4b").model == "qwen3:4b"


def test_lmstudio(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "lmstudio")
    monkeypatch.setenv("MODEL_NAME", "qwen3-4b")
    monkeypatch.setenv("LMSTUDIO_BASE_URL", "http://localhost:4321/v1")
    modelo = get_model()
    assert type(modelo).__name__ == "ChatLMStudio"
    assert modelo.model_name == "qwen3-4b"
    assert str(modelo.openai_api_base) == "http://localhost:4321/v1"


def test_embeddings_locales_siguen_al_proveedor(monkeypatch):
    assert type(get_embeddings()).__name__ == "OllamaEmbeddings"
    assert get_embeddings().model == "bge-m3"
    monkeypatch.setenv("MODEL_PROVIDER", "lmstudio")
    embeddings = get_embeddings()
    assert type(embeddings).__name__ == "OpenAIEmbeddings"
    assert embeddings.check_embedding_ctx_length is False


def test_embeddings_no_aceptan_proveedor_en_la_nube(monkeypatch):
    monkeypatch.setenv("EMBEDDINGS_PROVIDER", "google_genai")
    with pytest.raises(RuntimeError, match="locales"):
        get_embeddings()


def test_ollama_acepta_keep_alive_y_num_gpu_opcionales_desde_env(monkeypatch):
    sin_extras = get_model()
    assert sin_extras.keep_alive is None and sin_extras.num_gpu is None

    monkeypatch.setenv("MODEL_KEEP_ALIVE", "-1")
    monkeypatch.setenv("MODEL_NUM_GPU", "20")
    con_extras = get_model()
    assert con_extras.keep_alive == "-1" and con_extras.num_gpu == 20


# --- Modelo por API genérico (PLAN_V2 §1.4): API_PROVIDER + API_MODEL, sin red ---

from model import OPCION_API, api_configurada, es_error_transitorio, nombre_del_modelo  # noqa: E402


@pytest.fixture
def init_falso(monkeypatch):
    """Reemplaza init_chat_model para ver con qué se arma el modelo sin instalar ni llamar a nadie."""
    llamadas = []

    def falso(modelo, **kwargs):
        llamadas.append({"modelo": modelo, **kwargs})
        return "modelo-armado"

    monkeypatch.setattr("model.init_chat_model", falso)
    return llamadas


def test_sin_api_provider_no_aparece_la_opcion_api():
    assert not api_configurada()
    assert OPCION_API not in opciones_de_modelo()
    with pytest.raises(RuntimeError, match="API_PROVIDER"):
        get_model(opcion=OPCION_API)


def test_api_sin_clave_del_proveedor_no_aparece(monkeypatch):
    monkeypatch.setenv("API_PROVIDER", "anthropic")
    monkeypatch.setenv("API_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("GOOGLE_API_KEY", "clave-de-otro-proveedor")
    assert not api_configurada()
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        get_model(opcion=OPCION_API)


def test_proveedor_desconocido(monkeypatch):
    monkeypatch.setenv("API_PROVIDER", "otro")
    monkeypatch.setenv("API_MODEL", "x")
    with pytest.raises(RuntimeError, match="no está soportado"):
        get_model(opcion=OPCION_API)


def test_api_con_gemini_arma_el_cliente_real(monkeypatch):
    monkeypatch.setenv("API_PROVIDER", "google_genai")
    monkeypatch.setenv("API_MODEL", "gemini-de-prueba")
    monkeypatch.setenv("GOOGLE_API_KEY", "clave-de-prueba")
    assert opciones_de_modelo()[OPCION_API] == "Gemini (gemini-de-prueba)"
    modelo = get_model(opcion=OPCION_API)
    assert type(modelo).__name__ == "ChatGoogleGenerativeAI"
    assert modelo.model.endswith("gemini-de-prueba") and modelo.temperature == 0 and modelo.max_retries == 4
    assert nombre_del_modelo(OPCION_API) == "gemini-de-prueba"
    assert type(get_model()).__name__ == "ChatOllama"   # el local sigue siendo el de siempre


def test_api_con_claude(monkeypatch, init_falso):
    monkeypatch.setenv("API_PROVIDER", "anthropic")
    monkeypatch.setenv("API_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "clave-de-prueba")
    assert opciones_de_modelo()[OPCION_API] == "Claude (claude-haiku-5-5)"
    assert get_model(opcion=OPCION_API) == "modelo-armado"
    assert init_falso == [{"modelo": "claude-haiku-5-5", "model_provider": "anthropic", "temperature": 0,
                           "max_retries": 4, "max_tokens": 4096}]


def test_api_con_openai(monkeypatch, init_falso):
    monkeypatch.setenv("API_PROVIDER", "openai")
    monkeypatch.setenv("API_MODEL", "gpt-de-prueba")
    monkeypatch.setenv("OPENAI_API_KEY", "clave-de-prueba")
    get_model(opcion=OPCION_API)
    assert init_falso == [{"modelo": "gpt-de-prueba", "model_provider": "openai", "temperature": 0,
                           "max_retries": 4}]


def test_gemini_y_api_conviven(con_gemini, monkeypatch):
    monkeypatch.setenv("API_PROVIDER", "anthropic")
    monkeypatch.setenv("API_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "clave-de-prueba")
    assert list(opciones_de_modelo()) == [OPCION_LOCAL, OPCION_GEMINI, OPCION_API]


def test_errores_de_claude():
    assert es_error_de_cuota(RuntimeError("Error code: 429 - rate_limit_error"))
    assert es_error_transitorio(RuntimeError("Error code: 529 - overloaded_error"))
