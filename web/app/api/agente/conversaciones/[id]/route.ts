/** Puente para recuperar el historial visible y el armado de una conversación (ver ../../chat/route.ts). */
import { cabecerasDelAgente } from "../../cabeceras";

export const dynamic = "force-dynamic";

const AGENTE_URL = process.env.AGENTE_URL ?? "http://localhost:8000";

export async function GET(_pedido: Request, contexto: { params: Promise<{ id: string }> }): Promise<Response> {
  const { id } = await contexto.params;
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(id)) {
    return Response.json({ detail: "Identificador inválido." }, { status: 400 });
  }
  try {
    const respuesta = await fetch(`${AGENTE_URL}/conversaciones/${id}`, {
      headers: await cabecerasDelAgente(),
      cache: "no-store",
    });
    if (!respuesta.ok) {
      // 404: no existe o es de otro usuario (el servicio no distingue a propósito).
      const estado = respuesta.status === 404 ? 404 : 502;
      return Response.json({ detail: "No se pudo recuperar la conversación." }, { status: estado });
    }
    return Response.json(await respuesta.json());
  } catch {
    return Response.json({ detail: "El asistente no está disponible." }, { status: 503 });
  }
}
