"""Servicio HTTP del agente: qué eventos salen hacia la página y cuáles no.

El agente corre con un modelo falso (respuestas fijas) contra el servidor MCP real de la tienda
sobre el catálogo de prueba, así que se prueba todo el recorrido sin un LLM.
"""

import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from agente import crear_agente
from servicio import RegistroDuenos, armado_publico, crear_app, eventos_publicos
from tests.falsos import buscar, llamada, modelo_con, texto


def _cliente_http(cliente, *mensajes: AIMessage, pedidos=None, duenos=None) -> TestClient:
    agente = crear_agente(modelo=modelo_con(*mensajes), cliente=cliente, checkpointer=InMemorySaver())
    return TestClient(crear_app(agente, cliente=cliente, pedidos=pedidos, duenos=duenos or RegistroDuenos()))


def _duenos(*conversaciones: str, usuario: str = "") -> RegistroDuenos:
    """Registro con conversaciones ya creadas por el servicio (para estados cargados a mano en el test)."""
    duenos = RegistroDuenos()
    for conversacion_id in conversaciones:
        duenos.registrar(conversacion_id, usuario)
    return duenos


def _eventos(respuesta) -> list[dict]:
    """Interpreta el cuerpo text/event-stream: una lista de eventos con su tipo."""
    eventos = []
    for bloque in respuesta.text.strip().split("\n\n"):
        nombre, datos = bloque.split("\n", 1)
        evento = json.loads(datos.removeprefix("data: "))
        assert nombre == f"event: {evento['tipo']}"
        eventos.append(evento)
    return eventos


def _chat(http: TestClient, mensaje: str, conversacion_id: str | None = None, **extra) -> list[dict]:
    respuesta = http.post("/chat", json={"mensaje": mensaje, "conversacion_id": conversacion_id, **extra})
    assert respuesta.status_code == 200 and respuesta.headers["content-type"].startswith("text/event-stream")
    return _eventos(respuesta)


def _codigo(cliente, categoria: str) -> str:
    _, datos = cliente.llamar_json("buscar_productos", categoria=categoria, limite=1)
    return datos["productos"][0]["codigo"]


def test_busqueda_emite_estado_productos_y_texto(cliente):
    http = _cliente_http(
        cliente,
        llamada("buscar_productos", {"categoria": "cables", "atributos": {"conector_a": "HDMI", "largo_m": 2}}),
        texto("Te recomiendo el CAB002."),
    )
    eventos = _chat(http, "Necesito un cable HDMI de 2 metros")
    assert [e["tipo"] for e in eventos] == ["inicio", "estado", "productos", "texto", "fin"]
    assert eventos[0]["conversacion_id"]
    estado, productos = eventos[1], eventos[2]
    # El aviso dice qué está haciendo, pero no con qué argumentos llamó a la tool.
    assert estado == {"tipo": "estado", "visibilidad": "opcional", "paso": "buscar_productos",
                      "texto": "Buscando productos…"}
    assert "CAB002" in [p["codigo"] for p in productos["productos"]]
    assert set(productos["productos"][0]) == {"codigo", "nombre", "categoria", "marca", "precio", "stock", "imagen",
                                              "url", "atributos"}   # sin descripción ni campos internos
    assert "notas" not in productos   # las notas de la búsqueda son indicaciones para el modelo
    assert eventos[3]["texto"] == "Te recomiendo el CAB002."


