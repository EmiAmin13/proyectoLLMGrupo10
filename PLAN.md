# Plan — Asistente de compra AMN (Grupo 10)

## Contexto

Hay que construir el agente que describe `CLAUDE.md` (búsqueda en catálogo, armado de PC compatible, interpretación de uso con web + RAG, explicaciones desde documentación propia, tarjetas + Cambiar/Confirmar). El repo está vacío y **todavía no tenemos la API ni la BD de la tienda** (el sitio sigue en desarrollo). Objetivo del plan: que **nada del proyecto quede bloqueado esperando la API**, y que cuando llegue, conectarla sea cambiar un solo archivo y volver a correr la ingesta.

## La idea central (en criollo)

**El agente nunca habla con la API de la tienda. Habla con nuestra base local (`datos/catalogo.sqlite`).** La API (o la BD, o un Excel exportado) solo *alimenta* esa base.

```
[fuente de datos]  ──►  ingesta (normaliza + extrae atributos + embeddings)  ──►  catalogo.sqlite + índice
  ├─ prueba  (JSON que generamos nosotros)      ← hoy
  ├─ export  (CSV/JSON que nos pase la tienda)  ← si llega antes que la API
  └─ api     (adaptador HTTP)                   ← cuando llegue
```

Por qué así y no consultar la API en vivo:
- La búsqueda semántica sobre 4–9 mil productos necesita un índice de embeddings local sí o sí; no se puede pedir a la API «buscame por significado».
- Los atributos (socket, tipo de RAM, potencia) los extraemos nosotros del texto libre; eso hay que precalcularlo, no hacerlo en cada consulta.
- Si la API cambia (el sitio está en desarrollo), se rompe un solo archivo (el adaptador), no el agente.

Lo único que sí conviene pedir en vivo a la API es **precio y stock al momento de confirmar** (en Argentina cambian seguido). Eso es otro adaptador chico.

Cada fuente cumple el mismo contrato: devolver `ProductoCrudo` (código, nombre, descripción, categoría, marca, precio, stock, url, imagen). Un **test de contrato** valida cualquier fuente: es «el examen que tiene que aprobar la API para entrar».

## Qué depende de la API y qué no

| Depende de la API/BD | No depende (se hace ya) |
|---|---|
| `ingesta/fuentes/api.py` (adaptador) | Modelos Pydantic, esquemas de atributos, extracción |
| Refresco de precio/stock al confirmar | `buscar_productos` / `obtener_producto` sobre SQLite |
| Destino real de «Confirmar» (carrito o envío al vendedor) | Reglas de compatibilidad, `Configuracion`, `ajustar_presupuesto` |
| Re-etiquetar los conjuntos de evaluación con productos reales | Servidor MCP, agente LangChain, RAG, búsqueda web |
| | API FastAPI y front (con «Confirmar» simulado) |
| | Trazas, fine-tuning LoRA, comparación base vs. afinado |

**Fecha de corte:** si al terminar la Fase 2 no hay API ni export, cerramos con **escenario B** (ya previsto en `CLAUDE.md`) y el informe lo explica. El adaptador queda escrito contra la documentación que hayan pasado.

## Qué pedirle a la tienda (checklist)

1. **Ya mismo, aunque no haya API:** un export de 50–100 productos reales (CSV/Excel del panel admin sirve). Con eso hacemos el catálogo de prueba realista y la muestra etiquetada de 50 productos.
2. Documentación de la API: endpoints de listado (paginado), detalle por código, categorías; autenticación (token); límite de pedidos; si hay entorno de prueba (staging).
3. Campos: precio con o sin IVA, moneda, stock (¿por sucursal?), imágenes, URL del producto, árbol de categorías.
4. ¿La sección «Armá tu PC» ya tiene atributos estructurados (socket, tipo de RAM, potencia)? Si los tienen, la extracción pasa a ser solo respaldo.
5. Qué es «Confirmar»: endpoint de carrito, o mail/WhatsApp al vendedor.
6. **BD solo si no hay API**, y en ese caso: usuario de solo lectura o un dump. Preferimos API + export: acoplarse al esquema interno de su BD es frágil e implica riesgo de seguridad.
7. Permiso por escrito para uso académico. Si el repo es público, **los datos reales y el token no se suben** (`.env` y `datos/*.sqlite` en `.gitignore`).

## Decisiones técnicas (por defecto, configurables)

