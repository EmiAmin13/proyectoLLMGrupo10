# Guía de uso: qué pedirle al asistente para ver cada tool

**Probado el 20/11/2026** con el modelo local `qwen3:4b` (Ollama), embeddings `bge-m3`, Tavily y el catálogo real cargado (`datos/catalogo_real.sqlite`). Fueron 26 casos y 61 turnos. Cada caso se corrió en una conversación nueva.
Los resultados crudos de cada turno (tools, argumentos, respuesta y fuentes) están en [`evaluacion/resultados/casos_de_uso_qwen3_4b.json`](../evaluacion/resultados/casos_de_uso_qwen3_4b.json) y se pueden volver a generar con `uv run python -m evaluacion.casos_de_uso`.

## Antes de empezar

1. Seguí la «Puesta en marcha» del [README](../README.md): `uv sync`, `.env`, `ollama pull qwen3:4b` y `ollama pull bge-m3`, y la carga del catálogo.
2. Indexá la documentación del RAG: `uv run python -m rag.ingest`.
3. Abrí la demo: `uv run streamlit run app.py`.

**Usá Streamlit para probar.** Muestra cada llamada a tool con sus argumentos, los fragmentos que devolvió el RAG y las fuentes. El chat web de la tienda oculta todo eso a propósito y solo muestra «Buscando productos…» o «Buscando en internet…».

Conviene empezar **cada caso en una conversación nueva** (botón de nueva conversación en la barra lateral). Si en la misma charla quedó un armado a medio hacer, el agente sigue con el armado.

## Por qué el armado casi no usa el RAG

El flujo principal, «Quiero armar una PC», lo conduce **el código** a propósito: la entrevista sale de `datos/entrevista_armado.yaml` y cada pieza la propone `siguiente_paso_armado` con reglas y el catálogo. Los turnos de la entrevista tardan 0,0 s porque ni siquiera llaman al modelo. Lo hicimos así para que el modelo chico no invente piezas, precios ni compatibilidad. La contra es que en ese recorrido casi no se ven `consultar_caracteristicas` ni `buscar_especificaciones_web`.

Las tools de documentación y de búsqueda web **sí funcionan**: se activan cuando el pedido es una pregunta, una búsqueda de producto o el nombre de un juego o programa. Lo muestran los casos de abajo, incluso **en medio de un armado**, que es la forma más clara de ver todo junto (caso 4.3).

## Recorrido recomendado para la demo (unos 10 minutos)

| # | Escribí esto | Tools que se ven | Qué muestra |
|---|---|---|---|
| 1 | ¿Qué es una PC de gama media? | `consultar_caracteristicas` | RAG con cita de `gamas.md` y `reparto_presupuesto.md` |
| 2 | ¿Cómo elijo una UPS para mi PC? y, en el mismo chat, **Mostrame las que tengan en stock** | `consultar_caracteristicas` → `buscar_productos` | Primero explica desde la guía de compra y después busca en el catálogo con `solo_con_stock` |
| 3 | ¿Qué requisitos tiene Fortnite y en qué gama de PC entra? | `buscar_especificaciones_web` | Requisitos con las URLs de las fuentes; la gama la pone el código con la tabla de CPU y GPU |
| 4 | Quiero un cable → clic en **HDMI** | `preguntar_al_usuario` → `buscar_productos` | Un pedido vago: repregunta con botones y después busca |
| 5 | Quiero armar una PC para jugar Fortnite | `buscar_especificaciones_web` → entrevista | Busca los requisitos del juego antes de la entrevista y lo dice en la primera pregunta |
| 6 | Seguí la entrevista con clics y, en cualquier paso, preguntá **¿Cuál es la diferencia entre DDR4 y DDR5?** | `consultar_caracteristicas` | RAG en medio del armado, sin perder el armado |
| 7 | Terminá el armado y preguntá **¿Por qué elegiste esa placa de video? ¿Alcanza para 1080p?** | `consultar_caracteristicas` | Justifica con `tabla_cpu_gpu_por_gama.md` |
| 8 | Botones **Cambiar** y **Confirmar pedido** del panel | ninguna (código) | Cambio de pieza sin el modelo y PDF del presupuesto |

## Todos los casos probados

En la columna «Resultado», ✅ significa que usó la tool esperada y respondió bien, y ⚠️ que la tool anduvo pero la respuesta tiene un problema (se explica en «Limitaciones conocidas»).

### 1. Explicar para elegir bien (RAG: `consultar_caracteristicas`)

