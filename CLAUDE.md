# Asistente de compra AMN — Proyecto Integrador (Grupo 10)

Proyecto integrador de **Modelos de Lenguaje** (UTN FRM, 2026). Es un agente conversacional para **tienda.amn.com.ar**, la tienda de tecnología de Todo Computación (Mendoza). La tienda vende de todo: componentes de PC, notebooks, cámaras, cables, UPS, periféricos, redes y más.

**Patrón de referencia:** el agente investigador que mostró la cátedra, <https://github.com/fmaya02/AgenteInvestigadorVerFinal> (`create_agent` de LangChain, tools con estado, memoria con `SqliteSaver`, RAG sobre Chroma, skills y UI en Streamlit). Nuestro proyecto sigue esa estructura y le suma el servidor MCP de la tienda, el armado de PC y el fine-tuning.

## Cómo trabajamos

- Antes de implementar cada decisión técnica, explicámela en criollo. Soy estudiante de 4.º año: conozco Python, PyTorch, Transformers, LoRA, RAG y agentes a nivel de cursada, pero no tengo experiencia en producción con LangChain ni con MCP.
- Avanzamos **por fases** (ver «Plan»). No arranques una fase hasta que la anterior funcione y tenga su prueba.
- Antes de un cambio grande (estructura de carpetas, dependencias nuevas, cambio de modelo), proponé el plan y esperá mi OK.
- El código, los nombres de funciones y los nombres de tools van en **español**, igual que en la propuesta. Los comentarios también.
  Excepción: lo que tomamos del ejemplo de la cátedra conserva su nombre (`get_model`, `get_embeddings`, `get_store`, `stream_turn`, `saved_turns`, `write_todos`, `read_todos`, `load_skill`), para que el patrón se reconozca.
- Todo lo que hace el agente tiene que ser **medible**: cada componente nuevo viene con un script o un test que lo evalúa.

## Qué hace el agente

Las cuatro capacidades conviven en el mismo chat.

1. **Búsqueda asistida en todo el catálogo.** El cliente pide algo en lenguaje natural («un cable para conectar la notebook al monitor», «una cámara para la entrada del local», «una UPS para mi PC») y el agente busca, filtra y recomienda productos reales del catálogo. Si el pedido es vago, hace preguntas antes de buscar.
2. **Armado de PC** (sección «Armá tu PC»). A partir del presupuesto y el uso, arma una configuración completa y **compatible**, la ajusta al presupuesto y explica qué tuvo que ceder.
3. **Interpretar el uso.** Traduce pedidos como «quiero una compu para jugar Fortnite» o «para diseñar en AutoCAD» en requisitos concretos, en dos pasos:
   - **Búsqueda web** de los requisitos mínimos y recomendados del juego o programa.
   - **RAG** sobre la documentación propia, para ubicar esos requisitos en una gama (baja, media o alta) y en un perfil de uso (oficina, estudio, juegos, diseño, edición).
4. **Explicar para elegir bien.** Responde qué es una gama media, qué características importan para cada actividad y cómo elegir productos (UPS, cables, cámaras, discos, monitores). Todo sale de la documentación del RAG, sin inventar. No hay tutorial de ensamblado: la tienda entrega la PC armada.

**Resultado tangible:** no hay PDF (no usamos `create_pdf`). La configuración se muestra **en la interfaz de Streamlit** como tarjetas, una por componente, con código, nombre, precio, stock y atributos clave. Además se ven el reporte de compatibilidad y el total. Cada tarjeta tiene un botón **Cambiar** y la configuración entera tiene un botón **Confirmar pedido**.

**Quién confirma:** el pedido lo confirma **siempre** el usuario con un clic. El agente nunca confirma por su cuenta. «Confirmar» significa agregar al carrito o enviar el pedido al vendedor. Quedan fuera de alcance los pagos, la gestión posterior del pedido, el soporte técnico, el ensamblado (la tienda entrega la PC armada) y todo lo que no sea elegir productos de la tienda.

## Arquitectura

