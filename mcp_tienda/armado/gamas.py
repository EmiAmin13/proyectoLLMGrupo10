"""Gama de una CPU o una GPU, por reglas. La gama no la inventa el LLM.

La fuente de verdad es la tabla del documento `rag/docs/tabla_cpu_gpu_por_gama.md`, el mismo que
indexa el RAG. Así lo que el agente explica y lo que el código aplica salen del mismo lugar.

Formato de la tabla (Markdown):

    | componente | modelo        | gama  | puntaje |
    |------------|---------------|-------|---------|
    | cpu        | Ryzen 5 5600  | media | 60      |
    | gpu        | RTX 4060 Ti   | media | 65      |

- `componente`: cpu o gpu.  `gama`: baja, media o alta.  `puntaje`: número opcional para ordenar.
- `modelo` se busca como palabras completas dentro del nombre del producto, sin distinguir
  mayúsculas, tildes ni guiones. Si coinciden dos filas gana la más larga («RTX 4060 Ti» antes
  que «RTX 4060»). «Ryzen 5 5600» NO coincide con «Ryzen 5 5600G»: son modelos distintos.

Si el modelo no está en la tabla, la gama es None («sin datos»): nunca se adivina.
"""

import os
import re
from functools import lru_cache
from pathlib import Path

from mcp_tienda.config import RAIZ
from mcp_tienda.esquemas import normalizar_texto

GAMAS = ("baja", "media", "alta")
COMPONENTES_CON_GAMA = ("cpu", "gpu")


def ruta_tabla() -> Path:
    ruta = Path(os.getenv("AMN_TABLA_GAMAS", "rag/docs/tabla_cpu_gpu_por_gama.md"))
    return ruta if ruta.is_absolute() else RAIZ / ruta


def _normalizar(texto: str) -> str:
    """Minúsculas, sin tildes, y todo lo que no es letra o número pasa a ser un espacio."""
    return re.sub(r"[^a-z0-9]+", " ", normalizar_texto(texto)).strip()


@lru_cache(maxsize=8)
def _leer(ruta: str, _modificado: float) -> tuple[dict, ...]:
    filas = []
    for linea in Path(ruta).read_text(encoding="utf-8").splitlines():
        if not linea.strip().startswith("|"):
            continue
        celdas = [c.strip() for c in linea.strip().strip("|").split("|")]
        if len(celdas) < 3:
            continue
        componente, modelo, gama = celdas[0].lower(), _normalizar(celdas[1]), celdas[2].lower()
        if componente not in COMPONENTES_CON_GAMA or gama not in GAMAS or not modelo:
            continue   # encabezado, separador o fila incompleta
        puntaje = celdas[3] if len(celdas) > 3 else ""
        filas.append({"componente": componente, "modelo": modelo, "gama": gama,
                      "puntaje": float(puntaje) if re.fullmatch(r"\d+([.,]\d+)?", puntaje) else None})
    return tuple(filas)


def leer_tabla(ruta: Path | None = None) -> tuple[dict, ...]:
    """Filas válidas de la tabla. Si el archivo no existe, la tabla está vacía."""
    ruta = ruta or ruta_tabla()
    if not ruta.exists():
        return ()
    return _leer(str(ruta), ruta.stat().st_mtime)   # se vuelve a leer si el archivo cambió


def buscar_fila(nombre: str, componente: str, ruta: Path | None = None) -> dict | None:
    """Fila de la tabla que corresponde a un nombre de producto (o de un requisito de un juego)."""
    texto = f" {_normalizar(nombre)} "
    candidatas = [f for f in leer_tabla(ruta) if f["componente"] == componente and f" {f['modelo']} " in texto]
    return max(candidatas, key=lambda f: len(f["modelo"])) if candidatas else None


def clasificar_gama(nombre: str, categoria: str, ruta: Path | None = None) -> str | None:
    """Gama (baja, media, alta) de un producto; None si no aplica o si no está en la tabla."""
    if categoria not in COMPONENTES_CON_GAMA:
        return None
    fila = buscar_fila(nombre, categoria, ruta)
    return fila["gama"] if fila else None
