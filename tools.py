"""Tools del agente (mismo patrón que el ejemplo de la cátedra).

Las tools leen el estado con `runtime.state` y lo escriben devolviendo un
`Command(update=...)`. El checkpointer (ver agente.py) persiste ese estado
por conversación. El turno actual llega por el runtime context (`runtime.context`).

El catálogo y las reglas de compatibilidad no están acá: los ofrece el servidor MCP de la
tienda (mcp_tienda/servidor.py) y el agente los usa a través de mcp_tienda/cliente.py.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

from langchain.agents import AgentState
from langchain.messages import ToolMessage
from langchain.tools import ToolRuntime, tool
from langchain_core.tools import BaseTool
from langgraph.types import Command
from typing_extensions import TypedDict

from mcp_tienda.cliente import ClienteTienda, get_cliente

BASE_DIR = Path(__file__).resolve().parent
SKILLS_DIR = BASE_DIR / "skills"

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


# --- Todas las tools ---------------------------------------------------------------

TOOLS_LOCALES: list[BaseTool] = [write_todos, read_todos, load_skill]


def crear_tools(cliente: ClienteTienda | None = None) -> list[BaseTool]:
    """Tools del agente: las del servidor MCP de la tienda más las locales.

    Del servidor MCP llegan buscar_productos, obtener_producto y verificar_compatibilidad.
    No hay ninguna tool para confirmar el pedido: eso lo hace el usuario en la interfaz.
    """
    return [*(cliente or get_cliente()).tools(), *TOOLS_LOCALES]
