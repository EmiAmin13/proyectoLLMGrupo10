"""Fuente desde la API de la tienda (escenario A). PENDIENTE: falta la documentación de la API.

Cuando llegue, hay que completar `iterar_productos` y `_mapear` y correr:
    AMN_API_URL=... AMN_API_TOKEN=... uv run pytest tests/test_contrato_fuente.py
Si pasa el test de contrato, el resto del sistema funciona sin cambios.

Lo que necesitamos saber de la tienda:
- endpoint de listado y cómo pagina (página/tamaño, cursor, total);
- autenticación (header y formato del token) y límite de pedidos por minuto;
- nombres de los campos: código, nombre, descripción, categoría, marca, precio, stock, url, imagen;
- si el precio viene con o sin IVA y en qué moneda; si el stock es por sucursal;
- si hay entorno de prueba (staging) para no pegarle al sitio en producción;
- si «Armá tu PC» ya tiene atributos estructurados (socket, tipo de RAM...).
"""

from collections.abc import Iterator

from mcp_tienda.modelos import ProductoCrudo


class FuenteAPI:
    nombre = "api"

    def __init__(self, url: str, token: str | None = None):
        if not url:
            raise ValueError("Falta AMN_API_URL")
        self.url = url.rstrip("/")
        self.token = token

    def iterar_productos(self) -> Iterator[ProductoCrudo]:
        raise NotImplementedError(
            "La fuente API todavía no está implementada: falta la documentación de la API de la tienda."
        )

    def _mapear(self, item: dict) -> ProductoCrudo:
        """Traduce un producto del JSON de la API a ProductoCrudo. Completar con los campos reales."""
        raise NotImplementedError
