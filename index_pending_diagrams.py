"""Resumable local worker for pending EDC diagram descriptions."""

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from src.circuit_rag.config import get_settings
from src.circuit_rag.ingestion import ingest_pdf
from src.circuit_rag.models import DocumentChunk
from src.circuit_rag.storage import HybridStore
from src.circuit_rag.vision import describe_diagram


PDF_DIRECTORY = Path(r"C:\Users\Saket\Desktop\rag_electronic_files\files")
PLACEHOLDER_PREFIX = "Extracted circuit-diagram or figure image"


def main() -> None:
    settings = get_settings()
    store = HybridStore(settings)
    pdf_paths = sorted(PDF_DIRECTORY.glob("EDC_Unit*.pdf"))
    processed = skipped = failed = total = 0
    workers = 4

    def describe(chunk: DocumentChunk, chunks: list[DocumentChunk]) -> DocumentChunk:
        description = describe_diagram(chunk.image_path, settings)
        page_text = " ".join(
            candidate.text
            for candidate in chunks
            if candidate.page == chunk.page
            and candidate.content_type in {"text", "table"}
        )
        return DocumentChunk(
            id=chunk.id,
            text=(
                f"DIAGRAM DESCRIPTION: {description}\n\n"
                f"PAGE EVIDENCE: {page_text[:1800]}"
            ),
            source_file=chunk.source_file,
            page=chunk.page,
            content_type=chunk.content_type,
            document_hash=chunk.document_hash,
            image_path=chunk.image_path,
        )

    for pdf_path in pdf_paths:
        _, chunks = ingest_pdf(pdf_path, settings)
        diagrams = [
            chunk for chunk in chunks
            if chunk.content_type == "diagram" and chunk.image_path
        ]
        total += len(diagrams)
        pending = []
        for chunk in diagrams:
            current = store.collection.get(ids=[chunk.id], include=["documents"])
            if current["ids"] and not current["documents"][0].startswith(PLACEHOLDER_PREFIX):
                skipped += 1
                continue
            pending.append(chunk)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(describe, chunk, chunks): chunk for chunk in pending}
            for future in as_completed(futures):
                chunk = futures[future]
                try:
                    enriched = future.result()
                    store.upsert([enriched], overwrite=True)
                    processed += 1
                    print(
                        f"Described {processed}: {pdf_path.name} / page {chunk.page}",
                        flush=True,
                    )
                except Exception as exc:
                    failed += 1
                    print(
                        f"Failed: {pdf_path.name} / page {chunk.page}: {exc}",
                        flush=True,
                    )

    print(
        f"Diagram indexing summary: total={total}, newly described={processed}, "
        f"already complete={skipped}, failed={failed}.",
        flush=True,
    )
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
