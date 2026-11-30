from __future__ import annotations

from pathlib import Path

from .config import Settings
from .ingestion import ingest_pdf
from .models import DocumentChunk, RetrievedChunk
from .retrieval import retrieve
from .storage import HybridStore
from .vision import describe_diagram


def index_document(
    pdf_path: Path, settings: Settings, max_diagrams: int | None = None
) -> tuple[bool, int]:
    document_hash, chunks = ingest_pdf(pdf_path, settings)
    store = HybridStore(settings)
    existing_ids = set(store.collection.get(ids=[chunk.id for chunk in chunks])["ids"])
    pending = [chunk for chunk in chunks if chunk.id not in existing_ids]
    if not pending:
        return False, 0

    text_and_tables = [chunk for chunk in pending if chunk.content_type != "diagram"]
    diagrams = [chunk for chunk in pending if chunk.content_type == "diagram"]
    if max_diagrams is not None:
        diagrams = diagrams[:max_diagrams]

    enriched: list[DocumentChunk] = []
    for chunk in [*text_and_tables, *diagrams]:
        if chunk.content_type == "diagram" and chunk.image_path:
            description = describe_diagram(chunk.image_path, settings)
            enriched.append(
                DocumentChunk(
                    id=chunk.id,
                    text=description,
                    source_file=chunk.source_file,
                    page=chunk.page,
                    content_type=chunk.content_type,
                    document_hash=chunk.document_hash,
                    image_path=chunk.image_path,
                )
            )
        else:
            enriched.append(chunk)
    return True, store.upsert(enriched)


def search(
    question: str,
    settings: Settings,
    content_type: str | None = None,
    source_file: str | None = None,
    page_start: int | None = None,
    page_end: int | None = None,
    limit: int | None = None,
) -> list[RetrievedChunk]:
    return retrieve(question, HybridStore(settings), settings, content_type, source_file, page_start, page_end, limit)
