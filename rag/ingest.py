"""Ingesta del RAG: documentos -> chunks -> embeddings -> Chroma.

Se ejecuta una vez (y de nuevo cada vez que cambien los documentos), desde la
carpeta del proyecto:   python -m rag.ingest

Casi igual a la del ejemplo de la cátedra. Lo que cambia: los comentarios HTML de los documentos
(las indicaciones «escribir acá») no se indexan, y un documento que todavía no tiene contenido
se saltea con un aviso en vez de llenar la base de títulos vacíos.
"""
import re
from pathlib import Path

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from rag.store import DB_DIR, DOCS_DIR, get_store

MINIMO_DE_CONTENIDO = 200   # caracteres de texto propio para considerar que un documento está escrito


def _sin_comentarios(texto: str) -> str:
    return re.sub(r"<!--.*?-->", "", texto, flags=re.S)


def _contenido_propio(texto: str) -> str:
    """El texto sin títulos, encabezado (líneas con >), separadores ni filas de tabla vacías."""
    lineas = []
    for linea in _sin_comentarios(texto).splitlines():
        limpia = linea.strip()
        if not limpia or limpia.startswith(("#", ">")) or re.fullmatch(r"[|\s:-]+", limpia):
            continue
        lineas.append(limpia)
    return "\n".join(lineas)


def cargar_documentos(docs_dir: Path | None = None) -> tuple[list[Document], list[str]]:
    """Devuelve (documentos con contenido, nombres de los que todavía están vacíos)."""
    docs_dir = docs_dir or DOCS_DIR
    archivos = [p for p in sorted(docs_dir.iterdir()) if p.suffix in {".md", ".txt"}]
    if not archivos:
        raise SystemExit(f"No hay archivos .md o .txt en {docs_dir}")
    documentos, vacios = [], []
    for p in archivos:
        texto = p.read_text(encoding="utf-8")
        if len(_contenido_propio(texto)) < MINIMO_DE_CONTENIDO:
            vacios.append(p.name)
            continue
        # 1. Cargar: cada archivo es un Document, con su nombre como metadata.
        documentos.append(Document(page_content=_sin_comentarios(texto), metadata={"source": p.name}))
    return documentos, vacios


def ingestar(docs_dir: Path | None = None, embeddings: Embeddings | None = None, db_dir: Path | None = None) -> dict:
    documentos, vacios = cargar_documentos(docs_dir)
    if not documentos:
        raise SystemExit("Ningún documento tiene contenido todavía: escribí los archivos de rag/docs/ "
                         f"y volvé a ejecutar. Vacíos: {', '.join(vacios)}")

    # 2. Chunking: la metadata del documento se hereda en cada chunk.
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)
    chunks = splitter.split_documents(documentos)

    # 3 y 4. Embeddings + base vectorial. Se reinicia la colección para no duplicar.
    store = get_store(embeddings, db_dir)
    store.reset_collection()
    store.add_documents(chunks)
    return {"documentos": len(documentos), "chunks": len(chunks), "vacios": vacios, "db": str(db_dir or DB_DIR)}


def main() -> None:
    r = ingestar()
    print(f"{r['documentos']} documentos -> {r['chunks']} chunks indexados en {r['db']}")
    if r["vacios"]:
        print(f"Sin contenido todavía (no se indexaron): {', '.join(r['vacios'])}")


if __name__ == "__main__":
    main()
