# Asistente de compra AMN — Grupo 10

Agente conversacional para tienda.amn.com.ar (Modelos de Lenguaje, UTN FRM 2026).
Qué hace y cómo trabajamos: [`CLAUDE.md`](CLAUDE.md). Plan por fases y qué depende de la API de la tienda: [`PLAN.md`](PLAN.md).

**Estado: Fase 0.** Catálogo de prueba, `buscar_productos`, `verificar_compatibilidad` y agente mínimo por consola. Todavía sin API de la tienda: el sistema funciona entero con el catálogo de prueba (escenario B).

## Puesta en marcha

```bash
uv sync
```

```bash
cp .env.example .env
```

```bash
ollama pull qwen3:4b
```

```bash
uv run python -m ingesta.cargar --fuente prueba
```

El catálogo de prueba ya viene generado en `datos/catalogo_prueba/`. Si se tocan las semillas o el generador, se regenera con `uv run python -m ingesta.generar_catalogo_prueba` (un test avisa si quedó desactualizado).

## Usar y medir

| Qué | Comando |
|---|---|
| Chat por consola | `uv run python -m agente.consola` |
| Tests (sin LLM) | `uv run pytest` |
| Smoke con el LLM local | `uv run pytest -m ollama` |
| Exactitud de la extracción | `uv run python -m evaluacion.extraccion --detalle` |
| Agente sobre pedidos simples | `uv run python -m evaluacion.agente_simple` |

Los resultados de las evaluaciones quedan en `evaluacion/resultados/`. Para probar otro modelo: `AMN_MODELO=qwen3:8b`.

## Cómo está armado

```
fuente (prueba | csv | api) → ingesta: categoría + atributos (regex) → datos/catalogo.sqlite
                                                                         ↑
                                agente (LangChain + Ollama) → tools ─────┘  + reglas de compatibilidad
```

- `datos/esquemas/`: atributos por categoría (YAML). De acá salen la extracción, la validación de filtros y el prompt.
- `datos/catalogo_prueba/`: semillas (modelos reales, **precios inventados**), productos desprolijos y etiquetas.
- `ingesta/`: fuentes intercambiables, extracción de atributos y carga.
- `mcp_tienda/`: modelos compartidos, catálogo SQLite y reglas de armado. En la Fase 1 se expone como servidor MCP.
- `agente/`: tools, prompt, armado del agente y consola.
- `evaluacion/`: conjuntos y scripts de métricas. `tests/`: pruebas.

## Cuando llegue el catálogo real

- **Export CSV/Excel:** `uv run python -m ingesta.cargar --fuente csv --archivo datos/catalogo_real/export.csv` (ajustar el mapeo de columnas en `ingesta/fuentes/export_csv.py`). `datos/catalogo_real/` no se sube al repo.
- **API:** completar `ingesta/fuentes/api.py`, definir `AMN_API_URL` y `AMN_API_TOKEN` en `.env` y correr `uv run pytest tests/test_contrato_fuente.py`.

El checklist completo está en `PLAN.md`.
