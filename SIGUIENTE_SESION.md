# Prompt para continuar en una sesión nueva

Copiar todo lo que sigue como primer mensaje de la sesión nueva. Este archivo se puede borrar después.

---

Seguimos con el asistente de compra de Todo Computación (leé `CLAUDE.md`, `README.md` y los dos documentos de `docs/`). El alcance cambió respecto de `CLAUDE.md`: el entregable es **solo el agente** como servicio (`servicio.py`) más el componente de chat (`web/components/chat-agente/`) y la guía (`docs/GUIA_INTEGRACION.md`); la página la hace el programador de la tienda (Next + Nest). Streamlit quedó como banco de pruebas.

## Estado actual

Lo anterior al reparto del presupuesto está en el commit `0fc67f7`. Revisá `git status`: el reparto del presupuesto (script, documento del RAG, tests y el aviso en la skill) puede estar todavía sin commitear.

- Ingesta del catálogo real desde la API, con precios: `uv run python -m mcp_tienda.ingesta.cargar --fuente api --db datos/catalogo_real.sqlite` (ya cargado: 4.263 productos, 509 piezas de PC).
- Lector del formato de la tienda: `mcp_tienda/ingesta/formato_amn.py`. Lee atributos nuevos que ya están en los esquemas (`datos/esquemas/*.yaml`): `generacion`, `consumo_max_w`, `incluye_cooler`, `video_integrado` (cpu); `generaciones`, `ranuras_ram`, `puertos_sata`, `ranuras_m2` (motherboard); `potencia_enfriamiento_w` (cooler); `modulos`, `formato_modulo` (ram); `fuente_recomendada_w`, `conectores_energia` (gpu); `incluye_fuente`, `potencia_fuente_w` (gabinete); `conectores_pcie` (fuente); `conexion` (almacenamiento). Los valores sí/no son los textos `"si"` / `"no"`.
- Reporte de calidad del catálogo: `uv run python -m evaluacion.calidad_catalogo`.
- Reparto del presupuesto por gama con precios reales: `uv run python -m evaluacion.reparto_presupuesto --escribir-doc` genera `rag/docs/reparto_presupuesto.md`.
- Servicio HTTP del agente con eventos (`servicio.py`), tool `preguntar_al_usuario`, página de prueba en `web/`.
- Tests: `uv run pytest` (unos 200, tardan 4 a 7 minutos por los que usan el modelo local).

## Tarea de esta sesión: reglas nuevas de compatibilidad y cantidades

**Problema.** Las reglas de `mcp_tienda/armado/reglas.py` todavía son las del catálogo de prueba. Con el catálogo real casi todo da «sin datos» (la regla de la fuente usa `gpu.consumo_w`, que el catálogo real no trae) y no se usan los atributos nuevos. Además la configuración admite un solo producto por lugar, sin cantidad, y `motivos_para_no_confirmar` solo bloquea con «no cumple».

**Antes de implementar, proponeme el plan y esperá mi OK** (lo pide `CLAUDE.md`). Decisiones ya pensadas, para que las revises y no las redescubras:

