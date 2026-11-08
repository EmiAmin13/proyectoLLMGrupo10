"""Reglas de compatibilidad deterministas (sin LLM).

Cada regla devuelve cumple / no_cumple / sin_datos con un detalle legible. Nunca asume:
si falta un atributo, la respuesta es «sin datos» y el agente se lo tiene que decir al usuario.

Reglas sobre lugares obligatorios (cpu, motherboard, ram, fuente, gabinete): si falta elegir la
pieza, la regla da «sin datos». Reglas sobre lugares opcionales (gpu, cooler): solo se evalúan
cuando la pieza está elegida (sin placa de video no hay largo que medir).
"""

from mcp_tienda.modelos import Configuracion, ReporteCompatibilidad, ResultadoRegla

MARGEN_FUENTE = 0.30  # la fuente tiene que dar un 30 % más que el consumo estimado
CONSUMO_BASE_W = 75   # placa madre, RAM, discos, ventiladores y USB, estimado


def _falta_pieza(regla: str, config: Configuracion, *slots: str) -> ResultadoRegla | None:
    faltan = [s for s in slots if s not in config.componentes]
    if faltan:
        return ResultadoRegla(regla=regla, estado="sin_datos", detalle=f"Falta elegir: {', '.join(faltan)}")
    return None


def _falta_atributo(regla: str, faltantes: list[tuple[str, str]], config: Configuracion) -> ResultadoRegla | None:
    if faltantes:
        partes = [f"{config.componentes[slot].codigo} no informa '{attr}'" for slot, attr in faltantes]
        return ResultadoRegla(regla=regla, estado="sin_datos", detalle="; ".join(partes))
    return None


def _atributos(config: Configuracion, *pedidos: tuple[str, str]):
    valores, faltantes = [], []
    for slot, attr in pedidos:
        valor = config.componentes[slot].atributos.get(attr)
        valores.append(valor)
        if valor is None:
            faltantes.append((slot, attr))
    return valores, faltantes


def regla_socket_cpu_placa(config: Configuracion) -> ResultadoRegla:
    regla = "socket_cpu_placa"
    if r := _falta_pieza(regla, config, "cpu", "motherboard"):
        return r
    (s_cpu, s_placa), faltantes = _atributos(config, ("cpu", "socket"), ("motherboard", "socket"))
    if r := _falta_atributo(regla, faltantes, config):
        return r
    if s_cpu == s_placa:
        return ResultadoRegla(regla=regla, estado="cumple", detalle=f"CPU y placa usan {s_cpu}")
    return ResultadoRegla(regla=regla, estado="no_cumple",
                          detalle=f"La CPU es {s_cpu} y la placa es {s_placa}")


def regla_tipo_ram(config: Configuracion) -> ResultadoRegla:
    regla = "tipo_ram"
    if r := _falta_pieza(regla, config, "ram", "motherboard"):
        return r
    (t_ram, t_placa), faltantes = _atributos(config, ("ram", "tipo"), ("motherboard", "tipo_ram"))
    if r := _falta_atributo(regla, faltantes, config):
        return r
    if t_ram == t_placa:
        return ResultadoRegla(regla=regla, estado="cumple", detalle=f"RAM y placa usan {t_ram}")
    return ResultadoRegla(regla=regla, estado="no_cumple",
                          detalle=f"La RAM es {t_ram} y la placa admite {t_placa}")


def regla_potencia_fuente(config: Configuracion, margen: float = MARGEN_FUENTE,
                          consumo_base_w: int = CONSUMO_BASE_W) -> ResultadoRegla:
    regla = "potencia_fuente"
    if r := _falta_pieza(regla, config, "cpu", "fuente"):
        return r
    pedidos = [("cpu", "tdp_w"), ("fuente", "potencia_w")]
    if "gpu" in config.componentes:
        pedidos.append(("gpu", "consumo_w"))
    valores, faltantes = _atributos(config, *pedidos)
    if r := _falta_atributo(regla, faltantes, config):
        return r
    tdp, potencia = valores[0], valores[1]
    consumo_gpu = valores[2] if len(valores) > 2 else 0
    consumo = tdp + consumo_gpu + consumo_base_w
    requerido = consumo * (1 + margen)
    detalle = (f"Consumo estimado {consumo} W (CPU {tdp} + GPU {consumo_gpu} + resto {consumo_base_w}); "
               f"con margen del {margen:.0%} hacen falta {requerido:.0f} W y la fuente da {potencia} W")
    estado = "cumple" if potencia >= requerido else "no_cumple"
    return ResultadoRegla(regla=regla, estado=estado, detalle=detalle)


def regla_formato_placa_gabinete(config: Configuracion) -> ResultadoRegla:
    regla = "formato_placa_gabinete"
    if r := _falta_pieza(regla, config, "motherboard", "gabinete"):
        return r
    (formato, admitidos), faltantes = _atributos(
        config, ("motherboard", "formato"), ("gabinete", "formatos_admitidos"))
    if r := _falta_atributo(regla, faltantes, config):
        return r
    if formato in admitidos:
        return ResultadoRegla(regla=regla, estado="cumple", detalle=f"El gabinete admite {formato}")
    return ResultadoRegla(regla=regla, estado="no_cumple",
                          detalle=f"La placa es {formato} y el gabinete admite {', '.join(admitidos)}")


def regla_largo_gpu_gabinete(config: Configuracion) -> ResultadoRegla:
    regla = "largo_gpu_gabinete"
    if r := _falta_pieza(regla, config, "gabinete"):
        return r
    (largo, maximo), faltantes = _atributos(config, ("gpu", "largo_mm"), ("gabinete", "largo_max_gpu_mm"))
    if r := _falta_atributo(regla, faltantes, config):
        return r
    if largo <= maximo:
        return ResultadoRegla(regla=regla, estado="cumple",
                              detalle=f"La GPU mide {largo} mm y entran hasta {maximo} mm")
    return ResultadoRegla(regla=regla, estado="no_cumple",
                          detalle=f"La GPU mide {largo} mm y el gabinete admite hasta {maximo} mm")


def regla_socket_cooler(config: Configuracion) -> ResultadoRegla:
    regla = "socket_cooler"
    if r := _falta_pieza(regla, config, "cpu"):
        return r
    (socket, sockets_cooler), faltantes = _atributos(config, ("cpu", "socket"), ("cooler", "sockets"))
    if r := _falta_atributo(regla, faltantes, config):
        return r
    if socket in sockets_cooler:
        return ResultadoRegla(regla=regla, estado="cumple", detalle=f"El cooler soporta {socket}")
    return ResultadoRegla(regla=regla, estado="no_cumple",
                          detalle=f"La CPU es {socket} y el cooler soporta {', '.join(sockets_cooler)}")


def verificar_compatibilidad(config: Configuracion, margen_fuente: float = MARGEN_FUENTE) -> ReporteCompatibilidad:
    resultados = [
        regla_socket_cpu_placa(config),
        regla_tipo_ram(config),
        regla_potencia_fuente(config, margen=margen_fuente),
        regla_formato_placa_gabinete(config),
    ]
    if "gpu" in config.componentes:
        resultados.append(regla_largo_gpu_gabinete(config))
    if "cooler" in config.componentes:
        resultados.append(regla_socket_cooler(config))
    return ReporteCompatibilidad(resultados=resultados)
