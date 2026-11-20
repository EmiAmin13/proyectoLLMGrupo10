"""Selección determinista de piezas por presupuesto para el armado guiado (paso 16).

En el flujo guiado el código decide el orden de los lugares, calcula cuánto destinar a cada pieza
con el reparto del presupuesto y propone 3–4 opciones compatibles (1 en piezas secundarias como
gabinete, fuente o cooler) sin usar la gama como filtro duro: la gama solo ordena prioridades.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import armado
from mcp_tienda.armado.entrevista import UNIDADES_MAX_RAM, cantidad_de_ram, filtros_del_perfil
from mcp_tienda.armado.gamas import GAMAS, buscar_fila, clasificar_gama
from mcp_tienda.cliente import ClienteTienda
from mcp_tienda.config import RAIZ
from mcp_tienda.modelos import categoria_de_lugar

REPARTO_DOC = RAIZ / "rag" / "docs" / "reparto_presupuesto.md"

ORDEN_PASOS: tuple[str, ...] = (
    "cpu",
    "motherboard",
    "ram",
    "almacenamiento",
    "almacenamiento_extra",
    "gpu",
    "gabinete",
    "fuente",
    "cooler",
)

LUGARES_SECUNDARIOS: frozenset[str] = frozenset({"gabinete", "fuente", "cooler"})

NOMBRES_PASO: dict[str, str] = {
    "cpu": "procesador",
    "motherboard": "placa madre",
    "ram": "memoria RAM",
    "almacenamiento": "disco principal",
    "almacenamiento_extra": "segundo disco",
    "gpu": "placa de video",
    "gabinete": "gabinete",
    "fuente": "fuente",
    "cooler": "cooler",
}

# Reparto mediano típico tomado de rag/docs/reparto_presupuesto.md (respaldo si falta el archivo).
REPARTO_POR_DEFECTO: dict[str, dict[str, float]] = {
    "baja": {
        "cpu": 14.0, "motherboard": 16.0, "ram": 26.0, "almacenamiento": 21.0,
        "almacenamiento_extra": 0.0, "gpu": 0.0, "gabinete": 8.0, "fuente": 9.0, "cooler": 0.0,
    },
    "media": {
        "cpu": 13.0, "motherboard": 7.0, "ram": 23.0, "almacenamiento": 21.0,
        "almacenamiento_extra": 0.0, "gpu": 26.0, "gabinete": 4.0, "fuente": 4.0, "cooler": 0.0,
    },
    "alta": {
        "cpu": 14.0, "motherboard": 4.0, "ram": 23.0, "almacenamiento": 14.0,
        "almacenamiento_extra": 6.0, "gpu": 25.0, "gabinete": 3.0, "fuente": 3.0, "cooler": 2.0,
    },
    "premium": {
        "cpu": 15.0, "motherboard": 5.0, "ram": 30.0, "almacenamiento": 12.0,
        "almacenamiento_extra": 4.0, "gpu": 23.0, "gabinete": 3.0, "fuente": 3.0, "cooler": 2.0,
    },
}

# Cuando una pieza es necesaria aunque su gama diga 0 % (p. ej. una CPU sin video integrado en oficina).
PESO_MINIMO: dict[str, float] = {
    "cpu": 14.0,
    "motherboard": 7.0,
    "ram": 20.0,
    "almacenamiento": 14.0,
    "almacenamiento_extra": 8.0,
    "gpu": 20.0,
    "gabinete": 4.0,
    "fuente": 5.0,
    "cooler": 4.0,
}

_MAPA_COMPONENTE_REPARTO: tuple[tuple[str, str], ...] = (
    ("disco secundario", "almacenamiento_extra"),
    ("disco", "almacenamiento"),
    ("placa de video", "gpu"),
    ("memoria ram", "ram"),
    ("procesador", "cpu"),
    ("placa madre", "motherboard"),
    ("fuente", "fuente"),
    ("gabinete", "gabinete"),
    ("cooler", "cooler"),
)


@lru_cache(maxsize=4)
def _leer_reparto_archivo(ruta: str, _modificado: float) -> dict[str, dict[str, float]]:
    tabla = {g: dict(vals) for g, vals in REPARTO_POR_DEFECTO.items()}
    gama_actual: str | None = None
    for linea in Path(ruta).read_text(encoding="utf-8").splitlines():
        if m := re.match(r"^##\s+Reparto del presupuesto en gama\s+(\w+)", linea.strip(), re.IGNORECASE):
            candidata = m.group(1).lower()
            gama_actual = candidata if candidata in GAMAS else None
            continue
        if gama_actual is None or not linea.startswith("- "):
            continue
        m_linea = re.match(r"^-\s*Gama\s+\w+,\s*([^:]+):\s*(\d+(?:[.,]\d+)?)\s*%", linea, re.IGNORECASE)
        if not m_linea:
            continue
        etiqueta = m_linea.group(1).lower()
        porcentaje = float(m_linea.group(2).replace(",", "."))
        for prefijo, lugar in _MAPA_COMPONENTE_REPARTO:
            if etiqueta.startswith(prefijo):
                tabla[gama_actual][lugar] = porcentaje
                break
    return tabla


def leer_reparto(ruta: Path | None = None) -> dict[str, dict[str, float]]:
    """Porcentajes por gama y lugar leídos de `rag/docs/reparto_presupuesto.md`."""
    ruta = ruta or REPARTO_DOC
    if not ruta.exists():
        return {g: dict(vals) for g, vals in REPARTO_POR_DEFECTO.items()}
    return _leer_reparto_archivo(str(ruta), ruta.stat().st_mtime)


def _gama_por_presupuesto(presupuesto_total: float | None) -> str:
    if presupuesto_total is None:
        return "media"
    if presupuesto_total < 1_600_000:
        return "baja"
    if presupuesto_total < 3_800_000:
        return "media"
    if presupuesto_total < 7_200_000:
        return "alta"
    return "premium"


# Piezas que el usuario puede decir que no quiere sin que el armado quede incompleto.
LUGARES_OPCIONALES = {"almacenamiento_extra"}


def lugares_del_armado(config: dict | None, perfil: dict | None) -> list[str]:
    """Lugares que corresponde completar en el armado guiado, en orden fijo."""
    componentes = (config or {}).get("componentes") or {}
    cpu_attr = (componentes.get("cpu") or {}).get("atributos") or {}
    gab_attr = (componentes.get("gabinete") or {}).get("atributos") or {}
    omitidos = set((config or {}).get("omitidos") or [])
    lugares: list[str] = []
    for lugar in ORDEN_PASOS:
        if lugar in omitidos:   # el usuario dijo que no la quiere (por ejemplo, «sin segundo disco»)
            continue
        if lugar == "almacenamiento_extra" and not (perfil and perfil.get("segundo_disco")):
            continue
        if lugar == "gpu" and not ((perfil and perfil.get("gpu")) or cpu_attr.get("video_integrado") == "no"):
            continue
        if lugar == "fuente" and gab_attr.get("incluye_fuente") == "si":
            continue
        if lugar == "cooler" and cpu_attr.get("incluye_cooler") != "no":
            continue
        lugares.append(lugar)
    return lugares


def siguiente_lugar_faltante(config: dict | None, perfil: dict | None) -> str | None:
    """Primer lugar del orden guiado que falta elegir (o RAM si quedó por debajo del perfil)."""
    componentes = (config or {}).get("componentes") or {}
    cantidades = (config or {}).get("cantidades") or {}
    ram_min = (perfil or {}).get("ram_gb")
    for lugar in lugares_del_armado(config, perfil):
        if lugar not in componentes:
            return lugar
        if lugar == "ram" and ram_min:
            cap = (componentes["ram"].get("atributos") or {}).get("capacidad_gb")
            if cap is None or cap * cantidades.get("ram", 1) < ram_min:
                return "ram"
    return None


def _componentes_y_cantidades(ya_elegido: dict | None) -> tuple[dict[str, dict], dict[str, int]]:
    if not ya_elegido:
        return {}, {}
    if "componentes" in ya_elegido:
        return dict(ya_elegido.get("componentes") or {}), dict(ya_elegido.get("cantidades") or {})
    return dict(ya_elegido), {}


def _costo_entrada(entrada, cantidad: int = 1) -> float:
    if isinstance(entrada, (int, float)):
        return float(entrada) * cantidad
    if isinstance(entrada, dict):
        return float(entrada.get("precio") or 0.0) * cantidad
    return 0.0


def presupuesto_de_la_pieza(
    lugar: str,
    presupuesto_total: float | None,
    ya_elegido: dict | None = None,
    perfil: dict | None = None,
    gama: str | None = None,
    ajuste_precio: str = "normal",
    ruta_reparto: Path | None = None,
) -> dict:
    """Calcula `{objetivo, tope, restante, gastado}` para `lugar` recalculando con lo ya elegido."""
    componentes, cantidades = _componentes_y_cantidades(ya_elegido)
    gastado = sum(
        _costo_entrada(prod, cantidades.get(slot, 1))
        for slot, prod in componentes.items()
        if slot != lugar
    )
    if presupuesto_total is None:
        return {"objetivo": None, "tope": None, "restante": None, "gastado": round(gastado, 2)}

    restante = max(0.0, float(presupuesto_total) - gastado)
    gama_uso = gama or (perfil or {}).get("gama") or _gama_por_presupuesto(presupuesto_total)
    if gama_uso not in GAMAS:
        gama_uso = "media"
    pesos_gama = leer_reparto(ruta_reparto).get(gama_uso, REPARTO_POR_DEFECTO["media"])

    config_ref = ya_elegido if (ya_elegido and "componentes" in ya_elegido) else {"componentes": componentes, "cantidades": cantidades}
    pendientes = [s for s in lugares_del_armado(config_ref, perfil) if s not in componentes or s == lugar]
    if lugar not in pendientes:
        pendientes.append(lugar)

    pesos_pendientes = {s: (pesos_gama.get(s) or PESO_MINIMO.get(s, 5.0)) for s in pendientes}
    suma_pesos = sum(pesos_pendientes.values()) or 100.0
    objetivo = restante * (pesos_pendientes[lugar] / suma_pesos)

    multiplicadores = {
        "normal": (1.0, 1.35),
        "mas_barata": (0.65, 1.15),
        "mas_potente": (1.35, 1.65),
    }
    mult_obj, margen_tope = multiplicadores.get(ajuste_precio, (1.0, 1.35))
    objetivo = min(restante, objetivo * mult_obj)
    otras_pendientes = [s for s in pendientes if s != lugar]
    if otras_pendientes:
        tope = min(restante * 0.90, max(objetivo * margen_tope, objetivo))
    else:
        tope = restante
    return {
        "objetivo": round(objetivo, 2),
        "tope": round(tope, 2),
        "restante": round(restante, 2),
        "gastado": round(gastado, 2),
    }


def _marca_cpu(producto: dict) -> str | None:
    marca = (producto.get("marca") or "").strip().lower()
    nombre = (producto.get("nombre") or "").lower()
    if marca == "intel" or re.search(r"\b(intel|core|celeron|pentium|ultra)\b", nombre):
        return "Intel"
    if marca == "amd" or re.search(r"\b(amd|ryzen|athlon)\b", nombre):
        return "AMD"
    return None


def _distancia_gama(gama_producto: str | None, gama_objetivo: str | None) -> float:
    if not gama_objetivo or gama_objetivo not in GAMAS:
        return 0.0
    if gama_producto not in GAMAS:
        return 1.5
    return float(abs(GAMAS.index(gama_producto) - GAMAS.index(gama_objetivo)))


def _puntaje_producto(producto: dict, lugar: str) -> float:
    if lugar in ("cpu", "gpu"):
        fila = buscar_fila(producto.get("nombre", ""), lugar)
        if fila and fila.get("puntaje") is not None:
            return float(fila["puntaje"])
    attr = producto.get("atributos") or {}
    if lugar == "ram":
        return float(attr.get("capacidad_gb") or 0) * float(producto.get("cantidad_sugerida") or 1)
    if lugar in ("almacenamiento", "almacenamiento_extra"):
        return float(attr.get("capacidad_gb") or 0)
    if lugar == "fuente":
        return float(attr.get("potencia_w") or 0)
    return float(producto.get("precio") or 0)


def _costo_producto(producto: dict, lugar: str) -> float:
    cantidad = int(producto.get("cantidad_sugerida") or 1) if lugar == "ram" else 1
    return float(producto.get("precio") or 0.0) * cantidad


def _llamar_busqueda(
    cliente: ClienteTienda,
    lugar: str,
    config: dict,
    *,
    precio_min: float | None = None,
    precio_max: float | None = None,
    marca: str | None = None,
    atributos: dict | None = None,
    limite: int = 20,
) -> tuple[dict, list[dict]]:
    respuesta, datos = cliente.llamar_json(
        "buscar_productos",
        categoria=categoria_de_lugar(lugar),
        precio_min=precio_min,
        precio_max=precio_max,
        marca=marca,
        atributos=atributos or None,
        compatible_con=armado.codigos(config) or None,
        para_lugar=lugar,
        cantidades=armado.cantidades(config) or None,
        solo_con_stock=True,
        limite=min(max(limite, 1), 20),
    )
    if "error" in respuesta:
        return respuesta, []
    return respuesta, list((datos or {}).get("productos") or [])


def _filtrar_y_completar_ram(productos: list[dict], perfil: dict | None, config: dict) -> list[dict]:
    if not perfil:
        return productos
    ranuras_placa = (
        ((config.get("componentes") or {}).get("motherboard") or {})
        .get("atributos", {})
        .get("ranuras_ram")
    )
    validos: list[dict] = []
    for prod in productos:
        attr = prod.get("atributos") or {}
        sugerida = cantidad_de_ram(perfil, attr.get("capacidad_gb"))
        if sugerida is None:
            continue
        modulos = attr.get("modulos") or 1
        if ranuras_placa is not None and modulos * sugerida > ranuras_placa:
            continue
        validos.append({**prod, "cantidad_sugerida": sugerida})
    return validos


def _productos_requisito(
    lugar: str,
    requisitos: dict | None,
    config: dict,
    cliente: ClienteTienda,
) -> list[dict]:
    if lugar not in ("cpu", "gpu") or not requisitos:
        return []
    codigos_req = list(requisitos.get("codigos_en_tienda") or [])
    if not codigos_req:
        return []
    encontrados: list[dict] = []
    codigos_armado = armado.codigos(config)
    cantidades_armado = armado.cantidades(config)
    cat_esperada = categoria_de_lugar(lugar)
    for codigo in codigos_req:
        resp, datos = cliente.llamar_json("obtener_producto", codigo=codigo)
        if "error" in resp:
            continue
        prod = (datos or {}).get("producto")
        if not prod or prod.get("categoria") != cat_esperada or (prod.get("stock") or 0) <= 0:
            continue
        if codigos_armado:
            prueba = {**codigos_armado, lugar: prod["codigo"]}
            rep, _ = cliente.llamar_json("verificar_compatibilidad", **prueba, cantidades=cantidades_armado or None)
            if "error" in rep or any(r.get("estado") == "no_cumple" for r in rep.get("resultados", [])):
                continue
        encontrados.append({**prod, "_es_requisito": True})
    return encontrados


def _combinar_sin_duplicados(*listas: list[dict]) -> list[dict]:
    por_codigo: dict[str, dict] = {}
    for lista in listas:
        for p in lista:
            codigo = p["codigo"]
            if codigo not in por_codigo:
                por_codigo[codigo] = p
            elif p.get("_es_requisito"):
                por_codigo[codigo] = {**por_codigo[codigo], "_es_requisito": True}
    return list(por_codigo.values())


def _tiene_dato_critico_faltante(producto: dict, lugar: str) -> bool:
    """True si al candidato le falta algún dato crítico para confirmar el armado."""
    if any(
        "sin datos" in nota and "largo de la gpu" not in nota.lower() and "conectores" not in nota.lower()
        for nota in (producto.get("notas_compatibilidad") or [])
    ):
        return True
    attr = producto.get("atributos") or {}
    if lugar == "cpu":
        return (
            attr.get("socket") is None
            or attr.get("video_integrado") is None
            or (attr.get("consumo_max_w") is None and attr.get("tdp_w") is None)
        )
    if lugar == "motherboard":
        return any(attr.get(k) is None for k in ("socket", "tipo_ram", "formato", "ranuras_ram"))
    if lugar == "ram":
        return any(attr.get(k) is None for k in ("tipo", "formato_modulo", "capacidad_gb", "modulos"))
    if lugar in ("almacenamiento", "almacenamiento_extra"):
        return attr.get("conexion") is None or attr.get("tipo") == "M.2 SATA"
    if lugar == "gpu":
        return attr.get("fuente_recomendada_w") is None and attr.get("consumo_w") is None
    if lugar == "fuente":
        return attr.get("potencia_w") is None
    if lugar == "gabinete":
        return attr.get("formatos_admitidos") is None
    if lugar == "cooler":
        return attr.get("sockets") is None or attr.get("potencia_enfriamiento_w") is None
    return False


TIPOS_DE_DISCO = {
    "m2": {"NVMe", "M.2 SATA"},
    "nvme": {"NVMe"},
    "ssd": {"NVMe", "SSD SATA", "M.2 SATA"},
    "hdd": {"HDD"},
}
NOMBRES_TIPO_DISCO = {"m2": "M.2", "nvme": "M.2 NVMe", "ssd": "SSD", "hdd": "disco rígido (HDD)"}


def _filtrar_tipo_disco(pool: list[dict], lugar: str, preferencia: str | None, cliente: ClienteTienda,
                        config: dict, atributos: dict) -> tuple[list[dict], str | None]:
    """Deja los discos del tipo pedido. Sin pedido, el disco principal descarta los HDD (si queda algo)."""
    def tipo(p: dict) -> str | None:
        return (p.get("atributos") or {}).get("tipo")

    if preferencia in TIPOS_DE_DISCO:
        validos = TIPOS_DE_DISCO[preferencia]
        elegidos = [p for p in pool if tipo(p) in validos]
        if not elegidos:
            # Los del tipo pedido pueden haber quedado fuera de la ventana de precio: se busca sin tope.
            _, todos = _llamar_busqueda(cliente, lugar, config, atributos=atributos or None)
            elegidos = [p for p in todos if tipo(p) in validos]
        if elegidos:
            return elegidos, None
        return pool, f"No hay discos {NOMBRES_TIPO_DISCO[preferencia]} compatibles con stock: te muestro otros."
    if lugar == "almacenamiento":
        sin_hdd = [p for p in pool if tipo(p) != "HDD"]
        if sin_hdd:
            return sin_hdd, None
    return pool, None


def candidatos_para_paso(
    lugar: str,
    config: dict,
    perfil: dict | None,
    requisitos: dict | None,
    cliente: ClienteTienda,
    *,
    cantidad_opciones: int = 4,
    preferencia_marca: str | None = None,
    ajuste_precio: str = "normal",
    excluir_codigos: set[str] | None = None,
    preferencia_tipo: str | None = None,
) -> dict:
    """Devuelve 3–4 candidatos compatibles y variados según presupuesto, requisitos y perfil (sin gama dura).

    En discos, `preferencia_tipo` («m2», «nvme», «ssd» o «hdd») filtra por tipo; el disco principal
    nunca es un disco rígido (HDD) salvo que el usuario lo pida o no haya otra cosa (gamas.md).
    """
    config = config or armado.nueva()
    presupuesto_total = config.get("presupuesto")
    gama_objetivo = (perfil or {}).get("gama")
    presup = presupuesto_de_la_pieza(
        lugar,
        presupuesto_total,
        config,
        perfil=perfil,
        gama=gama_objetivo,
        ajuste_precio=ajuste_precio,
    )
    filtros_perfil = filtros_del_perfil(lugar, perfil) if perfil else {"atributos": {}}
    atributos_perfil = dict(filtros_perfil.get("atributos") or {})
    avisos: list[str] = []
    marca_busqueda = preferencia_marca if lugar == "cpu" else None

    pool_reqs = _productos_requisito(lugar, requisitos, config, cliente)
    objetivo = presup["objetivo"]
    tope = presup["tope"]
    piso = round(objetivo * 0.45) if (objetivo and ajuste_precio != "mas_barata" and lugar != "ram") else None

    ultima_resp: dict = {}
    listas_pool: list[list[dict]] = [pool_reqs]

    # Ventana alrededor del objetivo (evita quedar atrapado en los 20 productos más baratos).
    if piso is not None or tope is not None:
        resp_w, prods_w = _llamar_busqueda(
            cliente, lugar, config, precio_min=piso, precio_max=tope, marca=marca_busqueda, atributos=atributos_perfil
        )
        ultima_resp = resp_w
        listas_pool.append(prods_w)

    # Tramo económico dentro del tope para ofrecer una alternativa más accesible.
    resp_b, prods_b = _llamar_busqueda(
        cliente, lugar, config, precio_max=tope, marca=marca_busqueda, atributos=atributos_perfil
    )
    if not ultima_resp:
        ultima_resp = resp_b
    listas_pool.append(prods_b)

    if lugar == "cpu" and perfil and not perfil.get("gpu"):
        _, prods_igpu = _llamar_busqueda(
            cliente,
            lugar,
            config,
            precio_max=tope,
            marca=marca_busqueda,
            atributos={**atributos_perfil, "video_integrado": "si"},
        )
        listas_pool.append(prods_igpu)

    if lugar == "cpu" and marca_busqueda is None:
        for m in ("Intel", "AMD"):
            _, prods_m = _llamar_busqueda(
                cliente, lugar, config, precio_min=piso, precio_max=tope, marca=m, atributos=atributos_perfil, limite=10
            )
            _, prods_mb = _llamar_busqueda(
                cliente, lugar, config, precio_max=tope, marca=m, atributos=atributos_perfil, limite=10
            )
            listas_pool.extend([prods_m, prods_mb])

    pool = _combinar_sin_duplicados(*listas_pool)
    if lugar == "ram":
        pool = _filtrar_y_completar_ram(pool, perfil, config)

    # Respaldo 1: sin tope de precio (si el tope calculado dejó 0 candidatos).
    if not pool and (tope is not None or piso is not None):
        resp_all, prods_all = _llamar_busqueda(cliente, lugar, config, marca=marca_busqueda, atributos=atributos_perfil)
        ultima_resp = resp_all
        pool = _combinar_sin_duplicados(pool_reqs, prods_all)
        if lugar == "ram":
            pool = _filtrar_y_completar_ram(pool, perfil, config)
        if pool and tope is not None:
            avisos.append(
                f"Ninguna opción de {NOMBRES_PASO[lugar]} entró en el tope sugerido ({_pesos(tope)}): "
                "te muestro las compatibles más accesibles."
            )

    # Respaldo 2: si un filtro suave del perfil dejó vacío el paso (ej. placa escalable), relajarlo con aviso.
    if not pool and atributos_perfil and lugar in ("motherboard", "almacenamiento_extra"):
        resp_suave, prods_suave = _llamar_busqueda(cliente, lugar, config, marca=marca_busqueda, atributos=None)
        ultima_resp = resp_suave
        pool = _combinar_sin_duplicados(pool_reqs, prods_suave)
        if pool:
            avisos.append(f"No había stock cumpliendo todos los extras del perfil para {NOMBRES_PASO[lugar]}; amplié la búsqueda.")

    # Respaldo 3: si la marca preferida no dejó ninguna opción compatible, avisar y buscar sin marca.
    if not pool and marca_busqueda is not None:
        resp_sm, prods_sm = _llamar_busqueda(cliente, lugar, config, precio_max=tope, atributos=atributos_perfil)
        if not prods_sm:
            resp_sm, prods_sm = _llamar_busqueda(cliente, lugar, config, atributos=atributos_perfil)
        ultima_resp = resp_sm
        pool = _combinar_sin_duplicados(pool_reqs, prods_sm)
        if pool:
            avisos.append(f"No había procesadores {marca_busqueda} compatibles con stock en este paso: muestro alternativas.")

    if lugar in ("almacenamiento", "almacenamiento_extra"):
        pool, aviso_tipo = _filtrar_tipo_disco(pool, lugar, preferencia_tipo, cliente, config, atributos_perfil)
        if aviso_tipo:
            avisos.append(aviso_tipo)

    if not pool:
        motivo = ultima_resp.get("motivo") or f"No hay opciones de {NOMBRES_PASO[lugar]} con stock compatibles."
        sugerencia = ultima_resp.get("sugerencia") or "Probá ajustar el presupuesto o cambiar alguna pieza previa."
        return {
            "lugar": lugar,
            "productos": [],
            "presupuesto": presup,
            "avisos": avisos,
            "sin_candidatos": True,
            "motivo": motivo,
            "sugerencia": sugerencia,
        }

    excluir = set(excluir_codigos or ())
    if excluir:
        sin_excluidos = [p for p in pool if p["codigo"] not in excluir]
        if sin_excluidos:
            pool = sin_excluidos
        else:
            avisos.append("No quedan otras opciones distintas para este paso; vuelvo a mostrar las disponibles.")

    if tope is not None:
        limite_potente = max(tope, presup["restante"] or tope)
        en_tope = [p for p in pool if _costo_producto(p, lugar) <= min(limite_potente, tope * 1.15)]
        if en_tope:
            pool_trabajo = en_tope
        else:
            pool_trabajo = sorted(pool, key=lambda p: _costo_producto(p, lugar))[: max(cantidad_opciones, 6)]
            avisos.append(
                f"Las opciones compatibles superan el tope sugerido ({_pesos(tope)}); muestro las más cercanas."
            )
    else:
        pool_trabajo = pool

    # En perfiles sin GPU (oficina/programación), preferir CPU con video integrado cuando hay.
    if lugar == "cpu" and perfil and not perfil.get("gpu"):
        con_igpu = [p for p in pool_trabajo if (p.get("atributos") or {}).get("video_integrado") == "si"]
        if con_igpu:
            pool_trabajo = con_igpu

    # Priorizar opciones confirmables (sin datos críticos faltantes); conservar requisitos aunque falte algún dato.
    confirmables = [p for p in pool_trabajo if p.get("_es_requisito") or not _tiene_dato_critico_faltante(p, lugar)]
    if confirmables:
        pool_trabajo = confirmables

    # Si hay varias opciones dentro del tramo objetivo (piso..tope), evitar rellenar con gamas muy inferiores
    # salvo que el cliente pida explícitamente algo más barato.
    if piso is not None and ajuste_precio == "normal":
        en_tramo = [p for p in pool_trabajo if p.get("_es_requisito") or _costo_producto(p, lugar) >= piso]
        if len(en_tramo) >= 2:
            pool_trabajo = en_tramo

    elegidos = _seleccionar_variedad(pool_trabajo, lugar, objetivo, gama_objetivo, cantidad_opciones, preferencia_marca)
    limpios = [{k: v for k, v in p.items() if k != "_es_requisito"} for p in elegidos]

    if any(p.get("notas_compatibilidad") for p in limpios):
        avisos.append("Algunas opciones tienen atributos sin datos en el catálogo (marcadas como «sin datos»).")

    return {
        "lugar": lugar,
        "productos": limpios,
        "presupuesto": presup,
        "avisos": list(dict.fromkeys(avisos)),
        "sin_candidatos": False,
        "motivo": None,
        "sugerencia": None,
    }


def _seleccionar_variedad(
    pool: list[dict],
    lugar: str,
    objetivo: float | None,
    gama_objetivo: str | None,
    cantidad_opciones: int,
    preferencia_marca: str | None,
) -> list[dict]:
    if len(pool) <= cantidad_opciones:
        return sorted(
            pool,
            key=lambda p: (0 if p.get("_es_requisito") else 1, _costo_producto(p, lugar)),
        )

    usados: set[str] = set()
    elegidos: list[dict] = []

    def _agregar(prod: dict | None) -> None:
        if prod and prod["codigo"] not in usados and len(elegidos) < cantidad_opciones:
            usados.add(prod["codigo"])
            elegidos.append(prod)

    # 1. Pieza pedida explícitamente por los requisitos del juego/programa.
    for p in pool:
        if p.get("_es_requisito"):
            _agregar(p)

    # 2. Equilibrada: más cercana en gama y al objetivo de presupuesto.
    def _clave_equilibrada(p: dict) -> tuple[float, float, float]:
        gama_p = p.get("gama") or (clasificar_gama(p.get("nombre", ""), lugar) if lugar in ("cpu", "gpu") else None)
        dist_gama = _distancia_gama(gama_p, gama_objetivo) if lugar in ("cpu", "gpu") else 0.0
        costo = _costo_producto(p, lugar)
        dist_precio = abs(costo - objetivo) if objetivo is not None else costo
        return (dist_gama, dist_precio, costo)

    restantes_eq = [p for p in sorted(pool, key=_clave_equilibrada) if p["codigo"] not in usados]
    _agregar(restantes_eq[0] if restantes_eq else None)

    # 3. Económica: la más barata compatible.
    barata = min((p for p in pool if p["codigo"] not in usados), key=lambda p: _costo_producto(p, lugar), default=None)
    _agregar(barata)

    # 4. Más potente dentro del tramo válido.
    potente = max(
        (p for p in pool if p["codigo"] not in usados),
        key=lambda p: (_puntaje_producto(p, lugar), -_distancia_gama(p.get("gama"), gama_objetivo), _costo_producto(p, lugar)),
        default=None,
    )
    _agregar(potente)

    # 5. En CPU sin preferencia explícita, asegurar al menos Intel y AMD si ambas existen.
    if lugar == "cpu" and preferencia_marca is None:
        marcas_presentes = {_marca_cpu(p) for p in elegidos} - {None}
        for marca in ("Intel", "AMD"):
            if marca in marcas_presentes:
                continue
            candidatas_marca = [p for p in sorted(pool, key=_clave_equilibrada) if _marca_cpu(p) == marca]
            if not candidatas_marca:
                continue
            mejor_marca = candidatas_marca[0]
            if len(elegidos) < cantidad_opciones:
                _agregar(mejor_marca)
            else:
                # Reemplaza la última opción que no sea requisito del juego y no deje sin la otra marca.
                for idx in range(len(elegidos) - 1, -1, -1):
                    actual = elegidos[idx]
                    if actual.get("_es_requisito"):
                        continue
                    otras = {_marca_cpu(p) for j, p in enumerate(elegidos) if j != idx} - {None}
                    if len(otras) == len(marcas_presentes):
                        usados.discard(actual["codigo"])
                        elegidos[idx] = mejor_marca
                        usados.add(mejor_marca["codigo"])
                        break
            marcas_presentes = {_marca_cpu(p) for p in elegidos} - {None}

    # 6. Completar hasta `cantidad_opciones`.
    for p in sorted(pool, key=_clave_equilibrada):
        if len(elegidos) >= cantidad_opciones:
            break
        _agregar(p)

    return sorted(
        elegidos,
        key=lambda p: (0 if p.get("_es_requisito") else 1, _costo_producto(p, lugar)),
    )


def _pesos(valor: float) -> str:
    return f"$ {int(round(valor)):,}".replace(",", ".")


def _nombre_corto(nombre: str, maximo: int = 44) -> str:
    limpio = " ".join(nombre.split())
    return limpio if len(limpio) <= maximo else limpio[: maximo - 1].rstrip() + "…"


def _dato_clave(producto: dict, lugar: str, cantidad: int = 1) -> str:
    attr = producto.get("atributos") or {}
    partes: list[str] = []
    if lugar == "cpu":
        if attr.get("socket"):
            partes.append(str(attr["socket"]))
        if attr.get("nucleos"):
            partes.append(f"{attr['nucleos']} núcl.")
        elif attr.get("video_integrado") == "si":
            partes.append("con video")
    elif lugar == "motherboard":
        if attr.get("socket"):
            partes.append(str(attr["socket"]))
        if attr.get("tipo_ram"):
            partes.append(str(attr["tipo_ram"]))
    elif lugar == "ram":
        if attr.get("capacidad_gb"):
            total_gb = attr["capacidad_gb"] * cantidad
            partes.append(f"{total_gb} GB" if cantidad > 1 else f"{attr['capacidad_gb']} GB")
        if attr.get("tipo"):
            partes.append(str(attr["tipo"]))
    elif lugar in ("almacenamiento", "almacenamiento_extra"):
        if attr.get("tipo"):
            partes.append(str(attr["tipo"]))
        if attr.get("capacidad_gb"):
            partes.append(f"{attr['capacidad_gb']} GB")
    elif lugar == "gpu":
        if attr.get("vram_gb"):
            partes.append(f"{attr['vram_gb']} GB VRAM")
        elif attr.get("fuente_recomendada_w"):
            partes.append(f"frente {attr['fuente_recomendada_w']} W")
    elif lugar == "fuente":
        if attr.get("potencia_w"):
            partes.append(f"{attr['potencia_w']} W")
        if attr.get("certificacion"):
            partes.append(str(attr["certificacion"]))
    elif lugar == "gabinete":
        if attr.get("formatos_admitidos"):
            partes.append("/".join(attr["formatos_admitidos"][:2]))
        if attr.get("incluye_fuente") == "si":
            partes.append("c/fuente")
    elif lugar == "cooler" and attr.get("potencia_enfriamiento_w"):
        partes.append(f"hasta {attr['potencia_enfriamiento_w']} W")
    return " ".join(partes)


def etiqueta_opcion(producto: dict, lugar: str, cantidad: int = 1) -> str:
    """Etiqueta corta de botón para elegir una pieza en el chat."""
    nombre = _nombre_corto(producto.get("nombre") or producto["codigo"])
    precio = float(producto.get("precio") or 0)
    precio_txt = f"{cantidad}× {_pesos(precio)} = {_pesos(precio * cantidad)}" if cantidad > 1 else _pesos(precio)
    dato = _dato_clave(producto, lugar, cantidad)
    marca_sin_datos = " · sin datos" if producto.get("notas_compatibilidad") else ""
    detalle = f"{precio_txt} · {dato}" if dato else precio_txt
    return f"{nombre} — {detalle}{marca_sin_datos} [{producto['codigo']}]"


def pregunta_del_paso(
    lugar: str,
    presup_pieza: dict,
    propuesta_unica: bool = False,
    avisos: list[str] | None = None,
) -> str:
    """Pregunta clara en español rioplatense para el paso actual del armado guiado."""
    nombre = NOMBRES_PASO.get(lugar, lugar)
    restante = presup_pieza.get("restante")
    sufijo_restante = f" (presupuesto restante: {_pesos(restante)})" if restante is not None else ""
    if propuesta_unica:
        base = f"Propuesta para {nombre}{sufijo_restante}: ¿aceptás esta opción o querés ver otras?"
    else:
        base = f"Elegí tu {nombre}{sufijo_restante}:"
    if avisos:
        return f"{base} {' '.join(avisos)}"
    return base
