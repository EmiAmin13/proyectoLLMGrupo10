"""Chat por consola con el agente (Fase 0). Muestra cada llamada a tool para poder seguirlo.

Uso:  python -m agente.consola        (necesita Ollama corriendo con AMN_MODELO descargado)
Salir con «salir» o Ctrl+D.
"""

import json

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agente.agente import crear_agente


def main() -> None:
    agente = crear_agente()
    historial = []
    print("Asistente AMN (Fase 0). Escribí tu pedido o «salir».")
    while True:
        try:
            texto = input("\nvos> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if texto.lower() in ("salir", "exit", "quit"):
            break
        if not texto:
            continue
        historial.append(HumanMessage(texto))
        resultado = agente.invoke({"messages": historial})
        nuevos = resultado["messages"][len(historial):]
        for m in nuevos:
            if isinstance(m, AIMessage) and m.tool_calls:
                for llamada in m.tool_calls:
                    print(f"  [tool] {llamada['name']} {json.dumps(llamada['args'], ensure_ascii=False)}")
            elif isinstance(m, ToolMessage):
                print(f"  [resultado] {str(m.content)[:200]}")
        print(f"\nasistente> {resultado['messages'][-1].content}")
        historial = resultado["messages"]


if __name__ == "__main__":
    main()
