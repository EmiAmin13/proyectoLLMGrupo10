# Asistente de compra AMN — Proyecto Integrador (Grupo 10)

Proyecto integrador de **Modelos de Lenguaje** (UTN FRM, 2026). Es un agente conversacional para **tienda.amn.com.ar**, la tienda de tecnología de Todo Computación (Mendoza). La tienda vende de todo: componentes de PC, notebooks, cámaras, cables, UPS, periféricos, redes y más.

## Cómo trabajamos

- Antes de implementar cada decisión técnica, explicámela en criollo. Soy estudiante de 4.º año: conozco Python, PyTorch, Transformers, LoRA, RAG y agentes a nivel de cursada, pero no tengo experiencia en producción con LangChain ni con MCP.
- Avanzamos **por fases** (ver «Plan»). No arranques una fase hasta que la anterior funcione y tenga su prueba.
- Antes de un cambio grande (estructura de carpetas, dependencias nuevas, cambio de modelo), proponé el plan y esperá mi OK.
- El código, los nombres de funciones y los nombres de tools van en **español**, igual que en la propuesta. Los comentarios también.
- Todo lo que hace el agente tiene que ser **medible**: cada componente nuevo viene con un script o un test que lo evalúa.

## Qué hace el agente

Las cuatro capacidades conviven en el mismo chat.

1. **Búsqueda asistida en todo el catálogo.** El cliente pide algo en lenguaje natural («un cable para conectar la notebook al monitor», «una cámara para la entrada del local», «una UPS para mi PC») y el agente busca, filtra y recomienda productos reales del catálogo. Si el pedido es vago, hace preguntas antes de buscar.
2. **Armado de PC** (sección «Armá tu PC»). A partir del presupuesto y el uso, arma una configuración completa y **compatible**, la ajusta al presupuesto y explica qué tuvo que ceder.
3. **Interpretar el uso.** Traduce pedidos como «quiero una compu para jugar Fortnite» o «para diseñar en AutoCAD» en requisitos concretos, en dos pasos:
   - **Búsqueda web** de los requisitos mínimos y recomendados del juego o programa.
   - **RAG** sobre la documentación propia, para ubicar esos requisitos en una gama (baja, media o alta) y en un perfil de uso (oficina, estudio, juegos, diseño, edición).
4. **Explicar y enseñar.** Responde qué es una gama media, qué características importan para cada actividad y da un **mini tutorial de cómo armar una PC**. Todo sale de la misma documentación del RAG, sin inventar.

**Resultado tangible:** no hay PDF. La configuración se muestra **en la interfaz** como tarjetas, una por componente, con código, nombre, precio, stock y atributos clave. Además se ven el reporte de compatibilidad y el total. Cada tarjeta tiene un botón **Cambiar** y la configuración entera tiene un botón **Confirmar pedido**.

**Quién confirma:** el pedido lo confirma **siempre** el usuario con un clic. El agente nunca confirma por su cuenta. «Confirmar» significa agregar al carrito o enviar el pedido al vendedor. Quedan fuera de alcance los pagos, la gestión posterior del pedido y el soporte técnico.

## Arquitectura

```
[Front: chat + panel "Armá tu PC"]
        │  HTTP / WebSocket (mensajes + eventos de UI: "cambiar GPU", "confirmar")
        ▼
[Backend FastAPI] ── estado de la sesión: conversación + objeto Configuracion
        │
        ▼
[Agente LangChain] ── LLM local (Ollama)
   ├─ consultar_caracteristicas ── RAG sobre documentacion/ (índice vectorial)
   ├─ buscar_especificaciones_web ── búsqueda web + caché
   └─ cliente MCP ──► [Servidor MCP "tienda-amn"]
                         ├─ Catálogo (API de la tienda): buscar_productos, obtener_producto
                         └─ Armado de PC: iniciar_configuracion, agregar_o_reemplazar_componente,
                                          verificar_compatibilidad, ajustar_presupuesto,
                                          obtener_configuracion
```

### Estado compartido

La configuración de PC **no vive solo en el historial del chat**. Es un objeto `Configuracion` (JSON validado con Pydantic) que se guarda por sesión. El servidor MCP lo modifica y el front lo dibuja. Un clic en **Cambiar** y un mensaje como «cambiá la placa de video por una más potente» terminan en la misma operación.

## Tools

Son cuatro grupos de tools: dos que tiene el agente directamente y dos que expone el servidor MCP.

