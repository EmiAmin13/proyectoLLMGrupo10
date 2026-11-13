"use client";

/**
 * Página de prueba: una maqueta mínima de la tienda para ver el chat en su lugar.
 * Lo único que va a la tienda real es <ChatAgente /> (carpeta components/chat-agente).
 */

import { useState } from "react";

import { ChatAgente, type Armado, type ItemPedido, type Producto } from "@/components/chat-agente";

const CATEGORIAS = [
  ["Procesadores", "Intel y AMD"],
  ["Placas madre", "AM4, AM5, LGA1700, LGA1851"],
  ["Memorias", "DDR4 y DDR5"],
  ["Placas de video", "GeForce y Radeon"],
  ["Almacenamiento", "SSD M.2, SATA y discos"],
  ["Gabinetes y fuentes", "Con y sin fuente"],
];

export default function Pagina() {
  const [recibido, setRecibido] = useState<unknown>(null);

  const alternarTema = () => document.documentElement.classList.toggle("dark");

  // En la tienda real, acá se carga el armado en «Armá tu PC» o en el carrito, con la sesión del usuario.
  const alConfirmarArmado = (pedido: ItemPedido[], armado: Armado) =>
    setRecibido({ accion: "cargar armado", pedido, total: armado.total });

  // En la tienda real, acá se navega a la página del producto.
  const alVerProducto = (producto: Producto) => setRecibido({ accion: "ver producto", codigo: producto.codigo });

  return (
    <>
      <header className="barra">
        <a href="#" className="marca">
          <span>todo</span>
          <br />
          <span>computación</span>
        </a>
        <nav>
          <a href="#">Catálogo</a>
          <a href="#">Armá tu PC</a>
          <a href="#">Marcas</a>
        </nav>
        <span className="espacio" />
        <button type="button" className="boton-tema" onClick={alternarTema}>
          Cambiar tema
        </button>
      </header>

      <main className="contenido">
        <span className="etiqueta">Página de prueba</span>
        <h1>Asistente de compra</h1>
        <p>
          Esta página es una maqueta para probar el chat. Abrilo con el botón de abajo a la derecha y pedile, por
          ejemplo, que te arme una PC. Lo que la página recibe cuando tocás un producto o cargás un armado aparece más
          abajo.
        </p>

        <div className="grilla">
          {CATEGORIAS.map(([nombre, detalle]) => (
            <div key={nombre} className="tarjeta">
              <strong>{nombre}</strong>
              <span>{detalle}</span>
            </div>
          ))}
        </div>

        <section className="recibido">
          <h2>Lo que recibe la página</h2>
          <p>El asistente no confirma nada: entrega los códigos y la página decide qué hacer con ellos.</p>
          <pre>{recibido ? JSON.stringify(recibido, null, 2) : "Todavía nada."}</pre>
        </section>
      </main>

      <ChatAgente endpoint="/api/agente" onConfirmarArmado={alConfirmarArmado} onVerProducto={alVerProducto} />
    </>
  );
}