def test_armado_emite_el_pedido_para_cargar_en_la_pagina(cliente):
    from mcp_tienda.armado.entrevista import siguiente

    cpu = _codigo(cliente, "cpu")
    perfil = siguiente({"uso": "Oficina o estudio", "multitarea": "Lo normal", "archivos": "No tanto", "mejora": "No"})[
        "perfil"
    ]
    memoria = InMemorySaver()
    agente = crear_agente(
        modelo=modelo_con(
            llamada("iniciar_configuracion", {"presupuesto": 900000, "perfil_uso": "oficina"}, "c1"),
            buscar("cpu"),
            llamada("agregar_o_reemplazar_componente", {"lugar": "cpu", "codigo": cpu}, "c2"),
            texto("Ya puse el procesador."),
            texto("Ya puse el procesador."),
        ),
        cliente=cliente,
        checkpointer=memoria,
    )
    agente.update_state(
        {"configurable": {"thread_id": "conv-armado"}},
        {"entrevista": {"respuestas": {}, "pendiente": None, "perfil": perfil, "presupuesto": 900000}},
    )
    http = TestClient(crear_app(agente, duenos=_duenos("conv-armado")))
    eventos = _chat(http, "Armame una PC de oficina", "conv-armado")
    armados = [e["armado"] for e in eventos if e["tipo"] == "armado"]
    assert len(armados) == 2 and armados[0]["componentes"] == []
    final = armados[-1]
    assert final["pedido"] == [{"lugar": "cpu", "codigo": cpu, "cantidad": 1}]
    assert final["componentes"][0]["producto"]["codigo"] == cpu and final["total"] > 0
    assert final["presupuesto"] == 900000 and final["dentro_del_presupuesto"] is True
    # Con una sola pieza faltan las demás: la página no tiene que habilitar «Confirmar».
    assert final["se_puede_confirmar"] is False and "Faltan piezas" in final["motivos_para_no_confirmar"][0]
    assert final["compatibilidad"]["estado"] in ("compatible", "incompatible", "sin_confirmar")

    # Reabrir el chat: el historial y el armado se recuperan con el mismo formato.
    guardada = http.get("/conversaciones/conv-armado").json()
    assert guardada["armado"]["pedido"] == final["pedido"]
    assert guardada["turnos"][0]["usuario"] == "Armame una PC de oficina"
    assert [e["tipo"] for e in guardada["turnos"][0]["eventos"]] == [e["tipo"] for e in eventos[1:-1]]


def test_pregunta_con_opciones_termina_el_turno(cliente):
    # El modelo falso tiene una sola respuesta: si el agente lo volviera a consultar, el turno fallaría.
    http = _cliente_http(
        cliente, llamada("preguntar_al_usuario", {"pregunta": "¿Intel o AMD?", "opciones": ["Intel", "AMD", "AMD "]}))
    eventos = _chat(http, "Busco un procesador")
    assert [e["tipo"] for e in eventos] == ["inicio", "pregunta", "fin"]
    assert eventos[1] == {"tipo": "pregunta", "visibilidad": "mostrar", "pregunta": "¿Intel o AMD?",
                          "opciones": ["Intel", "AMD"]}


def test_la_conversacion_sigue_en_el_segundo_turno(cliente):
    http = _cliente_http(cliente, texto("Hola, ¿qué buscás?"), texto("Perfecto."))
    primero = _chat(http, "hola")
    conversacion_id = primero[0]["conversacion_id"]
    segundo = _chat(http, "una notebook", conversacion_id)
    assert segundo[0]["conversacion_id"] == conversacion_id
    turnos = http.get(f"/conversaciones/{conversacion_id}").json()["turnos"]
    assert [t["usuario"] for t in turnos] == ["hola", "una notebook"]


def test_un_error_interno_no_muestra_detalles(cliente):
    http = _cliente_http(cliente)   # modelo sin respuestas: el turno falla por dentro
    eventos = _chat(http, "hola")
    assert [e["tipo"] for e in eventos] == ["inicio", "error"]
    assert "Traceback" not in eventos[1]["mensaje"] and "StopIteration" not in eventos[1]["mensaje"]


def test_el_razonamiento_solo_sale_en_modo_depuracion(cliente, monkeypatch):
    internos = [{"tipo": "razonamiento", "texto": "pienso..."}, {"tipo": "texto", "texto": "Hola"},
                {"tipo": "llamada", "id": "c1", "nombre": "write_todos", "args": {"todos": []}},
                {"tipo": "resultado", "id": "c1", "texto": "ok", "datos": None}]
    assert [e["tipo"] for e in eventos_publicos(internos)] == ["texto"]   # ni razonamiento ni TODOs
    assert [e["tipo"] for e in eventos_publicos(internos, depurar=True)] == ["razonamiento", "texto"]

    # Aunque el pedido lo solicite, sin AGENTE_DEPURAR=1 en el servidor no se emite.
    monkeypatch.delenv("AGENTE_DEPURAR", raising=False)
    http = _cliente_http(cliente, AIMessage(content="Hola", additional_kwargs={"reasoning_content": "pienso..."}))
    assert "razonamiento" not in [e["tipo"] for e in _chat(http, "hola", depurar=True)]
    monkeypatch.setenv("AGENTE_DEPURAR", "1")
    http = _cliente_http(cliente, AIMessage(content="Hola", additional_kwargs={"reasoning_content": "pienso..."}))
    assert "razonamiento" in [e["tipo"] for e in _chat(http, "hola", depurar=True)]