1. **Catálogo de prueba.** Para que los tests existentes sigan teniendo armados compatibles, darle al catálogo generado los atributos nuevos como datos estructurados: un campo `atributos_declarados` en `ProductoCrudo`, que `procesar` (en `mcp_tienda/ingesta/cargar.py`) mezcla con lo extraído del texto. El generador (`mcp_tienda/ingesta/generar_catalogo_prueba.py`) los calcula desde `semillas.yaml` (por ejemplo `fuente_recomendada` ya está en `extra`). Es el mismo camino por el que entrarían los `specs` si la API los expone (propuesta P10 de `docs/MEJORAS_API_ARMADO_PC.md`). Hay que regenerar `productos_crudos.json`.
2. **Cantidades y segundo disco.** Agregar `cantidades: {lugar: n}` a la configuración (para `ram` y discos) y un lugar opcional `almacenamiento_extra` (categoría `almacenamiento`). El total pasa a ser precio × cantidad, calculado por el servidor MCP. Toca: `mcp_tienda/modelos.py` (`Slot`, `Configuracion`), `mcp_tienda/servidor.py` (`verificar_compatibilidad`), `armado.py` (`poner_componente`, `fusionar`, `ajustar_presupuesto`, `motivos_para_no_confirmar`, `resumen`), `tools.py` (`agregar_o_reemplazar_componente` con `cantidad`), `servicio.py` (`armado_publico`), `app.py` y el chat (`web/components/chat-agente/`).
3. **Reglas nuevas** (cada resultado lleva `critica: bool`):
   - `generacion_cpu_placa`: `cpu.generacion` ∈ `motherboard.generaciones`. Crítica.
   - `modulo_ram`: `ram.formato_modulo` tiene que ser `DIMM`. Crítica.
   - `ranuras_ram`: `ram.modulos × cantidad ≤ motherboard.ranuras_ram`. Crítica.
   - `video`: si no hay placa de video, `cpu.video_integrado` tiene que ser `si`. Crítica.
   - `cooler`: si no hay cooler, `cpu.incluye_cooler` tiene que ser `si`. Crítica.
   - `potencia_cooler` (si hay cooler): `potencia_enfriamiento_w ≥ cpu.consumo_max_w` (o `tdp_w`). Crítica.
   - `puertos_almacenamiento`: discos por `conexion` (M.2 / SATA) × cantidad ≤ `ranuras_m2` / `puertos_sata`. Un disco `M.2 SATA` da «sin datos» (no se sabe si la ranura lo admite). Crítica.
   - `potencia_fuente` (rehacer): la fuente es la elegida o la del gabinete (`incluye_fuente = si` → `potencia_fuente_w`). Lo requerido: si la placa de video trae `fuente_recomendada_w`, ese valor; si no, la cuenta actual (consumo de CPU + GPU + 75 W, más 30 %). Crítica.
   - `conectores_gpu` (no crítica) y `largo_gpu_gabinete` (no crítica; el catálogo real no trae el dato).
   - Las que ya existen (`socket_cpu_placa`, `tipo_ram`, `formato_placa_gabinete`, `socket_cooler`) quedan como críticas.
4. **Qué bloquea Confirmar.** Cualquier «no cumple», y «sin datos» solo en reglas críticas. Los lugares obligatorios dejan de ser una lista fija: la fuente no hace falta si el gabinete la trae.
5. **Candidatos** (`mcp_tienda/armado/candidatos.py`): sumar los filtros que corresponden a las reglas nuevas (generación, `formato_modulo = DIMM`, potencia del cooler, fuente según `fuente_recomendada_w`, discos según puertos libres). Ojo: filtrar por un atributo deja afuera los productos que no lo informan; en el catálogo real `gpu.consumo_w` no existe, así que no se puede filtrar por ese.
6. **Skill y prompt**: orden de pasos como el armado actual de la tienda (cpu → cooler si hace falta → motherboard → ram con cantidad → discos → gpu, obligatoria si la CPU no tiene video → gabinete → fuente si el gabinete no la trae).
7. **Guía**: actualizar `docs/GUIA_INTEGRACION.md` (lugares, `cantidad`, `critica`).

**Cómo saber que quedó bien.** Tests de cada regla con productos sintéticos (como `tests/test_compatibilidad.py`) y con el fixture real (`tests/datos/muestra_amn.json`); la suite completa en verde; y una prueba de punta a punta: con `AMN_CATALOGO_DB=datos/catalogo_real.sqlite`, armar una PC real y ver que el reporte dé «compatible» sin reglas «sin datos» críticas.

## Otros pendientes (no son de esta tarea; preguntame antes de encararlos)

- `rag/docs/`: cinco de los siete documentos siguen en plantilla. La tabla `tabla_cpu_gpu_por_gama.md` está vacía, así que la gama de todo producto es «sin datos» y `ajustar_presupuesto` no reemplaza CPU ni GPU. `gamas.md` define cuatro gamas (con premium) pero el código solo conoce baja, media y alta (`mcp_tienda/armado/gamas.py`).
- El RAG no está indexado: falta el modelo de embeddings (`ollama pull bge-m3`) y después `uv run python -m rag.ingest`.
- `CLAUDE.md` y `PLAN.md` todavía describen la interfaz de Streamlit como resultado final.
- El modelo local `qwen3:4b` razona aunque se le pida que no (un turno simple tarda más de 3 minutos): probar una variante sin razonamiento.
- Falta probar un turno real desde la página de prueba después del arreglo que separa el razonamiento.

## Datos del entorno

- No hay `python` en el PATH: usar `uv run --no-sync python ...`.
- Windows bloquea `uvicorn.exe`: levantar el servicio con `uv run python -m uvicorn servicio:app --port 8000`.
- Node.js está en `C:\Program Files\nodejs` (instalado el 12/11/2026).
- La sesión de la tienda está en `.env` como `AMN_API_TOKEN` (valor de la cookie de sesión). Vence: si la carga del catálogo falla por precios, hay que copiarla de nuevo. No mostrarla en pantalla.