- **Entorno:** `uv` + `pyproject.toml`, Python ≥ 3.11, `pytest`, `ruff`. La estructura de carpetas de `CLAUDE.md` va en la raíz del repo.
- **LLM:** Ollama, `qwen3:4b` por defecto (corre en CPU o GPU chica); variable `AMN_MODELO` para pasar a `qwen3:8b` u otro sin tocar código. Temperatura 0.
- **Agente:** LangChain 1.x (`create_agent` + `ChatOllama`).
- **Modelos compartidos** (`ProductoCrudo`, `Producto`, `Configuracion`, `ResultadoRegla`): en `mcp_tienda/modelos.py`, porque el servidor MCP es el dueño del catálogo y de la configuración; la ingesta los importa.
- **Lógica pura separada del transporte:** las funciones de catálogo y armado son Python común. En la Fase 0 el agente las usa como tools directas; en la Fase 1 el servidor MCP las envuelve y el agente pasa a usarlas por MCP **sin cambiar la lógica**.
- **Agregados chicos al esquema de `CLAUDE.md`** (lo necesitan las reglas o los slots): gabinete `largo_max_gpu_mm` (opcional), almacenamiento (tipo, capacidad), cooler (sockets, altura).

## Fases

### Fase 0 — para el jueves 12/11 (todo sin API)

1. **Estructura:** copiar `CLAUDE.md` y este plan (`PLAN.md`) al repo, `pyproject.toml`, `.gitignore`, `.env.example` (`AMN_MODELO`, `AMN_OLLAMA_URL`, `AMN_FUENTE_CATALOGO=prueba`).
2. **Esquemas** `datos/esquemas/*.yaml`: un archivo por categoría (CPU, motherboard, RAM, GPU, fuente, gabinete, almacenamiento, cooler, UPS, cables), con nombre, tipo y unidad de cada atributo.
3. **Catálogo de prueba (~100 piezas de PC + ~8 UPS + ~10 cables):**
   - `datos/catalogo_prueba/semillas.yaml`: modelos reales con sus specs reales (Ryzen 5 5600, B550, DDR4/DDR5, RTX/RX, etc.), sockets AM4/AM5/LGA1700 mezclados; precios inventados en ARS.
   - `ingesta/generar_catalogo_prueba.py` (semilla fija): arma descripciones desprolijas («AM4», «am4», «Socket AM-4»; «650W», «650 watts»; atributos que faltan; mayúsculas, restos de HTML) y guarda a la vez las etiquetas correctas.
   - Advertencia honesta: si las regex se escriben mirando nuestro propio generador, la exactitud da optimista. Para mitigarlo, uno del grupo escribe las variantes y otro las regex; la medición que vale es la de los 50 productos reales cuando lleguen.
4. **Ingesta:** `ingesta/fuentes/base.py` (contrato `FuenteCatalogo`), `fuentes/prueba.py`, `fuentes/api.py` (esqueleto con `NotImplementedError` y la lista de lo que falta saber), `ingesta/extraccion.py` (regex por categoría guiadas por el esquema; respaldo LLM queda para más adelante), `ingesta/cargar.py` (CLI: fuente → extracción → SQLite con FTS5).
5. **`buscar_productos` / `obtener_producto`** en `mcp_tienda/catalogo.py`: filtros SQL (categoría, rango de precio, marca, con stock, atributos) + búsqueda de texto FTS5 (sin tildes). La búsqueda semántica llega en la Fase 2.
6. **`verificar_compatibilidad`** en `mcp_tienda/armado/reglas.py`, determinista: socket CPU–placa, tipo de RAM, consumo (TDP CPU + consumo GPU + base) contra potencia de la fuente con margen (30 %, configurable), formato placa–gabinete, largo GPU–gabinete si hay dato. Cada regla devuelve `cumple | no_cumple | sin_datos` con detalle. Nunca asume.
7. **Agente mínimo por consola:** `agente/tools.py`, `agente/prompts.py`, `agente/consola.py`. Debe resolver un pedido simple («un cable HDMI de 2 metros», «una UPS para mi PC») con productos reales del catálogo de prueba.
8. **Pruebas:** `tests/test_extraccion.py`, `test_buscar_productos.py`, `test_compatibilidad.py` (casos que cumplen, que no cumplen y sin datos), `test_contrato_fuente.py`, `test_agente_smoke.py` (marcado `ollama`; se saltea si no hay Ollama). `evaluacion/extraccion.py`: exactitud por atributo contra las etiquetas del generador.

### Fase 1 — Servidor MCP y flujo de armado