def test_el_razonamiento_dentro_del_texto_no_llega_al_cliente(cliente):
    # Algunos modelos locales dejan lo que pensaron en el contenido, cerrado con </think>.
    crudo = "Okay, the user wants a cable. Let me think...\n</think>\n\n¡Hola! ¿Qué buscás?"
    http = _cliente_http(cliente, texto(crudo))
    eventos = _chat(http, "hola")
    assert [e["tipo"] for e in eventos] == ["inicio", "texto", "fin"]
    assert eventos[1]["texto"] == "¡Hola! ¿Qué buscás?"


def test_clave_del_servicio(cliente, monkeypatch):
    monkeypatch.setenv("AGENTE_CLAVE", "secreta")
    http = _cliente_http(cliente, texto("Hola"))
    assert http.post("/chat", json={"mensaje": "hola"}).status_code == 401
    assert http.get("/conversaciones/x").status_code == 401
    assert http.get("/salud").status_code == 200   # la prueba de vida no pide clave
    assert http.post("/chat", json={"mensaje": "hola"}, headers={"X-Agente-Clave": "secreta"}).status_code == 200


@pytest.mark.parametrize("cuerpo", [{"mensaje": ""}, {"mensaje": "x" * 2001},
                                    {"mensaje": "hola", "conversacion_id": "../otra"}])
def test_pedidos_invalidos(cliente, cuerpo):
    assert _cliente_http(cliente).post("/chat", json=cuerpo).status_code == 422


def test_armado_publico_vacio():
    assert armado_publico(None) is None and armado_publico({}) is None


def test_los_avisos_de_estado_son_los_que_se_muestran_en_el_chat():
    """Lo que ve el cliente mientras el agente trabaja: qué hace, sin razonamiento ni argumentos."""
    from servicio import ESTADOS
    assert ESTADOS["buscar_productos"] == "Buscando productos…"
    assert ESTADOS["buscar_especificaciones_web"] == "Buscando en internet…"
    assert ESTADOS["buscar_pieza_armado"] == "Buscando piezas para el armado…"
    assert ESTADOS["siguiente_paso_armado"] == "Buscando opciones para tu armado…"


def test_modelo_ausente_usa_local(cliente, monkeypatch):
    import servicio

    monkeypatch.delenv("AGENTE_MODELOS_PERMITIDOS", raising=False)
    elegidos: list[str] = []
    memoria = InMemorySaver()
    agente_local = crear_agente(modelo=modelo_con(texto("Respuesta local.")), cliente=cliente, checkpointer=memoria)

    def _get_agent(opcion="local"):
        elegidos.append(opcion)
        return agente_local

    monkeypatch.setattr(servicio, "get_agent", _get_agent)
    http = TestClient(crear_app(duenos=RegistroDuenos()))
    eventos = _chat(http, "hola")
    assert elegidos == ["local"]
    assert [e["tipo"] for e in eventos] == ["inicio", "texto", "fin"]
    assert eventos[1]["texto"] == "Respuesta local."


def test_modelo_permitido_elige_ese_agente(cliente, monkeypatch):
    import servicio

    monkeypatch.setenv("AGENTE_MODELOS_PERMITIDOS", "local, gemini")
    monkeypatch.setenv("GOOGLE_API_KEY", "clave-de-prueba")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-de-prueba")
    elegidos: list[str] = []
    memoria = InMemorySaver()
    agentes = {
        "local": crear_agente(modelo=modelo_con(texto("Desde local.")), cliente=cliente, checkpointer=memoria),
        "gemini": crear_agente(modelo=modelo_con(texto("Desde Gemini.")), cliente=cliente, checkpointer=memoria),
    }

    def _get_agent(opcion="local"):
        elegidos.append(opcion)
        return agentes[opcion]

    monkeypatch.setattr(servicio, "get_agent", _get_agent)
    http = TestClient(crear_app(duenos=RegistroDuenos()))

    ev_gemini = _chat(http, "hola", modelo="gemini")
    assert ev_gemini[1]["texto"] == "Desde Gemini."
    ev_local = _chat(http, "seguimos", ev_gemini[0]["conversacion_id"], modelo="local")
    assert ev_local[1]["texto"] == "Desde local."
    assert elegidos == ["gemini", "local"]


