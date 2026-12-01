"""Ingesta: fuente → normalización de categoría → extracción de atributos → SQLite.

Uso:
    python -m mcp_tienda.ingesta.cargar --fuente prueba
    python -m mcp_tienda.ingesta.cargar --fuente csv --archivo datos/catalogo_real/export.csv
    python -m mcp_tienda.ingesta.cargar --fuente api          (necesita AMN_API_URL y AMN_API_COOKIE)
    python -m mcp_tienda.ingesta.cargar --reclasificar        (rehace monitores, cámaras y UPS sobre la base
                                                               ya cargada, sin volver a bajar el catálogo)
"""

import argparse
from collections import Counter
from pathlib import Path

from mcp_tienda.catalogo import Catalogo
from mcp_tienda.esquemas import normalizar_categoria
from mcp_tienda.ingesta import formato_amn
from mcp_tienda.ingesta.clasificador import CATEGORIAS_CLASIFICADAS, clasificar
from mcp_tienda.ingesta.extraccion import extraer_atributos
from mcp_tienda.ingesta.fuentes import FuenteCatalogo, obtener_fuente
from mcp_tienda.modelos import SLOTS, Producto, ProductoCrudo, ProductoCrudoAMN


def _procesar_amn(crudo: ProductoCrudoAMN) -> tuple[str, str, dict]:
    """Catálogo real de la tienda: devuelve (categoría, descripción para guardar, atributos).

    Las piezas del armado se reconocen y se leen con las convenciones de la tienda (formato_amn).
    El resto usa la búsqueda de categoría por nombre y el lector de texto libre, pero NUNCA puede
    caer en una categoría del armado: un cargador de notebook que está en «Fuentes» no es una
    fuente de PC, y si lo fuera el armado lo podría ofrecer.
    """
    descripcion = formato_amn.descripcion_publica(crudo.descripcion)
    lectura = formato_amn.leer(crudo.nombre, crudo.descripcion, crudo.descripcion_interna, crudo.categoria_codigo)
    if lectura.categoria:
        return lectura.categoria, descripcion, lectura.atributos
    categoria = normalizar_categoria(crudo.categoria)
    if categoria in SLOTS:
        return "otros", descripcion, {}
    categoria = clasificar(crudo.nombre, crudo.categoria, categoria)
    return categoria, descripcion, extraer_atributos(categoria, crudo.nombre, descripcion)


def procesar(crudo: ProductoCrudo) -> Producto:
    if isinstance(crudo, ProductoCrudoAMN):
        categoria, descripcion, atributos = _procesar_amn(crudo)
    else:
        # Monitores y cámaras: la categoría por sinónimos la confirma (o descarta) el clasificador por reglas.
        categoria = clasificar(crudo.nombre, crudo.categoria, normalizar_categoria(crudo.categoria))
        descripcion = crudo.descripcion
        atributos = extraer_atributos(categoria, crudo.nombre, crudo.descripcion)
    # Lo que la fuente entrega como dato estructurado manda sobre lo leído del texto.
    atributos = atributos | {k: v for k, v in crudo.atributos_declarados.items() if v is not None}
    return Producto(
        codigo=crudo.codigo, nombre=crudo.nombre, descripcion=descripcion,
        categoria=categoria, categoria_origen=crudo.categoria, marca=crudo.marca,
        precio=crudo.precio, stock=crudo.stock, url=crudo.url, imagen=crudo.imagen,
        atributos=atributos,
    )


# Categorías que se pueden rehacer desde la base guardada: su lectura usa solo nombre, descripción pública y
# categoría de la tienda, que la base sí guarda (las piezas de PC necesitan además la descripción interna).
CATEGORIAS_RECLASIFICABLES = ("otros", "ups", *CATEGORIAS_CLASIFICADAS)


def reclasificar(producto: Producto) -> Producto:
    """Vuelve a pasar un producto ya guardado por el clasificador y el extractor de su categoría.

    Es lo mismo que hace `procesar` para esas categorías, pero partiendo de la base y no de la fuente:
    sirve para aplicar la fase 6b al catálogo real sin volver a bajarlo de la API.
    """
    if producto.categoria not in CATEGORIAS_RECLASIFICABLES:
        return producto
    categoria = clasificar(producto.nombre, producto.categoria_origen, normalizar_categoria(producto.categoria_origen))
    if categoria in SLOTS:   # igual que en _procesar_amn: algo fuera del armado nunca entra al armado
        categoria = "otros"
    atributos = extraer_atributos(categoria, producto.nombre, producto.descripcion)
    return producto.model_copy(update={"categoria": categoria, "atributos": atributos})


def reclasificar_base(ruta_db: Path | None = None) -> dict:
    """Aplica `reclasificar` a toda la base y la vuelve a escribir. Devuelve cuántos cambiaron de categoría."""
    catalogo = Catalogo(ruta_db)
    antes = catalogo.todos()
    despues = [reclasificar(p) for p in antes]
    catalogo.recrear(despues)
    movidos = Counter((a.categoria, d.categoria) for a, d in zip(antes, despues, strict=True)
                      if a.categoria != d.categoria)
    return {"ruta_db": str(catalogo.ruta_db), "productos": len(despues),
            "movidos": {f"{a} -> {d}": n for (a, d), n in sorted(movidos.items())},
            "por_categoria": dict(Counter(p.categoria for p in despues))}


def cargar(fuente: FuenteCatalogo, ruta_db: Path | None = None) -> dict:
    productos = [procesar(c) for c in fuente.iterar_productos()]
    catalogo = Catalogo(ruta_db)
    catalogo.recrear(productos)
    con_dato = Counter()
    total_attr = Counter()
    for p in productos:
        for valor in p.atributos.values():
            total_attr[p.categoria] += 1
            con_dato[p.categoria] += valor is not None
    return {
        "ruta_db": str(catalogo.ruta_db),
        "productos": len(productos),
        "por_categoria": dict(Counter(p.categoria for p in productos)),
        "cobertura_atributos": {c: con_dato[c] / total_attr[c] for c in total_attr},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Carga el catálogo en SQLite")
    parser.add_argument("--fuente", default="prueba", choices=["prueba", "csv", "api"])
    parser.add_argument("--archivo", help="ruta del CSV (solo para --fuente csv)")
    parser.add_argument("--db", type=Path, help="ruta de la base (por defecto AMN_CATALOGO_DB)")
    parser.add_argument("--reclasificar", action="store_true",
                        help="no baja nada: rehace monitores, cámaras y UPS sobre la base ya cargada")
    args = parser.parse_args()

    if args.reclasificar:
        resumen = reclasificar_base(args.db)
        print(f"Reclasificados en {resumen['ruta_db']} ({resumen['productos']} productos):")
        for cambio, n in resumen["movidos"].items():
            print(f"  {cambio:24} {n:4}")
        return

    resumen = cargar(obtener_fuente(args.fuente, args.archivo), args.db)
    print(f"Cargados {resumen['productos']} productos en {resumen['ruta_db']}")
    for categoria, n in sorted(resumen["por_categoria"].items()):
        cobertura = resumen["cobertura_atributos"].get(categoria)
        extra = f"  atributos con dato: {cobertura:.0%}" if cobertura is not None else ""
        print(f"  {categoria:16} {n:4}{extra}")


if __name__ == "__main__":
    main()
