"""Clasificador por reglas para productos que la tienda no ubica en una categoría con esquema.

Fase 6b del plan V2. En el catálogo real, monitores y cámaras caían en «otros» (3.360 productos sin
esquema), así que `buscar_productos` no podía filtrarlos por pulgadas, Hz o exterior/interior. Acá se
decide, mirando el NOMBRE y la CATEGORÍA DE LA TIENDA, si un producto es un monitor o una cámara.

Por qué el nombre manda y la categoría de la tienda ayuda:
- La categoría de la tienda mezcla productos con sus accesorios («Camaras IP y Accesorios Seg.» trae
  lentes y extensores; «Fundas PC/Impr/Camara Tripode» trae estuches). Con la categoría sola, un lente
  sería una cámara.
- El nombre sigue una convención: los monitores empiezan con «MON.», las cámaras con «CAM.IP»,
  «CAMARA» o «WEBCAM». Un accesorio dice «P/CAMARA», «SOPORTE», «LENTE»...

Todo es determinista (sin LLM): una lista de patrones que se lee y se prueba (tests/test_clasificador.py)
y se mide sobre 30 productos etiquetados a mano (evaluacion/calidad_catalogo.py).
"""

import re

from mcp_tienda.esquemas import normalizar_texto

# Categorías que decide este clasificador. Si la búsqueda por sinónimos dio una de estas (o «otros»),
# la palabra final la tienen estas reglas.
CATEGORIAS_CLASIFICADAS = ("monitores", "camaras")

# Palabras que marcan un accesorio, no el producto. Se buscan en el nombre normalizado.
ACCESORIO = re.compile(
    r"\bp/|\bpara\b|\bsoporte\b|\bbrazo\b|\bfunda\b|\bestuche\b|\blente\b|\btripode\b|\bmonopod\b|\barnes\b"
    r"|\bflotador\b|\bkit\b|\btapa\b|\bextensor\b|\bbalun\b|\bcapturadora\b|\biluminador\b|\bmicroscopio\b"
    r"|\bcable\b|\bfuente\b|\badapt|\bluz\b|\bfiltro\b|\blimpi"
)

# Monitor: el nombre empieza con «MON.» (convención de la tienda) o dice «MONITOR».
MONITOR = re.compile(r"^mon\.|\bmonitor(es)?\b")
# Cámara: empieza con «CAM.IP», «CAMARA», «WEBCAM» o es un sistema de videoconferencia. Va anclado al
# principio a propósito: un combo «TEC+MOU+AURIC+WEBCAM» es un teclado, no una cámara.
CAMARA = re.compile(r"^cam\.|^camara\b|^webcam\b|\bvideo ?conferencia\b|\baction ?cam\b")


def clasificar(nombre: str, categoria_origen: str, categoria: str) -> str:
    """Devuelve la categoría final del producto.

    `categoria` es la que salió de los sinónimos de los esquemas (normalizar_categoria). Si es una
    categoría con su propia lectura (cpu, ups, cables...) no se toca. Si es «otros», «monitores» o
    «camaras», deciden las reglas del nombre; lo que no pasa las reglas queda en «otros».
    """
    if categoria not in ("otros", *CATEGORIAS_CLASIFICADAS):
        return categoria
    n = normalizar_texto(nombre)
    origen = normalizar_texto(categoria_origen)
    if ACCESORIO.search(n):
        return "otros"
    if MONITOR.search(n):
        return "monitores"
    if CAMARA.search(n):
        return "camaras"
    # Sin la marca en el nombre, alcanza la categoría de la tienda solo si es una de cámaras web
    # (ahí no hay accesorios mezclados, salvo los que ya filtró ACCESORIO).
    if origen.startswith("camaras web"):
        return "camaras"
    return "otros"
