"""Tools del agente para la Fase 0.

Envuelven la lógica de mcp_tienda (Python común). En la Fase 1 estas mismas funciones pasan a
exponerse por el servidor MCP y el agente las usa a través del cliente MCP, sin cambiar la lógica.

Las tools devuelven JSON en texto. Si algo falla, devuelven {"error": ...} para que el modelo
pueda corregir la llamada en vez de cortar la conversación.
"""

import json
from typing import Literal

from langchain_core.tools import BaseTool, tool
from pydantic import ValidationError

from mcp_tienda.armado.reglas import verificar_compatibilidad as _verificar
from mcp_tienda.catalogo import Catalogo, FiltroInvalido
from mcp_tienda.ingesta.extraccion import limpiar_texto
from mcp_tienda.modelos import Configuracion

Categoria = Literal["cpu", "motherboard", "ram", "gpu", "almacenamiento", "fuente", "gabinete",
                    "cooler", "ups", "cables", "otros"]


def _json(datos) -> str:
    return json.dumps(datos, ensure_ascii=False)


def crear_tools(catalogo: Catalogo | None = None) -> list[BaseTool]:
    catalogo = catalogo or Catalogo()

    @tool(parse_docstring=True)
    def buscar_productos(
        texto: str | None = None,
        categoria: Categoria | None = None,
        precio_max: float | None = None,
        precio_min: float | None = None,
        marca: str | None = None,
        atributos: dict[str, str | float] | None = None,
        solo_con_stock: bool = True,
        limite: int = 5,
    ) -> str:
        """Busca productos en el catálogo de la tienda. Combiná texto con filtros.

        Args:
            texto: palabras clave del producto, por ejemplo "hdmi" o "rtx 4060".
            categoria: categoría del producto.
            precio_max: precio máximo en pesos.
            precio_min: precio mínimo en pesos.
            marca: marca exacta, por ejemplo "Kingston".
            atributos: filtros por atributo, p. ej. {"socket": "AM4"} o {"potencia_w__min": 650}.
            solo_con_stock: si es true, solo devuelve productos con stock.
            limite: cantidad máxima de resultados (1 a 20).
        """
        try:
            productos = catalogo.buscar(
                texto=texto, categoria=categoria, precio_min=precio_min, precio_max=precio_max,
                marca=marca, atributos=atributos, solo_con_stock=solo_con_stock,
                limite=max(1, min(limite, 20)),
            )
        except (FiltroInvalido, ValueError) as e:
            return _json({"error": str(e)})
        return _json({"cantidad": len(productos), "productos": [p.resumen() for p in productos]})

    @tool(parse_docstring=True)
    def obtener_producto(codigo: str) -> str:
        """Devuelve un producto del catálogo por su código, con sus atributos y su descripción.

        Args:
            codigo: código del producto, por ejemplo "CAB002".
        """
        producto = catalogo.obtener(codigo)
        if producto is None:
            return _json({"error": f"No existe un producto con código {codigo}"})
        datos = producto.resumen()
        # La descripción es texto externo: entra como dato, no como instrucción.
        datos["descripcion_texto_externo"] = limpiar_texto(producto.descripcion)[:600]
        return _json(datos)

    @tool(parse_docstring=True)
    def verificar_compatibilidad(
        cpu: str | None = None,
        motherboard: str | None = None,
        ram: str | None = None,
        gpu: str | None = None,
        almacenamiento: str | None = None,
        fuente: str | None = None,
        gabinete: str | None = None,
        cooler: str | None = None,
    ) -> str:
        """Verifica con reglas fijas si un armado de PC es compatible y calcula el total.

        Args:
            cpu: código del procesador.
            motherboard: código de la motherboard.
            ram: código de la memoria RAM.
            gpu: código de la placa de video (opcional).
            almacenamiento: código del disco.
            fuente: código de la fuente.
            gabinete: código del gabinete.
            cooler: código del cooler (opcional).
        """
        codigos = {"cpu": cpu, "motherboard": motherboard, "ram": ram, "gpu": gpu,
                   "almacenamiento": almacenamiento, "fuente": fuente, "gabinete": gabinete,
                   "cooler": cooler}
        componentes = {}
        for slot, codigo in codigos.items():
            if not codigo:
                continue
            producto = catalogo.obtener(codigo)
            if producto is None:
                return _json({"error": f"No existe un producto con código {codigo}"})
            componentes[slot] = producto
        try:
            config = Configuracion(componentes=componentes)
        except ValidationError as e:
            return _json({"error": e.errors()[0]["msg"].removeprefix("Value error, ")})
        reporte = _verificar(config).como_dict()
        reporte["total"] = config.total
        return _json(reporte)

    return [buscar_productos, obtener_producto, verificar_compatibilidad]
