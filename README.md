# Asistente de compra AMN — Grupo 10

Agente conversacional para tienda.amn.com.ar (Modelos de Lenguaje, UTN FRM 2026).
Qué hace y cómo trabajamos: [`CLAUDE.md`](CLAUDE.md). Plan por fases y estado: [`PLAN.md`](PLAN.md).

Sigue la estructura del agente investigador que mostró la cátedra ([fmaya02/AgenteInvestigadorVerFinal](https://github.com/fmaya02/AgenteInvestigadorVerFinal)): `create_agent` de LangChain, tools con estado, memoria con `SqliteSaver`, RAG sobre Chroma, skills y UI en Streamlit. `chat_lmstudio.py` está copiado de ese repositorio. Lo nuestro se suma: servidor MCP de la tienda, armado de PC y fine-tuning.

Todavía sin API de la tienda: el sistema funciona entero con el catálogo de prueba (escenario B). El estado de cada paso está en `PLAN.md`.

### Principio de diseño: El modelo propone, el código verifica
Para evitar alucinaciones en decisiones críticas, este proyecto no le permite al LLM inventar la gama de los componentes. La clasificación se hace por código puro leyendo una tabla estricta (`tabla_cpu_gpu_por_gama.md`).
* **Origen de los datos:** Los puntajes de rendimiento salen empíricamente de los rankings *GPU Benchmarks Hierarchy 2026* y *CPU Benchmarks Hierarchy 2026* de Tom's Hardware.
* **Cortes de gama:** Los umbrales (ej: 42 y 58 fps en 1440p para GPU; 50 y 75 puntos relativos para CPU) fueron definidos en conjunto por el Grupo 10 y TodoComputacion, cruzando las métricas de rendimiento con los componentes citados en la base de conocimiento (`gamas.md`).
* **Hardware legacy y exclusiones:** Los componentes antiguos se trajeron a la escala actual mediante factorizaciones y regresiones lineales (R² ≈ 0.98). Si un procesador o placa no tiene datos oficiales, se excluye de la tabla y el sistema responde «sin datos», bloqueando cualquier intento del LLM de adivinar por nombre o antigüedad.
* **Trazabilidad:** Toda la matemática detrás de las estimaciones y el error típico está documentada y reproducible mediante el script `construir_tabla_gamas.py` y el archivo `gamas_trazabilidad.csv`.

## Requisitos

- Python 3.11 o superior
- Un modelo con **tool calling**: local, servido por [Ollama](https://ollama.com) o LM Studio, o Gemini en la nube (`GOOGLE_API_KEY` gratuita de [Google AI Studio](https://aistudio.google.com))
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
| Gemini (en la nube) | `MODEL_PROVIDER=google_genai`, `MODEL_NAME=gemini-3.5-flash-lite` y `GOOGLE_API_KEY=<clave>` |

Con Gemini, los embeddings del RAG siguen siendo locales (`bge-m3` en Ollama). El tier gratuito limita los pedidos por minuto: ante un error 429 el cliente reintenta con espera (`MODEL_REINTENTOS`, 6 por defecto).

**Local contra nube, medido** sobre 4 pedidos de armado (juegos, oficina, edición de video y un pedido directo), con el catálogo de prueba y el mismo prompt:

| | `qwen3:4b` en Ollama | `gemini-3.5-flash-lite` |
|---|---|---|
| Armados completos | 1 de 4 | 4 de 4 |
| Compatibles | 0 de 4 confirmados | 4 de 4 |
| Preguntas al usuario (en total) | 15 | 1 |
| Tiempo de un armado | 3 a 6 min (con GPU de 16 GB) | 1 a 2 min |

### Razonamiento y tamaño del contexto

- **Razonamiento.** Qwen3 es un modelo de razonamiento y Ollama devuelve ese bloque aparte. Con `MODEL_RAZONAMIENTO=1` el modelo razona antes de cada paso y la interfaz lo muestra en vivo, separado de la respuesta final. Viene apagado (`0`) porque en un modelo local chico cada turno tarda bastante más; para la demo conviene prenderlo. Con Gemini, `MODEL_RAZONAMIENTO=1` pide además un resumen de lo que pensó (Gemini lo escribe en inglés).
- **Contexto (`MODEL_NUM_CTX`).** Ollama recorta en silencio lo que no entra. El prompt, los esquemas de las tools y la skill ya ocupan unos 5.000 tokens, y un armado completo de 8 piezas suma otros 7.000 en resultados de tools, así que con 8.192 el modelo puede perder el pedido original a mitad del armado. Si la máquina lo permite, usar `MODEL_NUM_CTX=16384` (unos 4,8 GB entre el modelo y el contexto, contra 3,7 GB con 8.192). Es una configuración local: cada uno la ajusta en su `.env`.

## Usar y medir

| Qué | Comando |
|---|---|
| Banco de pruebas en Streamlit (chat + panel «Armá tu PC») | `uv run streamlit run app.py` |
| **Servicio del agente** (lo que integra la tienda) | `uv run python -m uvicorn servicio:app --port 8000` |
| Página de prueba en Next.js con el chat (necesita Node.js) | `cd web`, `npm install`, `npm run dev` |
| Chat por consola | `uv run python agente.py` |
| Indexar la documentación del RAG (cada vez que cambie `rag/docs/`) | `uv run python -m rag.ingest` |
| Tests (sin LLM, sin internet) | `uv run pytest` |
| Smoke con el LLM local (Ollama) | `uv run pytest -m ollama` |
| RAG con embeddings reales | `uv run pytest -m embeddings` |
| Búsqueda web real (Tavily) | `uv run pytest -m tavily` |
| Exactitud de la extracción | `uv run python -m evaluacion.extraccion --detalle` |
| Calidad del catálogo real (qué se pudo leer, qué corregir) | `uv run python -m evaluacion.calidad_catalogo` |
| Agente sobre pedidos simples | `uv run python -m evaluacion.agente_simple` |

Los resultados de las evaluaciones quedan en `evaluacion/resultados/`.

### Primera prueba en la interfaz

1. *«Armame una PC para jugar con $1.200.000»* → carga la skill, planifica con TODOs y arma la configuración: aparecen las tarjetas a la derecha.
2. *«Cambiá la placa de video por una más potente»* → cambia solo esa pieza (la configuración quedó guardada del turno anterior). También se puede con el botón **Cambiar** de la tarjeta.
3. **Confirmar pedido** → lo hace el usuario con un clic; el asistente no puede confirmarlo.

Para explicar («¿qué es una gama media?») y para ajustar el presupuesto sin bajar de gama hacen falta los documentos de `rag/docs/`, que escribe el grupo. El primero es `tabla_cpu_gpu_por_gama.md`.

### Qué se le entrega a la tienda

El módulo que suma el grupo es **solo el agente**. La página y su lógica son de la tienda (Next.js + NestJS).

| Entregable | Dónde |
|---|---|
| El agente como servicio HTTP, con respuesta en flujo de eventos | `servicio.py` |
| El componente del chat (botón flotante + panel), sin dependencias fuera de React | `web/components/chat-agente/` |
| Guía para integrarlo: qué mostrar y qué no, el puente en NestJS, cómo cargar el armado | `docs/GUIA_INTEGRACION.md` |
| Mejoras propuestas a la API y al armado de PC | `docs/MEJORAS_API_ARMADO_PC.md` |

La página de `web/` es una maqueta para probar el chat; a la tienda va solo la carpeta del componente.
Copiar `web/.env.example` a `web/.env.local` para indicar dónde está el servicio.

## Estructura

```
├── servicio.py       servicio HTTP del agente (FastAPI): es lo que integra la tienda
├── web/              página de prueba en Next.js y el componente del chat
├── docs/             guía de integración y mejoras propuestas a la API
├── app.py            banco de pruebas en Streamlit: chat + panel de configuración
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
- **API:** definir `AMN_API_URL` y `AMN_API_COOKIE` en `.env` (los precios solo se ven con una sesión iniciada en la tienda) y correr `uv run python -m mcp_tienda.ingesta.cargar --fuente api`. Las piezas de PC se leen con las convenciones de carga de la tienda (`mcp_tienda/ingesta/formato_amn.py`).
- **Calidad del catálogo:** `uv run python -m evaluacion.calidad_catalogo` (no necesita sesión) informa qué atributos del armado se pudieron leer y deja en `evaluacion/resultados/calidad_catalogo_avisos.csv` los productos que no siguen la convención, para corregirlos en la tienda.

El checklist completo está en `PLAN.md`.