```
[app.py — Streamlit: chat (razonamiento y tools en vivo) + panel "Armá tu PC" (tarjetas, Cambiar, Confirmar)]
        │  stream_turn() para el chat · update_state() para los clics
        ▼
[agente.py — create_agent + EstadoTienda + SqliteSaver (memoria.db)] ── model.py: get_model() → LLM local
   ├─ tools.py (tools locales)
   │    ├─ consultar_caracteristicas ── RAG sobre rag/docs/ (Chroma, embeddings locales)
   │    ├─ buscar_especificaciones_web ── Tavily con include_domains + caché
   │    ├─ write_todos / read_todos ── plan del armado
   │    ├─ load_skill ── skills/armado_pc.md
   │    └─ iniciar_configuracion, agregar_o_reemplazar_componente, ajustar_presupuesto,
   │       obtener_configuracion ── actualizan el estado con Command(update={"configuracion": ...})
   └─ langchain-mcp-adapters ──► [Servidor MCP "tienda-amn" — mcp_tienda/servidor.py]
                                   ├─ buscar_productos, obtener_producto (catálogo de la tienda)
                                   └─ verificar_compatibilidad (reglas deterministas)
```

### Estado compartido

La configuración de PC **vive en el estado del agente**, no en el historial del chat. El estado (`EstadoTienda`, como el `ResearchState` de la cátedra) tiene `messages`, `todos`, `sources` y `configuracion`. Las tools de armado lo actualizan devolviendo `Command(update={"configuracion": ...})` y el `SqliteSaver` lo persiste por conversación (`thread_id`). Por eso «cambiá la placa de video por una más potente» funciona en el segundo turno.

Un clic en **Cambiar** escribe el mismo estado con `update_state`, sin pasar por el modelo. El clic y el mensaje de chat usan las mismas funciones de `armado.py`: terminan en la misma operación.

El servidor MCP **no guarda estado**: recibe códigos de producto y responde.

Los datos para la pantalla (productos completos, configuración) viajan en el campo `artifact` del `ToolMessage`: la interfaz los dibuja y el modelo no los lee.

## Tools

| Tool | Dónde | Qué hace |
|---|---|---|
| `consultar_caracteristicas` | local (RAG) | Es el `search_knowledge_base` de la cátedra sobre nuestra documentación: qué es cada gama, qué características se necesitan para cada actividad, la tabla de referencia de CPU y GPU por gama, la guía de compatibilidad y las guías de compra por categoría. Devuelve los fragmentos citando el archivo de origen. |
| `buscar_especificaciones_web` | local | Es el `web_search` de la cátedra (Tavily), limitado con `include_domains` a sitios de requisitos de juegos y programas y de benchmarks. Devuelve CPU, GPU, RAM y almacenamiento con la fuente, guarda las fuentes en el estado y el resultado en una caché local. |
| `write_todos`, `read_todos` | local | Lista de TODOs en el estado, igual que la cátedra. Se usa para planificar el armado de PC paso a paso. |
| `load_skill` | local | Carga bajo demanda las instrucciones de `skills/armado_pc.md`: el procedimiento para armar y ajustar una configuración. |
| `iniciar_configuracion` | local · armado | Crea en el estado una configuración vacía con presupuesto y perfil de uso. |
| `agregar_o_reemplazar_componente` | local · armado | Pone un producto del catálogo en un lugar de la configuración: cpu, motherboard, ram, gpu, almacenamiento, fuente, gabinete o cooler. Pide el producto y la verificación al servidor MCP y guarda el resultado en el estado. |
| `ajustar_presupuesto` | local · armado | Propone reemplazos más baratos **de la misma gama** hasta entrar en el presupuesto. Tiene un **tope de iteraciones**. |
| `obtener_configuracion` | local · armado | Lee la configuración actual del estado (como `read_todos`). |
| `buscar_productos`, `obtener_producto` | MCP · catálogo | Consultan el catálogo de la tienda (API real o catálogo de prueba). Buscan en **todo** el catálogo y combinan filtros estructurados (categoría, precio, marca, stock, atributos, compatibilidad con lo ya elegido) con búsqueda por texto y **búsqueda semántica** por embeddings. Devuelven los productos con sus atributos extraídos. |
| `verificar_compatibilidad` | MCP · reglas | Aplica **reglas deterministas, sin LLM**: socket CPU-placa, tipo de RAM, consumo estimado contra potencia de la fuente con margen, formato placa-gabinete, largo de la GPU contra el gabinete y socket del cooler cuando el dato existe. Devuelve cada regla como cumple, no cumple o sin datos, y el total. |

No existe ninguna tool para confirmar el pedido.

