import pytest

from ingesta.cargar import cargar
from ingesta.fuentes import FuentePrueba
from mcp_tienda.catalogo import Catalogo


@pytest.fixture(scope="session")
def catalogo(tmp_path_factory) -> Catalogo:
    """Catálogo de prueba cargado en una base temporal (no toca datos/catalogo.sqlite)."""
    ruta = tmp_path_factory.mktemp("datos") / "catalogo.sqlite"
    cargar(FuentePrueba(), ruta)
    return Catalogo(ruta)
