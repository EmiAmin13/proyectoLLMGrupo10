"""Operaciones sobre la configuración de PC.

Las usan dos caminos distintos, y por eso viven acá y no dentro de una tool:
- tools.py: cuando el usuario lo pide por chat («cambiá la placa de video»), la tool llama a estas
  funciones y guarda el resultado en el estado con Command(update={"configuracion": ...});
- app.py: cuando el usuario hace clic en «Cambiar», la interfaz llama a las mismas funciones y
  guarda el resultado con update_state.
Así un clic y un mensaje terminan en la misma operación.

La configuración es un diccionario (se guarda en el estado del agente y lo persiste el checkpointer):

    {"version": 3, "ultimos_cambios": ["gpu"],
     "presupuesto": 1200000, "perfil_uso": "juegos 1080p",
     "componentes": {"cpu": {...producto completo...}, "gpu": {...}},
     "reporte": {"estado_general": "compatible", "resultados": [...]},   # None = sin verificar
     "total": 1013000.0}

Acá no se calcula nada «a ojo»: los productos, la compatibilidad y el total se le piden siempre al
servidor MCP de la tienda. El modelo solo aporta el lugar y el código del producto.
"""

from mcp_tienda.armado.gamas import COMPONENTES_CON_GAMA
from mcp_tienda.cliente import ClienteTienda
from mcp_tienda.modelos import SLOTS, SLOTS_OBLIGATORIOS

TOPE_ITERACIONES = 8

# Al abaratar, estas piezas no pueden perder capacidad (las CPU y GPU no pueden cambiar de gama).
ATRIBUTOS_A_MANTENER = {
    "ram": {"tipo": "tipo", "capacidad_gb": "capacidad_gb__min"},
    "almacenamiento": {"tipo": "tipo", "capacidad_gb": "capacidad_gb__min"},
}


class ErrorArmado(ValueError):
    """La operación no se pudo hacer; el mensaje se le devuelve al modelo o se muestra en la interfaz."""


# --- Estado -----------------------------------------------------------------------

def nueva(presupuesto: float | None = None, perfil_uso: str | None = None) -> dict:
    return {"version": 1, "ultimos_cambios": ["presupuesto", "perfil_uso"], "presupuesto": presupuesto,
            "perfil_uso": perfil_uso, "componentes": {}, "reporte": None, "total": 0.0}


def _avanzar(anterior: dict | None, nueva_config: dict, cambios: list[str]) -> dict:
    """Marca `nueva_config` como la versión siguiente a `anterior` y anota qué cambió."""
    return {**nueva_config, "version": (anterior or {}).get("version", 0) + 1, "ultimos_cambios": cambios}


def fusionar(actual: dict | None, propuesta: dict) -> dict:
    """Reducer del estado: decide qué queda cuando llega una configuración nueva.

    Caso normal (una operación después de otra): la propuesta es la versión siguiente → reemplaza.

    Caso «varias a la vez»: el modelo pidió agregar dos piezas en el mismo mensaje. Las dos tools
    partieron de la misma configuración, así que la segunda propuesta no conoce el cambio de la
    primera. En vez de perderlo, se aplican solo los cambios de la segunda sobre lo que ya hay.
    La compatibilidad queda «sin verificar» (reporte None) hasta la próxima verificación.
    """
    if not actual or propuesta.get("version", 0) == actual.get("version", 0) + 1:
        return propuesta
    componentes = dict(actual.get("componentes", {}))
    fusionada = dict(actual)
    for cambio in propuesta.get("ultimos_cambios", []):
        if cambio in ("presupuesto", "perfil_uso"):
            fusionada[cambio] = propuesta.get(cambio)
        elif cambio in propuesta.get("componentes", {}):
            componentes[cambio] = propuesta["componentes"][cambio]
        else:
            componentes.pop(cambio, None)
    fusionada.update(
        componentes=componentes,
        reporte=None,
        total=round(sum(p["precio"] for p in componentes.values()), 2),
        version=actual.get("version", 0) + 1,
        ultimos_cambios=sorted({*actual.get("ultimos_cambios", []), *propuesta.get("ultimos_cambios", [])}),
    )
    return fusionada


def codigos(config: dict) -> dict[str, str]:
    return {slot: producto["codigo"] for slot, producto in config.get("componentes", {}).items()}


