/**
 * Puente entre el navegador y el servicio del agente.
 *
 * En la tienda real este lugar lo ocupa NestJS: el navegador nunca habla directo con el agente.
 * El puente agrega la clave del servicio, reenvía solo los campos permitidos y devuelve el flujo
 * de eventos tal como llega, sin acumularlo.
 */
export const dynamic = "force-dynamic";

const AGENTE_URL = process.env.AGENTE_URL ?? "http://localhost:8000";

export async function POST(pedido: Request): Promise<Response> {
  let cuerpo: { mensaje?: unknown; conversacion_id?: unknown };
  try {
    cuerpo = await pedido.json();
  } catch {
    return Response.json({ detail: "El cuerpo tiene que ser JSON." }, { status: 400 });
  }

  let respuesta: Response;
  try {
    respuesta = await fetch(`${AGENTE_URL}/chat`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(process.env.AGENTE_CLAVE ? { "X-Agente-Clave": process.env.AGENTE_CLAVE } : {}),
      },
      // Solo estos dos campos: el navegador no puede pedir el modo de depuración.
      body: JSON.stringify({ mensaje: cuerpo.mensaje, conversacion_id: cuerpo.conversacion_id ?? null }),
      cache: "no-store",
      signal: pedido.signal,
    });
  } catch {
    return Response.json({ detail: "El asistente no está disponible." }, { status: 503 });
  }

  if (!respuesta.ok || !respuesta.body) {
    const estado = respuesta.status === 409 || respuesta.status === 422 ? respuesta.status : 502;
    return Response.json({ detail: "El asistente no pudo procesar el mensaje." }, { status: estado });
  }

  return new Response(respuesta.body, {
    status: 200,
    headers: {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
      "X-Accel-Buffering": "no",
    },
  });
}
