# Asistente de compra AMN — Grupo 10

Agente conversacional para tienda.amn.com.ar (Modelos de Lenguaje, UTN FRM 2026).
Qué hace y cómo trabajamos: [`CLAUDE.md`](CLAUDE.md). Plan por fases y estado: [`PLAN.md`](PLAN.md).

Sigue la estructura del agente investigador que mostró la cátedra ([fmaya02/AgenteInvestigadorVerFinal](https://github.com/fmaya02/AgenteInvestigadorVerFinal)): `create_agent` de LangChain, tools con estado, memoria con `SqliteSaver`, RAG sobre Chroma, skills y UI en Streamlit. `chat_lmstudio.py` está copiado de ese repositorio. Lo nuestro se suma: servidor MCP de la tienda, armado de PC y fine-tuning.

Todavía sin API de la tienda: el sistema funciona entero con el catálogo de prueba (escenario B). El estado de cada paso está en `PLAN.md`.

## Requisitos

- Python 3.11 o superior
- Un modelo local con **tool calling**, servido por [Ollama](https://ollama.com) o LM Studio
- Un modelo de embeddings local para el RAG (por defecto `bge-m3`)
- `TAVILY_API_KEY` ([Tavily](https://app.tavily.com)) para la búsqueda web

## Puesta en marcha

```bash
uv sync
```

Quien prefiera `pip`: `pip install -r requirements.txt` dentro de un entorno virtual.

```bash
cp .env.example .env
```

```bash
ollama pull qwen3:4b
```

```bash
uv run python -m mcp_tienda.ingesta.cargar --fuente prueba
```

El catálogo de prueba ya viene generado en `datos/catalogo_prueba/`. Si se tocan las semillas o el generador, se regenera con `uv run python -m mcp_tienda.ingesta.generar_catalogo_prueba` (un test avisa si quedó desactualizado).

### Elegir el modelo

Se cambia en el `.env`, sin tocar código (`model.py`):

| Modelo | Configuración |
|---|---|
| Ollama (por defecto) | `MODEL_PROVIDER=ollama` y `MODEL_NAME=qwen3:4b` |
| LM Studio | `MODEL_PROVIDER=lmstudio`, `MODEL_NAME=<id exacto del modelo cargado>` y `LMSTUDIO_BASE_URL=http://localhost:1234/v1` |
| Modelo afinado | El mismo proveedor, con `MODEL_NAME=<nombre del modelo afinado>` |

## Usar y medir

| Qué | Comando |
|---|---|
| Chat por consola | `uv run python agente.py` |
| Tests (sin LLM) | `uv run pytest` |
| Smoke con el LLM local (Ollama) | `uv run pytest -m ollama` |
| Exactitud de la extracción | `uv run python -m evaluacion.extraccion --detalle` |
| Agente sobre pedidos simples | `uv run python -m evaluacion.agente_simple` |

Los resultados de las evaluaciones quedan en `evaluacion/resultados/`.

## Estructura

```
├── agente.py         prompt, create_agent, consola
├── tools.py          tools del agente
├── model.py          get_model() y get_embeddings()
├── chat_lmstudio.py  cliente de LM Studio (de la cátedra)
├── mcp_tienda/       catálogo SQLite, modelos, reglas de armado e ingesta del catálogo
├── datos/            esquemas de atributos y catálogo de prueba (precios inventados)
├── evaluacion/       conjuntos y scripts de métricas
├── finetuning/
└── tests/
```

Se suman en los próximos pasos: `app.py`, `armado.py`, `rag/`, `skills/`, `mcp_tienda/servidor.py`.

## Cuando llegue el catálogo real

- **Export CSV/Excel:** `uv run python -m mcp_tienda.ingesta.cargar --fuente csv --archivo datos/catalogo_real/export.csv` (ajustar el mapeo de columnas en `mcp_tienda/ingesta/fuentes/export_csv.py`). `datos/catalogo_real/` no se sube al repo.
- **API:** completar `mcp_tienda/ingesta/fuentes/api.py`, definir `AMN_API_URL` y `AMN_API_TOKEN` en `.env` y correr `uv run pytest tests/test_contrato_fuente.py`.

El checklist completo está en `PLAN.md`.
