---
description: Procedimiento para elegir y comprar las piezas de una PC compatible dentro de un presupuesto, ajustarla y cambiarle piezas, usando las tools de armado. No es un tutorial de ensamblado físico (la tienda entrega la PC armada).
---
# Skill: armado de PC

## Regla de oro
Vos elegís cómo orientar al cliente; el flujo guiado (`siguiente_paso_armado`), la compatibilidad, los precios, el stock y el total los calcula el código de la tienda. No hagas cuentas ni asegures que algo es compatible por tu cuenta.

## Antes de empezar
El código conduce la entrevista con `siguiente_pregunta_armado`: pregunta uso, pantalla, multitarea, archivos y mejora (salteando lo que el usuario ya dijo en su mensaje). Cuando termina la entrevista y ya hay presupuesto válido (validado con `validar_presupuesto` o extraído del pedido), el armado guiado arranca solo.
Con el perfil completo no preguntes la marca (Intel o AMD): el paso de procesador ya ofrece ambas marcas (salvo que el usuario haya pedido una explícitamente) y después puede ajustar todo con el botón **Cambiar**.

Si el usuario nombra un juego o un programa, buscá primero sus requisitos con `buscar_especificaciones_web` antes de empezar la entrevista. Sus modelos exactos quedan guardados para priorizarlos durante el armado guiado.

## Procedimiento (armado guiado por código)
1. El código llama a `iniciar_configuracion` y luego recorre pieza por pieza con `siguiente_paso_armado` en orden fijo:
   1. **cpu** (3–4 opciones, incluyendo Intel y AMD si no eligió marca)
   2. **motherboard**
   3. **ram** (calculando cantidad automática para cubrir la RAM del perfil)
   4. **almacenamiento**, y **almacenamiento_extra** si el perfil pide segundo disco
   5. **gpu** (si el perfil la pide o la CPU elegida no tiene video integrado)
   6. **gabinete**, **fuente** (salvo si el gabinete incluye fuente) y **cooler** (si la CPU no trae): en piezas secundarias se muestra 1 propuesta (aceptar o «Ver otras opciones»).
2. **Tu rol durante el armado guiado:** no recorras las piezas por tu cuenta llamando a `buscar_pieza_armado` ni a `agregar_o_reemplazar_componente`. Si el usuario pregunta una duda sobre las opciones mostradas, consultá `consultar_caracteristicas` u `obtener_producto`, respondé breve y claro sin inventar datos, e invitalo a elegir un botón (o pedir algo «más barata», «más potente» o «ver otras»).
3. **Al completar todas las piezas:** resumí el total, el presupuesto, el estado de compatibilidad y cualquier aviso de «sin datos». Recordale que puede tocar **Cambiar** en cualquier tarjeta o **Confirmar pedido** para generar el presupuesto en PDF.

## Si una pieza da sin candidatos o sin datos
- Si falta un dato en el catálogo, las reglas devuelven «sin datos» y no afirman compatibilidad: explicalo al usuario.
- Si un paso se queda sin candidatos compatibles, compartí el motivo y la sugerencia devuelta (por ejemplo, cambiar de procesador o ampliar presupuesto), sin inventar códigos.

## Cambios posteriores por chat («cambiá la placa de video por una más potente»)
1. Si la tarea tiene varios cambios pedidos a la vez, podés registrarla con `write_todos`.
2. `obtener_configuracion` para ver el armado actual.
3. `buscar_productos` (o `buscar_pieza_armado`) para ese lugar con `compatible_con` igual al resto de las piezas (y `precio_min` mayor al de la pieza actual si piden algo más potente).
4. `agregar_o_reemplazar_componente` en ese lugar. **No vuelvas a armar todo**: se cambia solo esa pieza.
5. Contá cómo quedó: total nuevo, compatibilidad y si sigue dentro del presupuesto. Si se pasa del presupuesto, podés usar `ajustar_presupuesto`.

## Al responder
- Mostrá el total y el presupuesto tal como los devuelven las tools.
- Nunca confirmes el pedido: eso lo hace el usuario con el botón **Confirmar pedido**.