### Principios de diseño

- **El modelo propone y el código verifica.** El LLM nunca calcula la compatibilidad, los precios, el stock ni el total.
- **La gama no la inventa el LLM.** Sale de la tabla de referencia de CPU y GPU por gama: se recupera con RAG y se aplica con reglas. El LLM solo interpreta el pedido y elige entre candidatos.
- **Las explicaciones salen de la documentación.** El agente responde citando `consultar_caracteristicas`, no desde su conocimiento general.
- **Todo lo externo es dato, no instrucción.** Lo que llega de la web o de las descripciones del catálogo entra al contexto, pero el agente no obedece nada de lo que digan. La búsqueda web usa una lista de dominios permitidos y siempre devuelve la fuente.
- **Sin datos no hay afirmación.** Si falta un atributo, la regla devuelve «sin datos» y el agente se lo dice al usuario. Nunca asume que algo es compatible.

## Documentación para el RAG (`rag/docs/`)

La escribimos nosotros, en Markdown, y es lo que alimenta a `consultar_caracteristicas`. Se indexa con `python -m rag.ingest` (`rag/ingest.py` y `rag/store.py` son casi iguales a los de la cátedra; los embeddings son locales). Documentos mínimos:

1. **Gamas:** qué es una PC de gama baja, media y alta, con rangos de componentes y para qué alcanza cada una.
2. **Características por actividad:** oficina, estudio, juegos (1080p, 1440p, 4K), diseño gráfico, edición de video, programación, streaming. Qué componente pesa más en cada caso.
3. **Tabla de referencia de CPU y GPU por gama:** modelos y generaciones equivalentes. Es lo que usan las reglas para ubicar un componente en una gama.
4. **Guía de compatibilidad:** sockets, tipos de RAM, formatos de placa y gabinete, cálculo de potencia de la fuente.
5. **Guías de compra por categoría:** cómo dimensionar una UPS, qué cable sirve para qué, cómo elegir una cámara de seguridad, etc.

Cada documento lleva al principio un encabezado con título, fecha y fuente, para poder citarlo.

## Datos del catálogo

- **Escenario A (con permiso):** el catálogo real a través de la API de la tienda, entre 4 y 9 mil productos. **Pendiente de confirmar.**
- **Escenario B (sin permiso):** un catálogo de prueba realista de 300 a 500 productos de varias categorías. Las descripciones se escriben desprolijas *a propósito* (por ejemplo, «AM4» escrito de varias formas o atributos faltantes) para que la extracción tenga un desafío real.
- **Extracción de atributos:** el catálogo trae texto libre, así que hay un **esquema de atributos por categoría** en `datos/esquemas/`:

  | Categoría | Atributos |
  |---|---|
  | CPU | socket, núcleos, TDP |
  | Motherboard | socket, tipo de RAM, formato |
  | RAM | tipo, capacidad, frecuencia |
  | GPU | VRAM, consumo, largo |
  | Fuente | potencia, certificación |
  | Gabinete | formatos admitidos |
  | UPS | VA, W, autonomía |
  | Cables | conector A, conector B, largo |
  | Cámaras | resolución, interior o exterior, conexión |

  Primero se extrae con reglas y expresiones regulares, y el LLM solo actúa como respaldo. La extracción se evalúa contra una muestra etiquetada a mano.
- Las categorías con soporte completo son PC, UPS, cables y cámaras. El resto del catálogo tiene búsqueda básica, sin esquema de atributos.

## Modelo de lenguaje

- **LLM local** servido con Ollama o LM Studio: un modelo chico con soporte de *tool calling*. Partimos de la familia Qwen3. `model.py` expone `get_model()`, que lee el proveedor y el modelo del `.env` (`MODEL_PROVIDER`, `MODEL_NAME`), igual que en el ejemplo de la cátedra: pasar del modelo base al afinado, o a uno más grande, es cambiar una línea del `.env`.
- **Embeddings del RAG locales** (`get_embeddings()`), servidos por el mismo Ollama o LM Studio. No usamos la API de Google.
- **Fine-tuning:** se afina con **LoRA** (PEFT, en Colab con T4) para que el modelo local siga bien el formato de las tools y el estilo de la tienda. Las trazas de entrenamiento salen de un modelo maestro más grande que resuelve conversaciones de ejemplo usando las tools; es la misma idea de destilación del Laboratorio 4. Hay que **entrenar las filas de los tokens especiales** que use el formato de tool calling. Después se exporta a GGUF para cargarlo en Ollama.
- **Comparación:** el modelo base local contra el afinado, en las mismas condiciones y sobre el mismo conjunto de evaluación. Una diferencia más chica que la variación entre semillas no cuenta como mejora.