# --- Operaciones ------------------------------------------------------------------

def verificar(config: dict, cliente: ClienteTienda) -> dict:
    """Copia de la configuración con productos frescos, reporte de compatibilidad y total del servidor."""
    elegidos = codigos(config)
    if not elegidos:
        return {**config, "componentes": {}, "reporte": None, "total": 0.0}
    reporte, datos = cliente.llamar_json("verificar_compatibilidad", **elegidos)
    if "error" in reporte:
        raise ErrorArmado(reporte["error"])
    return {
        **config,
        "componentes": datos["componentes"],   # precio y stock recién leídos del catálogo
        "reporte": {"estado_general": reporte["estado_general"], "resultados": reporte["resultados"]},
        "total": reporte["total"],
    }


def asegurar_verificada(config: dict, cliente: ClienteTienda) -> dict:
    """Si la configuración quedó sin verificar (ver `fusionar`), la verifica y avanza la versión."""
    if config.get("componentes") and config.get("reporte") is None:
        return _avanzar(config, verificar(config, cliente), [])
    return config


def poner_componente(config: dict | None, lugar: str, codigo: str, cliente: ClienteTienda) -> dict:
    """Agrega o reemplaza la pieza de un lugar. Devuelve la configuración nueva, ya verificada."""
    config = config or nueva()
    if lugar not in SLOTS:
        raise ErrorArmado(f"'{lugar}' no es un lugar del armado. Lugares: {', '.join(SLOTS)}")
    respuesta, datos = cliente.llamar_json("obtener_producto", codigo=codigo)
    if "error" in respuesta:
        raise ErrorArmado(respuesta["error"])
    producto = datos["producto"]
    if producto["categoria"] != lugar:
        raise ErrorArmado(f"El producto {codigo} es de categoría '{producto['categoria']}' "
                          f"y no puede ir en el lugar '{lugar}'")
    borrador = {**config, "componentes": {**config.get("componentes", {}), lugar: producto}}
    return _avanzar(config, verificar(borrador, cliente), [lugar])


def quitar_componente(config: dict, lugar: str, cliente: ClienteTienda) -> dict:
    componentes = {s: p for s, p in config.get("componentes", {}).items() if s != lugar}
    return _avanzar(config, verificar({**config, "componentes": componentes}, cliente), [lugar])


def alternativas(config: dict, lugar: str, cliente: ClienteTienda, limite: int = 6) -> list[dict]:
    """Productos que pueden ir en `lugar` y son compatibles con el resto (lo usa el botón «Cambiar»)."""
    _, datos = cliente.llamar_json("buscar_productos", categoria=lugar, compatible_con=codigos(config) or None,
                                   limite=limite + 1)
    actual = config.get("componentes", {}).get(lugar, {}).get("codigo")
    return [p for p in (datos or {}).get("productos", []) if p["codigo"] != actual][:limite]


def _incumplidas(config: dict) -> set[str]:
    resultados = (config.get("reporte") or {}).get("resultados", [])
    return {r["regla"] for r in resultados if r["estado"] == "no_cumple"}


def _resumen_producto(producto: dict) -> dict:
    return {"codigo": producto["codigo"], "nombre": producto["nombre"], "precio": producto["precio"]}