def test_modelo_no_permitido_rechaza_sin_ejecutar_el_turno(cliente, monkeypatch):
    import servicio

    elegidos: list[str] = []
    monkeypatch.setattr(servicio, "get_agent", lambda opcion="local": elegidos.append(opcion))
    http = TestClient(crear_app(duenos=RegistroDuenos()))

    # Por defecto solo se permite «local».
    monkeypatch.delenv("AGENTE_MODELOS_PERMITIDOS", raising=False)
    r = http.post("/chat", json={"mensaje": "hola", "modelo": "gemini"})
    assert r.status_code == 400
    assert "no permitido" in r.json()["detail"].lower()
    assert elegidos == []

    # Permitido en la variable pero desconocido / no permitido explícitamente.
    monkeypatch.setenv("AGENTE_MODELOS_PERMITIDOS", "local,gemini")
    r_otro = http.post("/chat", json={"mensaje": "hola", "modelo": "otro"})
    assert r_otro.status_code == 400
    assert "no permitido" in r_otro.json()["detail"].lower()
    assert elegidos == []

    # Permitido en la variable pero sin configurar en el .env (faltan GOOGLE_API_KEY / GEMINI_MODEL).
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    r_sin_config = http.post("/chat", json={"mensaje": "hola", "modelo": "gemini"})
    assert r_sin_config.status_code == 400
    assert "no está configurado" in r_sin_config.json()["detail"].lower()
    assert elegidos == []


def test_siguiente_pregunta_armado_no_emite_estado_ni_pregunta(cliente):
    """Solo preguntar_al_usuario emite `pregunta`; al pedir una PC el código inicia la entrevista sin LLM."""
    internos = [
        {"tipo": "llamada", "id": "e1", "nombre": "siguiente_pregunta_armado", "args": {}},
        {"tipo": "resultado", "id": "e1", "texto": "{}", "datos": {"pregunta": "ignorar", "opciones": ["A", "B"]}},
    ]
    assert list(eventos_publicos(internos)) == []

    http = _cliente_http(cliente)   # modelo sin respuestas: demuestra que el inicio lo conduce el código
    eventos = _chat(http, "Quiero armar una PC")
    assert [e["tipo"] for e in eventos] == ["inicio", "pregunta", "fin"]
    assert eventos[1] == {"tipo": "pregunta", "visibilidad": "mostrar",
                          "pregunta": "¿Para qué la vas a usar principalmente?",
                          "opciones": ["Oficina o estudio", "Jugar", "Diseño o edición de video", "Programar"]}


def test_buscar_pieza_armado_emite_estado_y_productos(cliente):
    from mcp_tienda.armado.entrevista import siguiente

    perfil = siguiente({"uso": "Oficina o estudio", "multitarea": "Lo normal", "archivos": "No tanto", "mejora": "No"})[
        "perfil"
    ]
    memoria = InMemorySaver()
    agente = crear_agente(
        modelo=modelo_con(llamada("buscar_pieza_armado", {"lugar": "cpu"}, "bp1"), texto("Te recomiendo este CPU.")),
        cliente=cliente,
        checkpointer=memoria,
    )
    config = {"configurable": {"thread_id": "conv-pieza-armado"}}
    agente.update_state(config, {"entrevista": {"respuestas": {}, "pendiente": None, "perfil": perfil}})
    http = TestClient(crear_app(agente, duenos=_duenos("conv-pieza-armado")))

    eventos = _chat(http, "Buscá un procesador", "conv-pieza-armado")
    assert [e["tipo"] for e in eventos] == ["inicio", "estado", "productos", "texto", "fin"]
    assert eventos[1] == {"tipo": "estado", "visibilidad": "opcional", "paso": "buscar_pieza_armado",
                          "texto": "Buscando piezas para el armado…"}
    assert eventos[2]["productos"]
    assert all(p["categoria"] == "cpu" for p in eventos[2]["productos"])
    assert set(eventos[2]["productos"][0]) == {"codigo", "nombre", "categoria", "marca", "precio", "stock",
                                               "imagen", "url", "atributos"}


