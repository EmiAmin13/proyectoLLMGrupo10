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

Para el RAG hace falta además el modelo de embeddings:

```bash
ollama pull bge-m3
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
| Interfaz web (chat + panel «Armá tu PC») | `uv run streamlit run app.py` |
| Chat por consola | `uv run python agente.py` |
| Indexar la documentación del RAG (cada vez que cambie `rag/docs/`) | `uv run python -m rag.ingest` |
| Tests (sin LLM, sin internet) | `uv run pytest` |
| Smoke con el LLM local (Ollama) | `uv run pytest -m ollama` |
| RAG con embeddings reales | `uv run pytest -m embeddings` |
| Búsqueda web real (Tavily) | `uv run pytest -m tavily` |
| Exactitud de la extracción | `uv run python -m evaluacion.extraccion --detalle` |
| Agente sobre pedidos simples | `uv run python -m evaluacion.agente_simple` |

Los resultados de las evaluaciones quedan en `evaluacion/resultados/`.

### Primera prueba en la interfaz

1. *«Armame una PC para jugar con $1.200.000»* → carga la skill, planifica con TODOs y arma la configuración: aparecen las tarjetas a la derecha.
2. *«Cambiá la placa de video por una más potente»* → cambia solo esa pieza (la configuración quedó guardada del turno anterior). También se puede con el botón **Cambiar** de la tarjeta.
3. **Confirmar pedido** → lo hace el usuario con un clic; el asistente no puede confirmarlo.

Para explicar («¿qué es una gama media?») y para ajustar el presupuesto sin bajar de gama hacen falta los documentos de `rag/docs/`, que escribe el grupo. El primero es `tabla_cpu_gpu_por_gama.md`.

## Estructura

```
├── app.py            UI de Streamlit: chat + panel de configuración
├── agente.py         prompt, create_agent, streaming, conversaciones, consola
├── tools.py          estado (EstadoTienda) y tools locales
├── model.py          get_model() y get_embeddings()
├── chat_lmstudio.py  cliente de LM Studio (de la cátedra)
├── armado.py         operaciones sobre la configuración (las usan el chat y los clics)
├── rag/              store.py, ingest.py y docs/ (nuestros documentos)
├── skills/           armado_pc.md
├── mcp_tienda/       servidor MCP (servidor.py), puente (cliente.py), catálogo, reglas e ingesta del catálogo
├── datos/            esquemas de atributos y catálogo de prueba (precios inventados)
├── evaluacion/       conjuntos y scripts de métricas
├── finetuning/
└── tests/
```

Se generan al usar la app (no se versionan): `memoria.db`, `conversaciones.txt`, `rag/chroma_db/`, `datos/catalogo.sqlite`, `datos/pedidos.sqlite`, `datos/caches/`.

Para reiniciar los datos, cerrá la app y borrá `memoria.db`, `conversaciones.txt` y `rag/chroma_db/`.

## Solución de problemas

| Síntoma | Causa probable |
|---|---|
| «No existe datos/catalogo.sqlite» | Falta `python -m mcp_tienda.ingesta.cargar --fuente prueba` |
| «Falta la base vectorial del RAG» | Falta `python -m rag.ingest` (y antes, escribir los documentos) |
| «Falta TAVILY_API_KEY» | Clave ausente en el `.env` |
| El agente no usa las tools | El modelo no soporta tool calling, es demasiado chico o el contexto es corto (`MODEL_NUM_CTX`) |
| La gama figura «sin datos» | El modelo no está en `rag/docs/tabla_cpu_gpu_por_gama.md` |

## Cuando llegue el catálogo real

- **Export CSV/Excel:** `uv run python -m mcp_tienda.ingesta.cargar --fuente csv --archivo datos/catalogo_real/export.csv` (ajustar el mapeo de columnas en `mcp_tienda/ingesta/fuentes/export_csv.py`). `datos/catalogo_real/` no se sube al repo.
- **API:** completar `mcp_tienda/ingesta/fuentes/api.py`, definir `AMN_API_URL` y `AMN_API_TOKEN` en `.env` y correr `uv run pytest tests/test_contrato_fuente.py`.

El checklist completo está en `PLAN.md`.