| Pedido | Tools | Fuentes citadas | Resultado |
|---|---|---|---|
| ¿Qué es una PC de gama media? | `consultar_caracteristicas` | `gamas.md`, `reparto_presupuesto.md` | ✅ Uso, rango de precio y piezas típicas |
| ¿Cómo elijo una UPS para mi PC? | `consultar_caracteristicas` | `guias_de_compra.md` | ✅ Sumar watts, +20–30 %, qué no conectar |
| ¿Cuál es la diferencia entre una UPS y un estabilizador? | `consultar_caracteristicas` | `guias_de_compra.md` | ✅ |
| ¿Qué cable necesito para conectar la notebook al monitor? | `consultar_caracteristicas` | `guias_de_compra.md` | ✅ HDMI, DisplayPort, USB-C y VGA, y repregunta los puertos |
| ¿Qué cámara me conviene para la entrada del local? | `consultar_caracteristicas` | `guias_de_compra.md` | ✅ IP66/IP67 y repregunta resolución y conexión |
| ¿Cuál es la diferencia entre un SSD NVMe y un HDD? | `consultar_caracteristicas` | `guias_de_compra.md`, `guia_compatibilidad.md` | ✅ |
| ¿Cómo sé si un procesador es compatible con una motherboard? | `consultar_caracteristicas` | `guia_compatibilidad.md` | ✅ Socket y generación |
| ¿Qué componente importa más para editar video? | `consultar_caracteristicas` | `caracteristicas_por_actividad.md` | ⚠️ Dice solo «RAM»; la guía pone también CPU y disco |
| ¿Qué monitor elijo para diseño gráfico? | `consultar_caracteristicas` → `buscar_productos` | `guias_de_compra.md` | ⚠️ Explica bien, pero no encuentra monitores (ver limitaciones) |

### 2. Interpretar el uso (web: `buscar_especificaciones_web`)

| Pedido | Tools | Fuentes | Resultado |
|---|---|---|---|
| ¿Qué requisitos tiene Fortnite y en qué gama de PC entra? | `buscar_especificaciones_web` | technical.city, learn.microsoft.com | ✅ RAM, disco, GPU y CPU recomendadas; gama media |
| Quiero jugar Fortnite. ¿Qué gama de PC necesito y qué significa esa gama? | `buscar_especificaciones_web` | ídem | ✅ Gama media con rango de precio (la explicación de la gama no la saca del RAG) |
| ¿Qué PC necesito para usar AutoCAD? Decime los requisitos. | `buscar_especificaciones_web` | autodesk.com (oficial) | ✅ CPU, RAM, GPU y SO, y ofrece armar |
| ¿Qué placa de video necesito para jugar Cyberpunk 2077? | `buscar_especificaciones_web` | Steam, Epic, technical.city | ⚠️ Requisitos correctos; agrega alternativas de stock sin haber buscado en el catálogo |

La gama no la decide el modelo: la tool cruza la CPU y la GPU de los requisitos con `rag/docs/tabla_cpu_gpu_por_gama.md` **por código**, y el resultado ya trae la gama sugerida. Por eso en estos casos no aparece una llamada aparte a `consultar_caracteristicas`.

### 3. Búsqueda en el catálogo (MCP: `buscar_productos`)

| Pedido | Tools | Resultado |
|---|---|---|
| Necesito un cable HDMI de 2 metros | `buscar_productos` (conector HDMI, largo 2 m) | ✅ 5 cables con código, precio y stock |
| Quiero un cable → clic en «HDMI» | `preguntar_al_usuario` → `buscar_productos` | ✅ |
| Mostrame discos SSD NVMe | `buscar_productos` (tipo NVMe) | ✅ 5 discos de 256 GB a 2 TB |
| ¿Cómo elijo una UPS…? → Mostrame las que tengan en stock | `consultar_caracteristicas` → `buscar_productos` | ✅ 5 UPS reales en stock |
| Mostrame UPS que sirvan para una PC de 500 W | `buscar_productos` (W ≥ 500) | ⚠️ Devuelve estabilizadores (ver limitaciones) |
| Busco una UPS para una PC de 500 W | `consultar_caracteristicas` | ⚠️ Explica cómo dimensionarla, pero no busca productos |
| Quiero un SSD de 1 TB | `buscar_productos` | ⚠️ «No hay», y sí hay (ver limitaciones) |
| Mostrame cámaras de seguridad para exterior | `consultar_caracteristicas` → `preguntar_al_usuario` | ✅ Consulta la guía y repregunta la resolución |
| Mostrame monitores para diseño gráfico | `consultar_caracteristicas` → `buscar_productos` ×2 → `preguntar_al_usuario` | ⚠️ No encuentra monitores |

### 4. Armado de PC

| Pedido | Tools | Resultado |
|---|---|---|
| 4.1 Quiero armar una PC para jugar → clic en la primera opción de cada pregunta | `siguiente_pregunta_armado` ×6, `iniciar_configuracion`, `siguiente_paso_armado` ×9 | ✅ PC completa y compatible: Ryzen 5 8400F, B650M, 32 GB DDR5, SSD 1 TB + HDD 1 TB, RTX 5060, gabinete y fuente 700 W. Total $4.094.600 con un presupuesto de $5.274.000 |
| 4.2 Quiero armar una PC para jugar Fortnite | `buscar_especificaciones_web` → `siguiente_pregunta_armado` | ✅ «Busqué los requisitos…: piden una PC de gama media» y sigue la entrevista |
| 4.3 En la entrevista: ¿Cuál es la diferencia entre DDR4 y DDR5? | `consultar_caracteristicas` | ✅ Responde desde `guia_compatibilidad.md` y el armado sigue guardado |
| 4.4 Con el armado hecho: ¿Por qué elegiste esa placa de video? ¿Alcanza para 1080p? | `consultar_caracteristicas` | ✅ Cita `tabla_cpu_gpu_por_gama.md` y `caracteristicas_por_actividad.md` |

