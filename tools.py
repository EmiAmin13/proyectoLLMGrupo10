"""Tools del agente (mismo patrón que el ejemplo de la cátedra).

Las tools leen el estado con `runtime.state` y lo escriben devolviendo un
`Command(update=...)`. El checkpointer (ver agente.py) persiste ese estado
por conversación. El turno actual llega por el runtime context (`runtime.context`).

El catálogo y las reglas de compatibilidad no están acá: los ofrece el servidor MCP de la
tienda (mcp_tienda/servidor.py) y el agente los usa a través de mcp_tienda/cliente.py.
"""

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Literal

from langchain.agents import AgentState
from langchain.messages import ToolMessage
from langchain.tools import ToolRuntime, tool
from langchain_core.tools import BaseTool
from langgraph.types import Command
from typing_extensions import TypedDict

import armado
from mcp_tienda.cliente import ClienteTienda, get_cliente
from mcp_tienda.modelos import Slot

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
    configuracion: Annotated[dict, armado.fusionar]  # armado de PC (lo escriben las tools de armado y la interfaz)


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


# --- RAG: documentación propia ---------------------------------------------------

@cache
def _base_conocimiento():
    """Abre la base vectorial la primera vez que se usa (no al importar, para poder testear sin ella)."""
    from rag.store import DB_DIR, get_store

    if not DB_DIR.exists():
        raise RuntimeError("Falta la base vectorial del RAG. Ejecutá: python -m rag.ingest")
    return get_store()


def crear_tool_rag(base_conocimiento=None) -> BaseTool:
    """`consultar_caracteristicas` es el search_knowledge_base de la cátedra sobre nuestra documentación."""

    @tool
    def consultar_caracteristicas(query: str, runtime: ToolRuntime[Context]) -> Command:
        """Busca en la documentación propia de la tienda: qué es cada gama (baja, media, alta), qué
        características importan para cada actividad (oficina, juegos, diseño, edición), la tabla de
        CPU y GPU por gama, la guía de compatibilidad, el tutorial para armar una PC y las guías de
        compra (UPS, cables, cámaras).

        Devuelve fragmentos numerados con su archivo de origen. Usala para explicar y para ubicar un
        pedido en una gama; citá el archivo de cada dato que uses.
        """
        try:
            chunks = (base_conocimiento or _base_conocimiento()).similarity_search(query, k=4)
        except Exception as e:   # noqa: BLE001  (base sin crear, servidor de embeddings apagado...)
            return _respond(runtime, f"No se pudo consultar la documentación: {e}")
        texto = "\n\n".join(
            f"[{i}] Fuente: {c.metadata['source']}\n{c.page_content}"
            for i, c in enumerate(chunks, 1)
        ) or "Sin resultados."
        turno = runtime.context.turn
        fuentes = [
            {
                "turn": turno,
                "title": f"Documentación: {c.metadata['source']}",
                "url": f"rag/docs/{c.metadata['source']}",   # ruta local, no un link
            }
            for c in chunks
        ]
        reporte = [
            {"archivo": c.metadata["source"], "fragmento": c.page_content[:150].replace("\n", " ")}
            for c in chunks
        ]
        return _respond(runtime, texto, artifact=reporte, sources=fuentes)

    return consultar_caracteristicas


# --- Armado de PC: la configuración vive en el estado -----------------------------

def _json(datos) -> str:
    return json.dumps(datos, ensure_ascii=False)