def _armado_prueba(cliente, con_stock: bool = False) -> dict:
    import armado

    piezas = {"cpu": "CPU002", "motherboard": "MOT003", "ram": "RAM003", "gpu": "GPU003",
              "almacenamiento": "ALM003", "fuente": "FUE006", "gabinete": "GAB004"}
    config = armado.nueva(presupuesto=2_000_000, perfil_uso="juegos 1080p")
    for lugar, codigo in piezas.items():
        config = armado.poner_componente(config, lugar, codigo, cliente)
    if con_stock:
        for lugar, prod in list(config["componentes"].items()):
            if prod["stock"] <= 0:
                alt = armado.alternativas(config, lugar, cliente)[0]["codigo"]
                config = armado.poner_componente(config, lugar, alt, cliente)
    return config


def test_alternativas_y_cambiar_actualizan_estado_y_version(cliente, monkeypatch):
    monkeypatch.setenv("AGENTE_CLAVE", "secreta")
    memoria = InMemorySaver()
    agente = crear_agente(modelo=modelo_con(texto("ok")), cliente=cliente, checkpointer=memoria)
    config_inicial = _armado_prueba(cliente, con_stock=False)
    agente.update_state({"configurable": {"thread_id": "conv-cambiar"}}, {"configuracion": config_inicial})
    http = TestClient(crear_app(agente, cliente=cliente, duenos=_duenos("conv-cambiar")))

    assert http.get("/conversaciones/conv-cambiar/armado/alternativas?lugar=gpu").status_code == 401
    r_alt = http.get(
        "/conversaciones/conv-cambiar/armado/alternativas?lugar=gpu",
        headers={"X-Agente-Clave": "secreta"},
    )
    assert r_alt.status_code == 200
    alternativas = r_alt.json()["alternativas"]
    assert alternativas and all(a["codigo"] != "GPU003" and "descripcion" not in a for a in alternativas)
    nuevo_codigo = alternativas[0]["codigo"]

    r_err = http.post(
        "/conversaciones/conv-cambiar/armado/cambiar",
        json={"lugar": "gpu", "codigo": "NOEXISTE"},
        headers={"X-Agente-Clave": "secreta"},
    )
    assert r_err.status_code == 400 and r_err.json()["detail"]

    r_ok = http.post(
        "/conversaciones/conv-cambiar/armado/cambiar",
        json={"lugar": "gpu", "codigo": nuevo_codigo},
        headers={"X-Agente-Clave": "secreta"},
    )
    assert r_ok.status_code == 200
    armado_resp = r_ok.json()["armado"]
    assert armado_resp["version"] == config_inicial["version"] + 1
    assert any(c["lugar"] == "gpu" and c["producto"]["codigo"] == nuevo_codigo for c in armado_resp["componentes"])
    guardado = agente.get_state({"configurable": {"thread_id": "conv-cambiar"}}).values["configuracion"]
    assert guardado["version"] == armado_resp["version"]
    assert guardado["componentes"]["gpu"]["codigo"] == nuevo_codigo


