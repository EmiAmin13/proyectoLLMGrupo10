"""Tools del agente (mismo patrón que el ejemplo de la cátedra).

Las tools leen el estado con `runtime.state` y lo escriben devolviendo un
`Command(update=...)`. El checkpointer (ver agente.py) persiste ese estado
por conversación. El turno actual llega por el runtime context (`runtime.context`).

Las tools del catálogo devuelven JSON en texto. Si algo falla, devuelven {"error": ...}
para que el modelo pueda corregir la llamada en vez de cortar la conversación.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

from langchain.agents import AgentState
from langchain.messages import ToolMessage
from langchain.tools import ToolRuntime, tool
from langchain_core.tools import BaseTool
from langgraph.types import Command
from pydantic import ValidationError
from typing_extensions import TypedDict

from mcp_tienda.armado.reglas import verificar_compatibilidad as _verificar
from mcp_tienda.catalogo import Catalogo, FiltroInvalido
from mcp_tienda.ingesta.extraccion import limpiar_texto
from mcp_tienda.modelos import Configuracion

BASE_DIR = Path(__file__).resolve().parent
SKILLS_DIR = BASE_DIR / "skills"

Categoria = Literal["cpu", "motherboard", "ram", "gpu", "almacenamiento", "fuente", "gabinete",
                    "cooler", "ups", "cables", "otros"]


# --- Estado y contexto --------------------------------------------------------

@dataclass
class Context:
    """Datos de solo lectura de cada invocación (runtime context, no se guarda en el estado)."""
    turn: int = 1


class Todo(TypedDict):
    task: str
    status: Literal["pending", "in_progress", "done"]


def _merge_sources(actuales: list | None, nuevas: list) -> list:
    """Reducer: acumula fuentes sin repetir la misma URL dentro de un turno."""
    por_clave = {(s["turn"], s["url"]): s for s in (actuales or []) + nuevas}
    return list(por_clave.values())


class EstadoTienda(AgentState):
    """Estado del agente: `messages` (heredado) + TODOs + fuentes + configuración de PC."""
    todos: list[Todo]
    sources: Annotated[list[dict], _merge_sources]   # fuentes, cada una con su turno
    configuracion: dict                              # armado de PC (lo escriben las tools de armado)


def _respond(runtime: ToolRuntime[Any, Any], texto: str, artifact=None, **update) -> Command:
    """Actualiza el estado y agrega el ToolMessage que exige todo tool call.

    `artifact` son datos para la interfaz (no se le envían al modelo).
    """
    msg = ToolMessage(texto, tool_call_id=runtime.tool_call_id, artifact=artifact)
    return Command(update={**update, "messages": [msg]})


# --- Skills ---------------------------------------------------------------------

def _descripcion(ruta: Path) -> str:
    """Valor de `description:` en el encabezado de una skill."""
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        if linea.startswith("description:"):
            return linea.removeprefix("description:").strip()
    return ""


def listar_skills() -> str:
    """'nombre: descripción' de cada skill, para el system prompt."""
    return "; ".join(f"{p.stem}: {_descripcion(p)}" for p in sorted(SKILLS_DIR.glob("*.md")))


@tool
def load_skill(nombre: str) -> str:
    """Carga las instrucciones detalladas de una skill (ver las disponibles en el prompt).

    Usala antes de una tarea para la que exista una skill.
    """
    skills = {p.stem: p for p in SKILLS_DIR.glob("*.md")}
    if nombre not in skills:
        return f"No existe la skill «{nombre}». Disponibles: {', '.join(skills) or 'ninguna'}."
    return skills[nombre].read_text(encoding="utf-8")


# --- Planificación con TODOs ----------------------------------------------------

@tool
def write_todos(todos: list[Todo], runtime: ToolRuntime[Context]) -> Command:
    """Escribe la lista de TODOs del plan, REEMPLAZANDO la anterior.

    Usala al empezar una tarea de varios pasos (por ejemplo, armar una PC) y cada vez que
    cambie el estado de un item (pending -> in_progress -> done). Enviá siempre la lista completa.
    """
    return _respond(runtime, f"TODOs actualizados ({len(todos)} items).", todos=todos)


@tool
def read_todos(runtime: ToolRuntime[Context]) -> str:
    """Lee la lista de TODOs actual, con el estado de cada item."""
    todos = runtime.state.get("todos", [])
    if not todos:
        return "No hay TODOs."
    return "\n".join(f"[{t['status']}] {t['task']}" for t in todos)


# --- Catálogo y compatibilidad ---------------------------------------------------

def _json(datos) -> str:
    return json.dumps(datos, ensure_ascii=False)


def crear_tools(catalogo: Catalogo | None = None) -> list[BaseTool]:
    """Todas las tools del agente: las del catálogo más las locales."""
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

    return [buscar_productos, obtener_producto, verificar_compatibilidad,
            write_todos, read_todos, load_skill]
