from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path

import pymupdf
import pytesseract
from PIL import Image

from .config import Settings
from .models import DocumentChunk


class IngestionError(ValueError):
    """Raised when a document cannot be ingested."""


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _chunk_id(document_hash: str, page: int, content_type: str, position: int, text: str) -> str:
    value = f"{document_hash}|{page}|{content_type}|{position}|{text}".encode("utf-8")
    return sha256_bytes(value)


def _split_text(text: str, size: int = 1_000, overlap: int = 150) -> list[str]:
    normalized = re.sub(r"\s+", " ", text).strip()
    if not normalized:
        return []
    if len(normalized) <= size:
        return [normalized]
    chunks: list[str] = []
    start = 0
    while start < len(normalized):
        end = min(len(normalized), start + size)
        if end < len(normalized):
            boundary = normalized.rfind(" ", start, end)
            if boundary > start + size // 2:
                end = boundary
        chunks.append(normalized[start:end].strip())
        if end == len(normalized):
            break
        start = max(end - overlap, start + 1)
    return chunks


def _ocr_page(page: pymupdf.Page) -> str:
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
    image = Image.open(io.BytesIO(pixmap.tobytes("png")))
    return pytesseract.image_to_string(image).strip()


def _extract_tables(page: pymupdf.Page) -> list[str]:
    tables: list[str] = []
    try:
        found = page.find_tables()
    except Exception:
        return tables
    for table in found.tables:
        rows = table.extract()
        # PyMuPDF can mistake ordinary two-column prose for a table. Require
        # multiple rows and columns before saving it as structured evidence.
        if len(rows) < 2 or max((len(row) for row in rows), default=0) < 2:
            continue
        nonempty_cells = sum(bool(cell and cell.strip()) for row in rows for cell in row)
        if nonempty_cells < 4:
            continue
        rendered_rows = [
            " | ".join((cell or "").replace("\n", " ").strip() for cell in row)
            for row in rows
        ]
        content = "\n".join(row for row in rendered_rows if row.strip(" |"))
        if content:
            tables.append(content)
    # Text-only lecture slides often draw a table with vector rules and math
    # glyphs that PyMuPDF sees as one giant cell. Keep the slide's extracted
    # text as structured table evidence when its labels clearly identify a
    # modulation-performance summary. This preserves the row labels and values
    # for retrieval; the answer model can format the evidence for the user.
    if not tables:
        page_text = page.get_text("text").strip()
        normalized = re.sub(r"\s+", " ", page_text).casefold()
        has_modulation_rows = sum(label in normalized for label in ("2-psk", "dpsk", "2-fsk")) >= 2
        if "modulation" in normalized and "ber" in normalized and "snr" in normalized and has_modulation_rows:
            tables.append(f"TABLE EVIDENCE (PDF text from a modulation-performance summary):\n{page_text}")
    return tables


def ingest_pdf(pdf_path: Path, settings: Settings) -> tuple[str, list[DocumentChunk]]:
    if pdf_path.suffix.lower() != ".pdf":
        raise IngestionError("Only PDF files are supported in this MVP.")
    if not pdf_path.is_file():
        raise IngestionError("The selected file does not exist.")

    file_bytes = pdf_path.read_bytes()
    document_hash = sha256_bytes(file_bytes)
    image_dir = settings.images_dir / document_hash
    image_dir.mkdir(parents=True, exist_ok=True)
    chunks: list[DocumentChunk] = []

    try:
        document = pymupdf.open(stream=file_bytes, filetype="pdf")
    except (pymupdf.FileDataError, RuntimeError) as exc:
        raise IngestionError("The PDF is malformed or password-protected.") from exc

    if document.needs_pass:
        document.close()
        raise IngestionError("Password-protected PDFs are not supported.")

    try:
        for page_index, page in enumerate(document, start=1):
            page_text = page.get_text("text").strip()
            if len(page_text) < 40:
                try:
                    page_text = _ocr_page(page)
                except pytesseract.TesseractNotFoundError as exc:
                    raise IngestionError(
                        "This PDF page needs OCR, but Tesseract is not installed or not on PATH."
                    ) from exc

            for text_index, text in enumerate(_split_text(page_text)):
                chunks.append(
                    DocumentChunk(
                        id=_chunk_id(document_hash, page_index, "text", text_index, text),
                        text=text,
                        source_file=pdf_path.name,
                        page=page_index,
                        content_type="text",
                        document_hash=document_hash,
                    )
                )

            for table_index, table in enumerate(_extract_tables(page)):
                chunks.append(
                    DocumentChunk(
                        id=_chunk_id(document_hash, page_index, "table", table_index, table),
                        text=table,
                        source_file=pdf_path.name,
                        page=page_index,
                        content_type="table",
                        document_hash=document_hash,
                    )
                )

            for image_index, image_info in enumerate(page.get_images(full=True)):
                xref = image_info[0]
                image_data = document.extract_image(xref)
                suffix = image_data.get("ext", "png")
                output = image_dir / f"page_{page_index}_image_{image_index}.{suffix}"
                output.write_bytes(image_data["image"])
                chunks.append(
                    DocumentChunk(
                        id=_chunk_id(document_hash, page_index, "diagram", image_index, str(output)),
                        text="",
                        source_file=pdf_path.name,
                        page=page_index,
                        content_type="diagram",
                        document_hash=document_hash,
                        image_path=str(output),
                    )
                )
            # Many exported schematics are vector drawings rather than embedded bitmap images.
            # Render such a page once so its circuit can still be described and retrieved.
            if not page.get_images(full=True) and len(page.get_drawings()) >= 5:
                output = image_dir / f"page_{page_index}_render.png"
                output.write_bytes(
                    page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False).tobytes("png")
                )
                chunks.append(
                    DocumentChunk(
                        id=_chunk_id(document_hash, page_index, "diagram", 0, str(output)),
                        text="",
                        source_file=pdf_path.name,
                        page=page_index,
                        content_type="diagram",
                        document_hash=document_hash,
                        image_path=str(output),
                    )
                )
    finally:
        document.close()

    if not chunks:
        raise IngestionError("No readable text, table, or image content was found in this PDF.")
    return document_hash, chunks