def test_confirmar_con_motivos_da_409_y_confirmar_ok_devuelve_pdf(cliente, tmp_path):
    import armado

    pedidos = armado.PedidosLocales(tmp_path / "pedidos.sqlite")
    memoria = InMemorySaver()
    agente = crear_agente(modelo=modelo_con(texto("ok")), cliente=cliente, checkpointer=memoria)
    http = TestClient(crear_app(agente, cliente=cliente, pedidos=pedidos, duenos=_duenos("conv-sin-stock", "conv-ok")))

    # Con piezas sin stock no permite confirmar -> 409 con motivos.
    agente.update_state({"configurable": {"thread_id": "conv-sin-stock"}},
                        {"configuracion": _armado_prueba(cliente, con_stock=False)})
    r_409 = http.post("/conversaciones/conv-sin-stock/armado/confirmar")
    assert r_409.status_code == 409 and r_409.json()["detail"]["motivos"]

    # Armado completo, compatible y con stock -> 200 con PDF y pedido guardado.
    agente.update_state({"configurable": {"thread_id": "conv-ok"}},
                        {"configuracion": _armado_prueba(cliente, con_stock=True)})
    r_ok = http.post("/conversaciones/conv-ok/armado/confirmar")
    assert r_ok.status_code == 200
    assert r_ok.headers["content-type"].startswith("application/pdf")
    assert "presupuesto-P-00001.pdf" in r_ok.headers["content-disposition"]
    assert r_ok.content.startswith(b"%PDF")
    assert len(pedidos.listar()) == 1

    # Un segundo clic (o un reintento) sobre el mismo armado no duplica el pedido.
    r_otra_vez = http.post("/conversaciones/conv-ok/armado/confirmar")
    assert r_otra_vez.status_code == 200 and "presupuesto-P-00001.pdf" in r_otra_vez.headers["content-disposition"]
    assert len(pedidos.listar()) == 1


def test_no_hay_tools_para_confirmar_ni_generar_pdf(cliente):
    from tools import crear_tools

    nombres = [t.name.lower() for t in crear_tools(cliente)]
    assert not [n for n in nombres if "confirm" in n or "pdf" in n]


def test_armado_guiado_emite_estado_productos_pregunta_y_armado_sin_razonamiento(cliente):
    from mcp_tienda.armado.entrevista import siguiente

    perfil = siguiente({"uso": "Oficina o estudio", "multitarea": "Lo normal", "archivos": "No tanto", "mejora": "No"})[
        "perfil"
    ]
    memoria = InMemorySaver()
    agente = crear_agente(modelo=modelo_con(texto("Listo.")), cliente=cliente, checkpointer=memoria)
    http = TestClient(crear_app(agente, cliente=cliente, duenos=_duenos("conv-guiado")))

    # Simula un usuario que ya completó entrevista y responde el presupuesto: arranca por código el paso de CPU.
    agente.update_state(
        {"configurable": {"thread_id": "conv-guiado"}},
        {"entrevista": {"respuestas": {}, "pendiente": None, "perfil": perfil}},
    )
    turno_1 = _chat(http, "Tengo 1.000.000", "conv-guiado")
    tipos_1 = [e["tipo"] for e in turno_1]
    assert "estado" in tipos_1 and "productos" in tipos_1 and "pregunta" in tipos_1
    assert "razonamiento" not in tipos_1
    estado_guiado = next(e for e in turno_1 if e["tipo"] == "estado" and e["paso"] == "siguiente_paso_armado")
    assert estado_guiado["texto"] == "Buscando opciones para tu armado…"
    prods_evt = next(e for e in turno_1 if e["tipo"] == "productos")
    assert all(
        set(p) == {"codigo", "nombre", "categoria", "marca", "precio", "stock", "imagen", "url", "atributos"}
        for p in prods_evt["productos"]
    )

    # El usuario elige una opción: avanza por código, actualiza el armado y pide motherboard.
    opcion = next(e for e in turno_1 if e["tipo"] == "pregunta")["opciones"][0]
    turno_2 = _chat(http, opcion, "conv-guiado")
    assert any(e["tipo"] == "armado" and e["armado"]["componentes"] for e in turno_2)
    assert any(e["tipo"] == "pregunta" for e in turno_2)
    assert "razonamiento" not in [e["tipo"] for e in turno_2]


# ---------------------------------------------------------------------------
# Seguridad del servicio (fase 0 de PLAN_V2.md): quién puede ver cada conversación
# ---------------------------------------------------------------------------

def test_el_cliente_no_puede_elegir_el_id_de_la_conversacion(cliente):
    http = _cliente_http(cliente, texto("Hola"))
    # Un id que el servicio no creó: 404, sin ejecutar el turno (el modelo falso no se consume).
    respuesta = http.post("/chat", json={"mensaje": "hola", "conversacion_id": "1"})
    assert respuesta.status_code == 404
    assert http.get("/conversaciones/1").status_code == 404
    # El id lo crea el servicio: largo y aleatorio, no adivinable.
    nuevo = _chat(http, "hola")[0]["conversacion_id"]
    assert len(nuevo) == 32 and nuevo != "1"


