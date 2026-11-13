"""Modelos de datos compartidos por la ingesta, el servidor MCP, el agente y la interfaz.

- ProductoCrudo: lo que entrega cualquier fuente (catálogo de prueba, export, API). Es el contrato.
- ProductoCrudoAMN: lo mismo, con los campos propios del catálogo real de la tienda.
- Producto: el producto ya normalizado, con categoría propia y atributos extraídos.
- Configuracion: el armado de PC. Vive fuera del historial del chat.
- ResultadoRegla / ReporteCompatibilidad: salida de las reglas deterministas.
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

ValorAtributo = str | int | float | list[str] | None

Slot = Literal["cpu", "motherboard", "ram", "gpu", "almacenamiento", "fuente", "gabinete", "cooler"]
SLOTS: tuple[str, ...] = Slot.__args__
SLOTS_OBLIGATORIOS = ("cpu", "motherboard", "ram", "almacenamiento", "fuente", "gabinete")


class ProductoCrudo(BaseModel):
    """Un producto tal como lo entrega la fuente, sin interpretar."""

    codigo: str = Field(min_length=1)
    nombre: str = Field(min_length=1)
    descripcion: str = ""
    categoria: str = Field(description="Categoría con el nombre que usa la fuente, sin normalizar")
    marca: str | None = None
    precio: float = Field(gt=0, description="Precio en ARS")
    stock: int = Field(ge=0)
    url: str | None = None
    imagen: str | None = None


class ProductoCrudoAMN(ProductoCrudo):
    """Producto del catálogo real de la tienda: nombre de 40 columnas y descripción en renglones de 50.

    La ingesta lo lee con las convenciones de la tienda (ingesta/formato_amn.py) en vez del lector de texto libre.
    """

    categoria_codigo: str | None = Field(default=None, description="Código de categoría de la tienda (333 = CPU)")
    descripcion_interna: str = Field(
        default="", description="Campo hdesc: trae datos técnicos y notas del vendedor. Se lee para extraer "
                                "atributos, pero no se guarda, no se muestra y no se le pasa al modelo.")


class Producto(BaseModel):
    """Producto normalizado y con atributos extraídos, listo para buscar y armar."""

    codigo: str
    nombre: str
    descripcion: str = ""
    categoria: str = Field(description="Categoría propia (cpu, gpu, ups, cables, ...) u 'otros'")
    categoria_origen: str
    marca: str | None = None
    precio: float
    stock: int
    url: str | None = None
    imagen: str | None = None
    atributos: dict[str, ValorAtributo] = Field(default_factory=dict)

    def resumen(self) -> dict:
        """Versión corta para devolverle al LLM (sin descripción, que es texto externo largo)."""
        return {
            "codigo": self.codigo,
            "nombre": self.nombre,
            "categoria": self.categoria,
            "marca": self.marca,
            "precio": self.precio,
            "stock": self.stock,
            "atributos": {k: v for k, v in self.atributos.items() if v is not None},
        }


class Configuracion(BaseModel):
    """Un armado de PC: un producto por lugar (slot). El total lo calcula el código."""

    id: str | None = None
    presupuesto: float | None = None
    perfil_uso: str | None = None
    componentes: dict[Slot, Producto] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _categoria_coincide_con_slot(self):
        for slot, producto in self.componentes.items():
            if producto.categoria != slot:
                raise ValueError(
                    f"El producto {producto.codigo} es de categoría '{producto.categoria}' "
                    f"y no puede ir en el lugar '{slot}'"
                )
        return self

    @property
    def total(self) -> float:
        return round(sum(p.precio for p in self.componentes.values()), 2)


EstadoRegla = Literal["cumple", "no_cumple", "sin_datos"]


class ResultadoRegla(BaseModel):
    regla: str
    estado: EstadoRegla
    detalle: str


class ReporteCompatibilidad(BaseModel):
    resultados: list[ResultadoRegla]

    @property
    def estado_general(self) -> Literal["compatible", "incompatible", "sin_confirmar"]:
        estados = {r.estado for r in self.resultados}
        if "no_cumple" in estados:
            return "incompatible"
        if "sin_datos" in estados:
            return "sin_confirmar"
        return "compatible"

    def como_dict(self) -> dict:
        return {
            "estado_general": self.estado_general,
            "resultados": [r.model_dump() for r in self.resultados],
        }


class Atributo(BaseModel):
    """Definición de un atributo dentro del esquema de una categoría."""

    tipo: Literal["texto", "entero", "decimal", "lista"]
    valores: list[str] | None = None
    unidad: str | None = None
    opcional: bool = False
    descripcion: str | None = None


class Esquema(BaseModel):
    """Esquema de atributos de una categoría (datos/esquemas/<categoria>.yaml)."""

    categoria: str
    nombre: str
    sinonimos: list[str]
    atributos: dict[str, Atributo]

    @field_validator("sinonimos")
    @classmethod
    def _sin_vacios(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("cada esquema necesita al menos un sinónimo de categoría")
        return v
