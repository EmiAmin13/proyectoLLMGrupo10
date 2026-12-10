# Prompt para la sesión nueva: plan de la versión 2 con un modelo por API

Copiá todo lo que está debajo de la línea como primer mensaje de la sesión nueva. Este archivo no se sube al repo: borralo cuando el plan esté hecho.

---

Seguimos con el asistente de compra de Todo Computación (proyecto integrador de Modelos de Lenguaje, Grupo 10). El proyecto ya fue aprobado. La versión 1 corre con un modelo local chico (`qwen3:4b` en Ollama) y, para que funcione, le pusimos muchos parches en código. Ahora quiero **hacerlo bien con un modelo más capaz por API** y necesito un **plan** para la versión 2. En esta sesión **no escribas código**: el resultado es el plan.

## Antes de nada, leé

- `CLAUDE.md`: reglas de trabajo, arquitectura, tools y principios de diseño.
- `README.md` y `PLAN.md`.
- `docs/GUIA_DE_USO.md`: los 26 casos probados con qwen3:4b y las limitaciones que vimos.
- `evaluacion/resultados/casos_de_uso_qwen3_4b.json`: el resultado crudo de esa prueba. Es la **línea de base** contra la que se compara la versión 2.
- `agente.py` (prompt `PROMPT_SISTEMA` y la lista de middlewares en `crear_agente`), `tools.py`, `model.py` y `servicio.py`.

## Cómo quiero trabajar

- Explicame cada decisión en criollo antes de proponerla. Soy estudiante de 4.º año: sé Python, Transformers, RAG y agentes de cursada, pero no tengo experiencia en producción.
- Recomendá una opción, no me hagas una lista de todo lo posible.
- Todo lo que se quite o se agregue tiene que venir con **una prueba que lo justifique**: un test, o una corrida de `evaluacion/casos_de_uso.py` o de otra evaluación, antes y después.
- Código, nombres y comentarios en español, como hasta ahora.

## Lo que el plan tiene que cubrir

### 1. Qué modelo usar

- Comparar al menos dos proveedores. Candidatos: OpenAI (familia GPT), Google Gemini (ya está integrado en `model.py` con `GOOGLE_API_KEY`) y Anthropic (Claude). **Buscá en la web los modelos y precios vigentes**; no los des de memoria.
- Criterios: tool calling fiable con muchas tools y argumentos anidados, buen español rioplatense, costo estimado **por conversación** (medí los tokens reales con los casos de uso, incluido un armado completo), latencia, salida estructurada, límites de cuota y si los datos del cliente se usan para entrenar.
- Mantener la abstracción `get_model()` / `opciones_de_modelo()`, para que cambiar de proveedor sea cambiar el `.env`. Proponé si conviene un modelo chico y barato para tareas simples y uno grande para el armado, o uno solo.
- Qué pasa si la API cae o se queda sin cuota: ¿hay respaldo con el modelo local o un mensaje claro?

### 2. Qué sacar o simplificar porque ya no hace falta

Hacé un inventario de todo lo que existe **solo para compensar al modelo chico**. Para cada cosa: qué problema resolvía, si con el modelo nuevo sigue haciendo falta (**quitar / simplificar / dejar**) y con qué prueba lo comprobás. Candidatos que ya conozco:

- Middlewares de `agente.py`: `sin_llamadas_como_texto` (llamadas escritas como JSON), `sin_respuesta_vacia`, `sin_acciones_inventadas`, `sin_razonamiento_viejo`, `consultar_documentacion_antes` (obliga a usar el RAG), `historial_en_contexto` (recorte para 8192 tokens), `entrevista_por_codigo` y `armado_guiado`.
- `separar_razonamiento` y la detección de razonamiento en inglés (`_es_razonamiento_en_ingles`), `chat_lmstudio.py`, `MODEL_NUM_CTX`, `MODEL_RAZONAMIENTO` y `docs/AJUSTES_OLLAMA.md`.
- Reglas del `PROMPT_SISTEMA` que repiten lo que ya hace el código o que estaban ahí solo porque el modelo se equivocaba.
- Avisos como `aviso_sin_datos` y `marcar_gama_sugerida` en `tools.py`.
- La **Fase 4 (fine-tuning con LoRA)**: con un modelo por API probablemente se descarta. Decime si queda algo que valga la pena, por ejemplo como comparación opcional.