def test_otro_usuario_no_ve_ni_cambia_la_conversacion(cliente):
    http = _cliente_http(cliente, texto("Hola, ¿qué buscás?"), texto("Perfecto."))
    ana = {"X-Usuario-Tienda": "sesion-ana"}
    beto = {"X-Usuario-Tienda": "sesion-beto"}
    respuesta = http.post("/chat", json={"mensaje": "hola"}, headers=ana)
    conversacion_id = _eventos(respuesta)[0]["conversacion_id"]

    # Beto conoce el id (por ejemplo, se lo pasaron): igual recibe 404 en todas las rutas.
    rutas = [
        ("get", f"/conversaciones/{conversacion_id}", {}),
        ("get", f"/conversaciones/{conversacion_id}/armado/alternativas?lugar=gpu", {}),
        ("post", f"/conversaciones/{conversacion_id}/armado/cambiar", {"json": {"lugar": "gpu", "codigo": "GPU001"}}),
        ("post", f"/conversaciones/{conversacion_id}/armado/confirmar", {}),
        ("post", "/chat", {"json": {"mensaje": "mostrame lo anterior", "conversacion_id": conversacion_id}}),
    ]
    for metodo, ruta, extra in rutas:
        r = getattr(http, metodo)(ruta, headers=beto, **extra)
        assert r.status_code == 404, ruta
        assert r.json()["detail"] == "No existe esa conversación."   # mismo texto que un id inexistente
    # Sin cabecera de usuario tampoco: el anónimo es otro usuario.
    assert http.get(f"/conversaciones/{conversacion_id}").status_code == 404

    # Ana sí sigue su conversación.
    segundo = http.post("/chat", json={"mensaje": "una notebook", "conversacion_id": conversacion_id}, headers=ana)
    assert segundo.status_code == 200 and _eventos(segundo)[0]["conversacion_id"] == conversacion_id
    turnos = http.get(f"/conversaciones/{conversacion_id}", headers=ana).json()["turnos"]
    assert [t["usuario"] for t in turnos] == ["hola", "una notebook"]


def test_id_mal_formado_en_la_ruta_da_404(cliente):
    http = _cliente_http(cliente)
    for ruta in ["/conversaciones/a.b", "/conversaciones/" + "x" * 65, "/conversaciones/a%20b"]:
        assert http.get(ruta).status_code == 404


def test_el_registro_guarda_el_hash_del_usuario_y_no_el_valor():
    duenos = RegistroDuenos()
    duenos.registrar("c1", "sesion-secreta")
    guardado = duenos._db.execute("SELECT dueno FROM duenos").fetchone()[0]
    assert "sesion-secreta" not in guardado and len(guardado) == 64
    assert duenos.es_dueno("c1", "sesion-secreta") and not duenos.es_dueno("c1", "otra")
    assert not duenos.es_dueno("c2", "sesion-secreta")


def test_en_produccion_sin_clave_no_arranca(monkeypatch):
    monkeypatch.setenv("AGENTE_ENTORNO", "produccion")
    monkeypatch.delenv("AGENTE_CLAVE", raising=False)
    with pytest.raises(RuntimeError, match="AGENTE_CLAVE"):
        crear_app(duenos=RegistroDuenos())


def test_en_produccion_pide_clave_y_usuario(cliente, monkeypatch):
    monkeypatch.setenv("AGENTE_ENTORNO", "produccion")
    monkeypatch.setenv("AGENTE_CLAVE", "secreta")
    http = _cliente_http(cliente, texto("Hola"))
    clave = {"X-Agente-Clave": "secreta"}
    assert http.post("/chat", json={"mensaje": "hola"}).status_code == 401
    assert http.post("/chat", json={"mensaje": "hola"}, headers={"X-Agente-Clave": "otra"}).status_code == 401
    assert http.post("/chat", json={"mensaje": "hola"}, headers=clave).status_code == 401   # falta el usuario
    con_usuario = {**clave, "X-Usuario-Tienda": "sesion-ana"}
    assert http.post("/chat", json={"mensaje": "hola"}, headers=con_usuario).status_code == 200