def crear_tools_armado(cliente: ClienteTienda) -> list[BaseTool]:
    """Tools que leen y escriben `configuracion` en el estado.

    El modelo solo dice qué producto va en qué lugar. El producto real, la compatibilidad y el
    total se le piden al servidor MCP (ver armado.py).
    """

    def _guardar(runtime: ToolRuntime, config: dict, **extra) -> Command:
        """Responde con el resumen (para el modelo), manda la configuración completa a la interfaz
        (artifact) y la guarda en el estado."""
        return _respond(runtime, _json({"configuracion": armado.resumen(config), **extra}),
                        artifact={"configuracion": config}, configuracion=config)

    def _error(runtime: ToolRuntime, mensaje: str) -> Command:
        return _respond(runtime, _json({"error": mensaje}))

    @tool
    def iniciar_configuracion(
        runtime: ToolRuntime[Context], presupuesto: float | None = None, perfil_uso: str | None = None
    ) -> Command:
        """Empieza un armado de PC nuevo y vacío (borra el anterior, si había).

        `presupuesto` es el máximo a gastar, en pesos. `perfil_uso` es para qué se va a usar
        (por ejemplo "oficina", "juegos 1080p", "edición de video").
        """
        anterior = runtime.state.get("configuracion")
        config = armado.nueva(presupuesto, perfil_uso)
        config["version"] = (anterior or {}).get("version", 0) + 1
        config["ultimos_cambios"] = ["presupuesto", "perfil_uso", *(anterior or {}).get("componentes", {})]
        return _guardar(runtime, config)

    @tool
    def agregar_o_reemplazar_componente(lugar: Slot, codigo: str, runtime: ToolRuntime[Context]) -> Command:
        """Pone un producto del catálogo en un lugar del armado; si el lugar estaba ocupado, lo reemplaza.

        `lugar` es cpu, motherboard, ram, gpu, almacenamiento, fuente, gabinete o cooler.
        `codigo` es el código de un producto devuelto por buscar_productos.
        Devuelve la configuración con el total y la compatibilidad ya verificados por la tienda.
        """
        try:
            config = armado.poner_componente(runtime.state.get("configuracion"), lugar, codigo, cliente)
        except armado.ErrorArmado as e:
            return _error(runtime, str(e))
        return _guardar(runtime, config)

    @tool
    def ajustar_presupuesto(runtime: ToolRuntime[Context]) -> Command:
        """Abarata el armado actual hasta entrar en el presupuesto, sin bajar de gama.

        Reemplaza piezas por otras más baratas, compatibles y de la misma gama. Devuelve qué cambió
        (para explicarle al usuario qué se cedió) o por qué no se pudo llegar.
        """
        config = runtime.state.get("configuracion")
        if not config or not config.get("componentes"):
            return _error(runtime, "No hay ningún armado para ajustar")
        try:
            config, informe = armado.ajustar_presupuesto(config, cliente)
        except armado.ErrorArmado as e:
            return _error(runtime, str(e))
        return _guardar(runtime, config, ajuste=informe)

    @tool
    def obtener_configuracion(runtime: ToolRuntime[Context]) -> Command:
        """Lee el armado actual: piezas, total, presupuesto y compatibilidad.

        Usala antes de cambiar algo y al terminar, para contarle al usuario cómo quedó.
        """
        config = runtime.state.get("configuracion")
        if not config:
            return _respond(runtime, "No hay ningún armado iniciado.")
        try:
            verificada = armado.asegurar_verificada(config, cliente)
        except armado.ErrorArmado as e:
            return _error(runtime, str(e))
        if verificada is config:
            return _respond(runtime, _json({"configuracion": armado.resumen(config)}),
                            artifact={"configuracion": config})
        return _guardar(runtime, verificada)

    return [iniciar_configuracion, agregar_o_reemplazar_componente, ajustar_presupuesto, obtener_configuracion]


# --- Todas las tools ---------------------------------------------------------------

TOOLS_LOCALES: list[BaseTool] = [write_todos, read_todos, load_skill]


def crear_tools(cliente: ClienteTienda | None = None, base_conocimiento=None) -> list[BaseTool]:
    """Tools del agente: las del servidor MCP de la tienda más las locales.

    Del servidor MCP llegan buscar_productos, obtener_producto y verificar_compatibilidad.
    Las de armado guardan la configuración en el estado. `base_conocimiento` permite pasar otra
    base vectorial (lo usan los tests).
    No hay ninguna tool para confirmar el pedido: eso lo hace el usuario en la interfaz.
    """
    cliente = cliente or get_cliente()
    return [*cliente.tools(), *crear_tools_armado(cliente), crear_tool_rag(base_conocimiento), *TOOLS_LOCALES]
