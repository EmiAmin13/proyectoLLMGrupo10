/**
 * Cabeceras que el puente agrega en cada pedido al servicio del agente.
 *
 * - X-Agente-Clave: la clave del servicio. Vive solo en el servidor de Next, nunca en el navegador.
 * - X-Usuario-Tienda: quién es el usuario. El servicio ata cada conversación a este valor y no deja
 *   que otro usuario la lea ni la cambie aunque conozca el id.
 *
 * En la tienda real, NestJS manda acá el id de la sesión del cliente. Esta página de prueba no tiene
 * sesiones, así que usa una cookie httpOnly con un valor aleatorio: el JavaScript de la página no la
 * puede leer, y cada navegador queda como un usuario distinto.
 */
import { cookies } from "next/headers";

const COOKIE_USUARIO = "agente_usuario";
const UN_ANIO = 60 * 60 * 24 * 365;

export async function cabecerasDelAgente(extra: Record<string, string> = {}): Promise<Record<string, string>> {
  const galletas = await cookies();
  let usuario = galletas.get(COOKIE_USUARIO)?.value;
  if (!usuario || !/^[A-Za-z0-9-]{16,64}$/.test(usuario)) {
    usuario = crypto.randomUUID();
    galletas.set(COOKIE_USUARIO, usuario, {
      httpOnly: true,
      sameSite: "lax",
      secure: process.env.NODE_ENV === "production",
      path: "/",
      maxAge: UN_ANIO,
    });
  }
  return {
    ...extra,
    "X-Usuario-Tienda": usuario,
    ...(process.env.AGENTE_CLAVE ? { "X-Agente-Clave": process.env.AGENTE_CLAVE } : {}),
  };
}
