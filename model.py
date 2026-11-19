"""Fábrica de modelos (mismo patrón que el ejemplo de la cátedra).

El agente (agente.py) solo llama a get_model(); no sabe qué proveedor hay detrás.
Para cambiar de modelo —por ejemplo, del base al afinado— se edita el .env:

    MODEL_PROVIDER=ollama        MODEL_NAME=qwen3:4b          (modelo base)
    MODEL_PROVIDER=ollama        MODEL_NAME=amn-qwen3-lora    (modelo afinado, importado con `ollama create`)
    MODEL_PROVIDER=lmstudio      MODEL_NAME=<id del modelo cargado en LM Studio>
    MODEL_PROVIDER=google_genai  MODEL_NAME=gemini-3.5-flash-lite (Gemini en la nube, con GOOGLE_API_KEY)

Los embeddings del RAG siempre son locales (Ollama o LM Studio), aunque el chat esté en la nube.
"""
import os

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from pydantic import SecretStr

load_dotenv()

PROVEEDOR_POR_DEFECTO = "ollama"
MODELO_POR_DEFECTO = "qwen3:4b"
EMBEDDINGS_POR_DEFECTO = "bge-m3"   # multilingüe: los documentos y las consultas están en español


def _ollama_url() -> str:
    return os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")


def _lmstudio_url() -> str:
    return os.getenv("LMSTUDIO_BASE_URL", "http://localhost:1234/v1")


def get_embeddings() -> Embeddings:
    """Modelo de embeddings para el RAG: local, servido por Ollama o LM Studio."""
    provider = os.getenv("EMBEDDINGS_PROVIDER") or os.getenv("MODEL_PROVIDER", PROVEEDOR_POR_DEFECTO)
    if provider not in ("ollama", "lmstudio") and not os.getenv("EMBEDDINGS_PROVIDER"):
        # El chat está en la nube (por ejemplo Gemini): el RAG sigue con los embeddings locales.
        provider = PROVEEDOR_POR_DEFECTO
    name = os.getenv("EMBEDDINGS_MODEL", EMBEDDINGS_POR_DEFECTO)

    if provider == "lmstudio":
        from langchain_openai import OpenAIEmbeddings

        return OpenAIEmbeddings(
            model=name,
            base_url=_lmstudio_url(),
            api_key=SecretStr("lm-studio"),
            # LM Studio espera texto; sin esto el cliente le manda tokens ya codificados.
            check_embedding_ctx_length=False,
        )

    if provider == "ollama":
        from langchain_ollama import OllamaEmbeddings

        return OllamaEmbeddings(model=name, base_url=_ollama_url())

    raise RuntimeError(
        f"EMBEDDINGS_PROVIDER={provider!r} no está soportado: usá 'ollama' o 'lmstudio' (embeddings locales)."
    )


def get_model(name: str | None = None) -> BaseChatModel:
    """Modelo de chat según el .env. `name` permite forzar un modelo (evaluación base vs. afinado)."""
    provider = os.getenv("MODEL_PROVIDER", PROVEEDOR_POR_DEFECTO)
    name = name or os.getenv("MODEL_NAME", MODELO_POR_DEFECTO)

    if provider == "lmstudio":
        from chat_lmstudio import ChatLMStudio

        return ChatLMStudio(
            model=name,
            base_url=_lmstudio_url(),
            api_key=SecretStr("lm-studio"),   # el cliente la exige, LM Studio la ignora
            temperature=0,
        )

    if provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=name,
            base_url=_ollama_url(),
            temperature=0,
            # Ollama recorta en silencio lo que no entra en su ventana por defecto. El prompt más
            # los esquemas de las tools es largo: si se recorta, el modelo «se olvida» de las tools.
            num_ctx=int(os.getenv("MODEL_NUM_CTX", "8192")),
            # Qwen3 «piensa» antes de responder. Apagado es más rápido; MODEL_RAZONAMIENTO=1 lo
            # prende y la interfaz muestra el razonamiento.
            reasoning=os.getenv("MODEL_RAZONAMIENTO", "0") == "1",
        )

    if provider == "google_genai":
        # Gemini en la nube (tier gratuito de Google AI Studio). La clave se lee de GOOGLE_API_KEY.
        from langchain_google_genai import ChatGoogleGenerativeAI

        razonar = os.getenv("MODEL_RAZONAMIENTO", "0") == "1"
        return ChatGoogleGenerativeAI(
            model=name,
            temperature=0,
            # Con MODEL_RAZONAMIENTO=1 Gemini devuelve un resumen de lo que pensó como bloque aparte
            # (la interfaz lo muestra separado de la respuesta). Sin presupuesto explícito, los
            # modelos Flash-Lite no razonan.
            include_thoughts=razonar,
            thinking_budget=int(os.getenv("MODEL_PRESUPUESTO_RAZONAMIENTO", "1024")) if razonar else None,
            # El tier gratuito limita los pedidos por minuto: ante un 429 (o un 503 por alta demanda)
            # el cliente reintenta con espera creciente antes de dar el error.
            max_retries=int(os.getenv("MODEL_REINTENTOS", "6")),
        )

    return init_chat_model(name, model_provider=provider, temperature=0)
