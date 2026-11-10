"""Ingesta: fuente → normalización de categoría → extracción de atributos → SQLite.

Uso:
    python -m mcp_tienda.ingesta.cargar --fuente prueba
    python -m mcp_tienda.ingesta.cargar --fuente csv --archivo datos/catalogo_real/export.csv
    python -m mcp_tienda.ingesta.cargar --fuente api          (cuando esté implementada)
"""

import argparse
from collections import Counter
from pathlib import Path

from mcp_tienda.catalogo import Catalogo
from mcp_tienda.esquemas import normalizar_categoria
from mcp_tienda.ingesta.extraccion import extraer_atributos
from mcp_tienda.ingesta.fuentes import FuenteCatalogo, obtener_fuente
from mcp_tienda.modelos import Producto, ProductoCrudo


def procesar(crudo: ProductoCrudo) -> Producto:
    categoria = normalizar_categoria(crudo.categoria)
    return Producto(
        codigo=crudo.codigo, nombre=crudo.nombre, descripcion=crudo.descripcion,
        categoria=categoria, categoria_origen=crudo.categoria, marca=crudo.marca,
        precio=crudo.precio, stock=crudo.stock, url=crudo.url, imagen=crudo.imagen,
        atributos=extraer_atributos(categoria, crudo.nombre, crudo.descripcion),
    )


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
    args = parser.parse_args()

    resumen = cargar(obtener_fuente(args.fuente, args.archivo), args.db)
    print(f"Cargados {resumen['productos']} productos en {resumen['ruta_db']}")
    for categoria, n in sorted(resumen["por_categoria"].items()):
        cobertura = resumen["cobertura_atributos"].get(categoria)
        extra = f"  atributos con dato: {cobertura:.0%}" if cobertura is not None else ""
        print(f"  {categoria:16} {n:4}{extra}")


if __name__ == "__main__":
    main()