- `mcp_tienda/servidor.py` con FastMCP (SDK oficial `mcp`, transporte stdio): tools de catálogo + `iniciar_configuracion`, `agregar_o_reemplazar_componente`, `verificar_compatibilidad`, `ajustar_presupuesto`, `obtener_configuracion`.
- `Configuracion` persistida por `sesion_id` en una tabla SQLite (no en el historial del chat).
- **Se adelanta la tabla de referencia CPU/GPU por gama** (documento 3 del RAG) como Markdown con una tabla que el código parsea: `ajustar_presupuesto` la necesita para reemplazar «dentro de la misma gama». Una sola fuente de verdad para RAG y reglas.
- `ajustar_presupuesto`: reemplaza primero el componente con más margen por el candidato más barato de su gama que mantenga la compatibilidad; tope de iteraciones; informa qué cedió.
- Agente pasa a usar las tools vía `langchain-mcp-adapters`.
- Prueba: tests del servidor MCP + `evaluacion/armado.py` sobre ~20 pedidos (compatible, dentro del presupuesto, en la gama pedida).

### Fase 2 — RAG, web y búsqueda semántica

- Los 6 documentos de `datos/documentacion/` con encabezado (título, fecha, fuente). Chunking por títulos de Markdown.
- Embeddings multilingües locales (`multilingual-e5-small` o `bge-m3` vía Ollama) + Chroma persistente.
- `consultar_caracteristicas` devuelve fragmentos con documento de origen. Eval: ~30 pedidos (fragmento correcto, gama y perfil).
- `buscar_especificaciones_web`: Tavily (tiene filtro `include_domains` = lista de dominios permitidos) + caché SQLite; la caché se precarga con los ~15 juegos/programas de evaluación para funcionar sin conexión. Eval contra fuente oficial.
- Catálogo: búsqueda híbrida (filtros + FTS + embeddings, combinados por ranking recíproco). Catálogo de prueba ampliado a 300–500 productos (cámaras, periféricos, redes). Eval: Recall@5 sobre ~40 consultas.
- Fecha de corte de la API (ver arriba).

### Fase 3 — API y front

- FastAPI: `POST /chat` + WebSocket para eventos de UI (`cambiar`, `confirmar`). «Cambiar» y «cambiá la GPU por una más potente» terminan en `agregar_o_reemplazar_componente`.
- Front HTML + JS sin framework (alcanza para tarjetas, botones y WebSocket): tarjetas por componente (código, nombre, precio, stock, atributos), reporte de compatibilidad, total.
- «Confirmar»: interfaz `DestinoPedido`; en escenario B guarda el pedido en una tabla `pedidos`; en escenario A llama al carrito o avisa al vendedor. Antes de confirmar, el código **recalcula total con precio y stock frescos**.

### Fase 4 — Fine-tuning

- Trazas con modelo maestro sobre el catálogo de prueba (las tools son las mismas con datos reales, las trazas siguen valiendo).
- QLoRA en Colab T4 sobre Qwen3 chico; entrenar filas de embedding de los tokens de tool calling (`trainable_token_indices` de PEFT). Merge → GGUF (llama.cpp) → `ollama create` con la plantilla de Qwen3.
- Comparación base vs. afinado, mismas condiciones, ≥ 3 semillas.

### Fase 5 — Evaluación completa e informe

- Correr todos los scripts de `evaluacion/`. Si llegó la API, repetir extracción y Recall@5 sobre datos reales.

## Cuando llegue la API (checklist del día D)

1. Completar `ingesta/fuentes/api.py` según su documentación; token en `.env`.
2. Correr `test_contrato_fuente.py` contra la API.
3. Etiquetar a mano 50 productos reales → medir extracción → ajustar regex.
4. `ingesta/cargar.py --fuente api` → regenerar embeddings.
5. Re-etiquetar las consultas de Recall@5 y los pedidos de armado con códigos reales → correr evaluación.
6. Conectar refresco de precio/stock y `DestinoPedido` real.

## Trabajo en paralelo (si son varios en el grupo)

Sin romper la regla de «no arrancar una fase sin terminar la anterior» en el código, estas tareas son contenido y pueden ir en paralelo desde ya: redactar los 6 documentos del RAG (empezando por la tabla de gamas), escribir las ~40 consultas de búsqueda y los ~20 pedidos de armado, y gestionar el pedido a la tienda.

## Verificación

- `uv run pytest` en verde (el smoke del agente se saltea si no hay Ollama; en la máquina de ustedes se corre con `ollama pull qwen3:4b`).
- `uv run python -m ingesta.cargar --fuente prueba` crea `datos/catalogo.sqlite` con ~118 productos y atributos.
- `uv run python -m evaluacion.extraccion` imprime exactitud por atributo.
- `uv run python -m agente.consola` → «necesito un cable HDMI de 2 metros» responde con códigos y precios del catálogo de prueba, y se ve la llamada a `buscar_productos` en el log.
- Al terminar Fase 0: commit y push a `claude/happy-einstein-pq2g59`.

## Pendientes que no bloquean

Hardware donde corre Ollama (define 4b u 8b), proveedor web definitivo, significado exacto de «Confirmar». Todos quedan detrás de configuración o de una interfaz.