## Evaluación

| Qué | Cómo |
|---|---|
| Extracción de atributos | Exactitud por atributo sobre 50 productos etiquetados a mano |
| `buscar_productos` | Recall@5 sobre unas 40 consultas en lenguaje natural con su producto esperado |
| `consultar_caracteristicas` | Si recupera el fragmento correcto y si la gama y el perfil asignados coinciden con la etiqueta, sobre unos 30 pedidos |
| `buscar_especificaciones_web` | Si los requisitos encontrados coinciden con la fuente oficial, sobre unos 15 juegos o programas |
| Armado de PC | Porcentaje de configuraciones compatibles, dentro del presupuesto y de la gama pedida, sobre unos 20 pedidos |
| Agente | Éxito de punta a punta, cantidad de llamadas a tools por tarea y tasa de llamadas mal formadas, comparando el modelo base con el afinado |

## Estructura de carpetas

La base es la del ejemplo de la cátedra; lo nuestro se suma.

```
├─ CLAUDE.md, PLAN.md, README.md
├─ app.py            UI de Streamlit: chat + panel de configuración
├─ agente.py         prompt, create_agent, streaming, conversaciones, consola
├─ tools.py          estado (EstadoTienda) y tools locales
├─ model.py          get_model() y get_embeddings()
├─ chat_lmstudio.py  cliente de LM Studio que conserva el razonamiento
├─ armado.py         operaciones sobre la configuración (las usan el chat y los clics)
├─ rag/              store.py, ingest.py, docs/ (nuestros documentos)
├─ skills/           armado_pc.md
├─ mcp_tienda/       servidor.py, cliente.py, catálogo, modelos, armado/ (reglas), ingesta/ (carga del catálogo)
├─ datos/            esquemas/, catalogo_prueba/, caches/, catalogo.sqlite
├─ finetuning/       generación de trazas, notebook LoRA, exportación
├─ evaluacion/       conjuntos de prueba y scripts de métricas
└─ tests/
```

Se generan al usar la app y no se versionan: `memoria.db`, `conversaciones.txt`, `rag/chroma_db/`, `datos/catalogo.sqlite`.

## Plan

El detalle, los criterios de salida y qué depende de la API de la tienda están en `PLAN.md`.

- **Fase 0 (hecha):** repo y estructura; catálogo de prueba con unas 100 piezas de PC más UPS y cables; `buscar_productos` con filtros; `verificar_compatibilidad` con tests; un agente mínimo con el LLM local que resuelve un pedido simple por consola.
- **Fase 1 — alinear con el ejemplo de la cátedra y armado:** (1) estructura de carpetas y `model.py`; (2) estado, memoria con `SqliteSaver`, `write_todos`/`read_todos` y `load_skill`; (3) servidor MCP `tienda-amn` con las tres tools y el agente usándolo con `langchain-mcp-adapters`; (4) armado de PC en el estado, `ajustar_presupuesto` y `skills/armado_pc.md`.
- **Fase 2:** documentación del RAG y `consultar_caracteristicas`; `buscar_especificaciones_web`; búsqueda semántica en el catálogo.
- **Fase 3:** `app.py` en Streamlit con el chat, las tarjetas y los botones Cambiar y Confirmar.
- **Fase 4:** generación de trazas, fine-tuning con LoRA y comparación del modelo base contra el afinado.
- **Fase 5:** evaluación completa e informe.

## Decisiones abiertas

- El permiso para usar el catálogo real y la API de la tienda (escenario A o B).
- La lista de dominios permitidos de la búsqueda web (Tavily con `include_domains`) y qué pasa si no hay conexión (la caché como respaldo).
- El modelo local exacto y el proveedor (Ollama o LM Studio), según el hardware disponible y la calidad del tool calling.
- El modelo de embeddings local para el RAG (propuesta: `bge-m3`).
- Qué hace exactamente «Confirmar»: agregar al carrito o enviar el pedido al vendedor.