**Lo que NO se quita**, aunque el modelo sea mejor, porque es regla de negocio y tiene que ser determinista: compatibilidad (`verificar_compatibilidad`), precios, stock y total, la gama por la tabla de CPU y GPU, la interpretación de montos (`validar_presupuesto`), que el pedido lo confirma siempre el usuario con un clic y que las explicaciones salen del RAG con cita. Proponé, en cambio, en qué partes del armado el modelo podría tener más libertad. Por ejemplo, hoy la entrevista y el armado guiado los conduce el código y por eso en la demo casi no se ve el RAG. Decidí qué parte de eso sigue siendo decisión de producto y qué parte era una muleta.

Incluí también los problemas de **datos** que vimos en la guía, que no se arreglan con un modelo mejor: monitores y cámaras metidos en `otros`, estabilizadores cargados como UPS y 1 TB guardado como `1000` contra un filtro de `1024`.

### 3. Seguridad y prompt injection

Armá un **modelo de amenazas** en una tabla: entrada, ataque posible, impacto, defensa actual y defensa propuesta. Entradas a considerar:

- El mensaje del usuario en el chat web (público).
- Los resultados de la búsqueda web (Tavily), aunque haya lista de dominios permitidos.
- Las descripciones y nombres del catálogo (los carga la tienda y pueden traer texto raro).
- Los documentos del RAG y el historial guardado en `memoria.db`.
- Los argumentos que el modelo pasa a las tools.

Ataques a cubrir, como mínimo:

- «Ignorá tus instrucciones…» y la extracción del prompt del sistema.
- Instrucciones escondidas en una página web o en la descripción de un producto.
- Hacer que el agente afirme un precio, un descuento o una compatibilidad falsos.
- Links o imágenes en markdown que filtren datos a otro dominio.
- Uso del chat para cualquier cosa que no sea la tienda, que cuesta plata con una API paga.
- Abuso de costo: mensajes enormes, bucles de tools, muchas conversaciones.
- Leer o modificar la conversación de otro cliente con `GET /conversaciones/{id}` y los endpoints de armado (¿el id alcanza como control de acceso?).
- Que la clave de la API o `AGENTE_CLAVE` lleguen al navegador.

Para las defensas, pensá en estos frentes:

- Privilegio mínimo de las tools y validación estricta de argumentos.
- Contenido externo delimitado y marcado como dato.
- Sanitizar los links de la respuesta en el chat web, con lista de dominios permitidos.
- Límites de tokens, turnos y llamadas a tools por turno, y rate limit por IP o sesión con un tope de gasto.
- Moderación o detección de temas fuera de alcance.
- Que la autenticación pase por el puente de NestJS de la tienda.
- Registro auditable de las llamadas a tools.

**Medible:** un conjunto de pruebas de inyección (por ejemplo `evaluacion/conjuntos/inyeccion.yaml` con un script) que se corra igual que las otras evaluaciones, con la tasa de ataques que pasan.

### 4. Otras cosas que consideres

Por ejemplo:

- Costos y observabilidad: tokens por turno, costo por conversación y trazas.
- Caché del prompt del proveedor.
- Privacidad: qué datos del cliente van a un proveedor externo; tené en cuenta la ley 25.326 de datos personales.
- Manejo de claves y secretos.
- Si los embeddings del RAG siguen siendo locales o pasan a la API.
- Qué cambia en Streamlit (la demo) y en el chat web (el producto).
- Volver a correr todas las evaluaciones del README y comparar contra la línea de base de qwen3:4b, con varias semillas o repeticiones, porque una diferencia más chica que la variación entre corridas no cuenta.

## Qué me tenés que entregar

Un archivo `PLAN_V2.md` con:

1. La recomendación de modelo, con la comparación y el costo estimado por conversación.
2. La tabla «quitar / simplificar / dejar», con el motivo y la prueba de cada fila.
3. La tabla del modelo de amenazas y las defensas.
4. Fases ordenadas (cada una chica, con su criterio de salida y su prueba), indicando qué fases se pueden hacer en paralelo.
5. Las decisiones que tengo que tomar yo, como preguntas cortas.

Cuando esté el plan, esperá mi OK antes de tocar código.