def ajustar_presupuesto(config: dict, cliente: ClienteTienda, tope: int = TOPE_ITERACIONES) -> tuple[dict, dict]:
    """Abarata la configuración hasta entrar en el presupuesto. Devuelve (configuración, informe).

    En cada vuelta cambia UNA pieza por otra más barata que:
    - sea compatible con el resto (lo filtra el servidor),
    - sea de la misma gama si es CPU o GPU, y no pierda capacidad si es RAM o disco.
    Si un solo cambio alcanza, elige el que menos resigna; si no, el que más ahorra, y sigue.
    Corta al llegar al presupuesto, al quedarse sin reemplazos o al llegar al tope de vueltas.
    """
    presupuesto = config.get("presupuesto")
    if presupuesto is None:
        raise ErrorArmado("La configuración no tiene presupuesto: indicalo con iniciar_configuracion")
    actual = verificar(config, cliente)
    cambios: list[dict] = []
    sin_gama: set[str] = set()
    descartados: set[tuple[str, str]] = set()
    vueltas = 0
    motivo = None

    while actual["total"] > presupuesto:
        if vueltas >= tope:
            motivo = f"se llegó al tope de {tope} vueltas"
            break
        vueltas += 1
        exceso = actual["total"] - presupuesto
        opciones = []
        for lugar, producto in actual["componentes"].items():
            gama = None
            if lugar in COMPONENTES_CON_GAMA:
                gama = producto.get("gama")
                if gama is None:
                    sin_gama.add(lugar)   # sin datos de gama no se reemplaza: no se puede asegurar «misma gama»
                    continue
            mantener = {filtro: producto["atributos"][atributo]
                        for atributo, filtro in ATRIBUTOS_A_MANTENER.get(lugar, {}).items()
                        if producto["atributos"].get(atributo) is not None}
            respuesta, datos = cliente.llamar_json(
                "buscar_productos", categoria=lugar, compatible_con=codigos(actual), gama=gama,
                atributos=mantener or None, precio_max=producto["precio"] - 0.01, limite=20)
            if "error" in respuesta:
                continue
            opciones += [(producto["precio"] - candidato["precio"], lugar, candidato)
                         for candidato in datos["productos"] if (lugar, candidato["codigo"]) not in descartados]
        if not opciones:
            motivo = "no quedan reemplazos más baratos de la misma gama y compatibles"
            break
        alcanzan = [o for o in opciones if o[0] >= exceso]
        ahorro, lugar, candidato = (min(alcanzan, key=lambda o: o[0]) if alcanzan
                                    else max(opciones, key=lambda o: o[0]))
        borrador = verificar({**actual, "componentes": {**actual["componentes"], lugar: candidato}}, cliente)
        if _incumplidas(borrador) - _incumplidas(actual):
            descartados.add((lugar, candidato["codigo"]))   # no debería pasar; por las dudas, no se acepta
            continue
        cambios.append({"lugar": lugar, "antes": _resumen_producto(actual["componentes"][lugar]),
                        "despues": _resumen_producto(candidato), "ahorro": ahorro})
        actual = borrador

    dentro = actual["total"] <= presupuesto
    informe = {"dentro_del_presupuesto": dentro, "presupuesto": presupuesto, "total": actual["total"],
               "vueltas": vueltas, "tope": tope, "cambios": cambios}
    if not dentro:
        informe["falta_ahorrar"] = round(actual["total"] - presupuesto, 2)
        informe["motivo"] = motivo
    if sin_gama:
        informe["sin_datos_de_gama"] = sorted(sin_gama)
        informe["nota"] = (f"No se reemplazaron {', '.join(sorted(sin_gama))}: no están en la tabla de gamas "
                           "y no se puede asegurar que el reemplazo sea de la misma gama.")
    return _avanzar(config, actual, [c["lugar"] for c in cambios]), informe


# --- Lo que lee el modelo -----------------------------------------------------------

def resumen(config: dict) -> dict:
    """Versión corta de la configuración para devolverle al modelo (los datos completos van a la interfaz)."""
    componentes = {}
    for lugar, producto in config.get("componentes", {}).items():
        componentes[lugar] = {**_resumen_producto(producto), "stock": producto["stock"]}
        if lugar in COMPONENTES_CON_GAMA:
            componentes[lugar]["gama"] = producto.get("gama") or "sin datos"
    reporte = config.get("reporte")
    datos = {
        "presupuesto": config.get("presupuesto"),
        "perfil_uso": config.get("perfil_uso"),
        "componentes": componentes,
        "faltan": [s for s in SLOTS_OBLIGATORIOS if s not in componentes],
        "sin_stock": [s for s, c in componentes.items() if c["stock"] <= 0],
        "total": config.get("total", 0.0),
        "compatibilidad": reporte["estado_general"] if reporte else "sin_verificar",
        "reglas_a_revisar": [r for r in (reporte or {}).get("resultados", []) if r["estado"] != "cumple"],
    }
    if config.get("presupuesto") is not None:
        datos["dentro_del_presupuesto"] = datos["total"] <= config["presupuesto"]
        if not datos["dentro_del_presupuesto"]:
            datos["excedente"] = round(datos["total"] - config["presupuesto"], 2)
    return datos