## Limitaciones conocidas (vistas en esta prueba)

- **Monitores y cámaras no tienen categoría propia** en el catálogo real: están dentro de `otros` (3360 productos sin esquema de atributos). El agente explica bien cómo elegirlos, pero la búsqueda con filtros no los encuentra. El catálogo de prueba tampoco los incluye: para estas dos categorías, la parte que funciona es la explicación del RAG.
- **«SSD de 1 TB»**: el modelo filtró `capacidad_gb: 1024` y el catálogo guarda 1 TB como `1000`, así que contestó que no había. Sí hay (por ejemplo, `NV31TB` y `GR1TG5`). Pedirlo como «Mostrame discos SSD NVMe» funciona.
- **«UPS para 500 W» devuelve estabilizadores** porque en el catálogo real están cargados en la categoría `ups`. Para ver UPS reales conviene el caso 2 del recorrido.
- **«Busco una UPS para…»** a veces solo explica (RAG) y no busca. Para que busque, pedí «mostrame» en el turno siguiente.
- Con `qwen3:4b` algunas respuestas simplifican la guía (editar video → «la RAM») o agregan una frase que no sale de una tool (Cyberpunk). Con Gemini (selector en la barra lateral de Streamlit) las respuestas son más completas; las tools y el flujo son los mismos.
- Tiempos con `qwen3:4b` en esta PC: de 12 a 90 s por turno cuando interviene el modelo y 0,0–0,2 s en los turnos del armado guiado.

## Volver a correr la prueba

```bash
uv run python -m evaluacion.casos_de_uso                       # todos los casos con el modelo local
uv run python -m evaluacion.casos_de_uso --modelo gemini       # los mismos casos con Gemini
uv run python -m evaluacion.casos_de_uso --solo rag_ups,web_fortnite
```

Imprime una línea por turno con las tools usadas, las llamadas al modelo, los tokens y el costo, y guarda el detalle en `evaluacion/resultados/casos_de_uso_<modelo>.json`. Al lado escribe `casos_de_uso_<modelo>.md` con la tabla de tokens, costo (USD, con los precios de `datos/precios_modelos.yaml`) y latencia por caso.

### Prueba comparativa de modelos por API (PLAN_V2, fase 1)

Los 26 casos × 3 repeticiones con cada candidato, **con el código actual**. Cada corrida usa el modelo de `API_PROVIDER` / `API_MODEL` del `.env`; se cambian esas dos líneas entre corrida y corrida. Gasta plata en la API: estimado de PLAN_V2 §1.3, centavos por caso.

```bash
# 1) Gemini 3.8 Flash   (.env: API_PROVIDER=google_genai  API_MODEL=gemini-3.8-flash)
uv run python -m evaluacion.casos_de_uso --modelo api --repeticiones 3 --continuar
# 2) Claude Haiku 5.5   (.env: API_PROVIDER=anthropic  API_MODEL=claude-haiku-5-5  ANTHROPIC_API_KEY=...)
uv run python -m evaluacion.casos_de_uso --modelo api --repeticiones 3 --continuar
# 3) Claude Sonnet 5.5  (.env: API_PROVIDER=anthropic  API_MODEL=claude-sonnet-5-5)
uv run python -m evaluacion.casos_de_uso --modelo api --repeticiones 3 --continuar
# Tabla comparativa (no llama a ninguna API) → evaluacion/resultados/comparacion_modelos.md
uv run python -m evaluacion.casos_de_uso --tabla evaluacion/resultados/casos_de_uso_gemini-3.8-flash.json evaluacion/resultados/casos_de_uso_claude-haiku-5-5.json evaluacion/resultados/casos_de_uso_claude-sonnet-5-5.json evaluacion/resultados/casos_de_uso_qwen3_4b.json
```

`--continuar` reusa las repeticiones que ya terminaron sin error: si la corrida se corta (cuota, red), repetir el mismo comando no paga dos veces lo ya medido. Para probar el circuito gastando lo mínimo, antes: `--solo rag_ups --repeticiones 1`.

Ojo al comparar: con el código actual Claude no usa caché de prompt (falta `cache_control`, PLAN_V2 §4.2) y Gemini sí (implícita), así que el costo de Claude sale sin caché. Además el recorte del historial sigue en `MODEL_NUM_CTX` (8192) también para los modelos por API.