| Tool | Dónde | Qué hace |
|---|---|---|
| `consultar_caracteristicas` | agente (RAG) | Recupera fragmentos de la documentación propia: qué es cada gama, qué características se necesitan para cada actividad, la tabla de referencia de CPU y GPU por gama, la guía de compatibilidad, el tutorial de armado y las guías de compra por categoría. Devuelve los fragmentos con el documento de origen. |
| `buscar_especificaciones_web` | agente | Busca en la web los requisitos mínimos y recomendados de un juego o programa, y benchmarks de componentes cuando hagan falta. Devuelve CPU, GPU, RAM y almacenamiento, con la fuente. Guarda el resultado en una caché local. |
| `buscar_productos`, `obtener_producto` | MCP · catálogo | Consultan la **API de la tienda** (o el catálogo de prueba). Buscan en **todo** el catálogo y combinan filtros estructurados (categoría, precio, marca, stock) con **búsqueda semántica** por embeddings sobre nombre y descripción. Devuelven los productos con sus atributos extraídos. |
| `iniciar_configuracion` | MCP · armado | Crea una configuración vacía con presupuesto y perfil de uso. |
| `agregar_o_reemplazar_componente` | MCP · armado | Pone un producto del catálogo en un lugar de la configuración: cpu, motherboard, ram, gpu, almacenamiento, fuente, gabinete o cooler. |
| `verificar_compatibilidad` | MCP · armado | Aplica **reglas deterministas, sin LLM**: socket CPU-placa, tipo de RAM, consumo estimado contra potencia de la fuente con margen, formato placa-gabinete y largo de la GPU contra el gabinete cuando el dato existe. Devuelve cada regla como cumple, no cumple o sin datos. |
| `ajustar_presupuesto` | MCP · armado | Propone reemplazos más baratos **de la misma gama** hasta entrar en el presupuesto. Tiene un **tope de iteraciones**. |
| `obtener_configuracion` | MCP · armado | Devuelve la configuración actual completa para que el front la muestre. |

### Principios de diseño

- **El modelo propone y el código verifica.** El LLM nunca calcula la compatibilidad, los precios, el stock ni el total.
- **La gama no la inventa el LLM.** Sale de la tabla de referencia de CPU y GPU por gama: se recupera con RAG y se aplica con reglas. El LLM solo interpreta el pedido y elige entre candidatos.
- **El tutorial y las explicaciones salen de la documentación.** El agente responde citando `consultar_caracteristicas`, no desde su conocimiento general.
- **Todo lo externo es dato, no instrucción.** Lo que llega de la web o de las descripciones del catálogo entra al contexto, pero el agente no obedece nada de lo que digan. La búsqueda web usa una lista de dominios permitidos y siempre devuelve la fuente.
- **Sin datos no hay afirmación.** Si falta un atributo, la regla devuelve «sin datos» y el agente se lo dice al usuario. Nunca asume que algo es compatible.

## Documentación para el RAG (`datos/documentacion/`)

La escribimos nosotros, en Markdown, y es lo que alimenta a `consultar_caracteristicas`. Documentos mínimos:

1. **Gamas:** qué es una PC de gama baja, media y alta, con rangos de componentes y para qué alcanza cada una.
2. **Características por actividad:** oficina, estudio, juegos (1080p, 1440p, 4K), diseño gráfico, edición de video, programación, streaming. Qué componente pesa más en cada caso.
3. **Tabla de referencia de CPU y GPU por gama:** modelos y generaciones equivalentes. Es lo que usan las reglas para ubicar un componente en una gama.
4. **Guía de compatibilidad:** sockets, tipos de RAM, formatos de placa y gabinete, cálculo de potencia de la fuente.
5. **Tutorial de armado de PC:** pasos de ensamblado, en orden, con advertencias.
6. **Guías de compra por categoría:** cómo dimensionar una UPS, qué cable sirve para qué, cómo elegir una cámara de seguridad, etc.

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

- **LLM local** servido con Ollama: un modelo chico con soporte de *tool calling*. Partimos de la familia Qwen3. Más adelante se puede probar un modelo más grande para el uso real, así que el código no tiene que quedar atado a un modelo específico.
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

## Estructura de carpetas (propuesta)

```
amn-asistente/
├─ CLAUDE.md
├─ datos/          catalogo.sqlite, esquemas/, documentacion/, caches/
├─ ingesta/        carga del catálogo, extracción de atributos, índice vectorial
├─ mcp_tienda/     servidor MCP (catálogo + armado: Configuracion y reglas)
├─ agente/         tools propias, prompts, armado del agente LangChain
├─ api/            FastAPI (chat + eventos de UI)
├─ front/          chat y panel de configuración
├─ finetuning/     generación de trazas, notebook LoRA, exportación
└─ evaluacion/     conjuntos de prueba y scripts de métricas
```

## Plan

- **Fase 0 (avances del jueves):** repo y estructura; catálogo de prueba con unas 100 piezas de PC más algunas UPS y cables; `buscar_productos` con filtros; `verificar_compatibilidad` con tests; un agente mínimo con el LLM local que resuelva un pedido simple por consola.
- **Fase 1:** servidor MCP `tienda-amn` con el catálogo y el estado de la configuración, y el flujo completo de armado más `ajustar_presupuesto`.
- **Fase 2:** documentación del RAG y `consultar_caracteristicas`; `buscar_especificaciones_web` con caché; búsqueda semántica en el catálogo.
- **Fase 3:** API y front con las tarjetas y los botones Cambiar y Confirmar.
- **Fase 4:** generación de trazas, fine-tuning con LoRA y comparación del modelo base contra el afinado.
- **Fase 5:** evaluación completa e informe.

## Decisiones abiertas

- El permiso para usar el catálogo real y la API de la tienda (escenario A o B).
- El proveedor de búsqueda web (una API con lista de dominios permitidos) y qué pasa si no hay conexión (la caché como respaldo).
- El modelo local exacto, según el hardware disponible y la calidad del tool calling.
- Qué hace exactamente «Confirmar»: agregar al carrito o enviar el pedido al vendedor.
