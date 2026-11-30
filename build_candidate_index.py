"""Build a resumable, isolated per-image candidate index for the six course PDFs."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
from dataclasses import replace
from pathlib import Path

from PIL import Image

from src.circuit_rag.config import get_settings
from src.circuit_rag.ingestion import ingest_pdf
from src.circuit_rag.models import DocumentChunk
from src.circuit_rag.storage import HybridStore
from src.circuit_rag.vision import describe_diagram, describe_diagram_batch


DEFAULT_PDF_DIR = Path(
    r"C:\Users\Saket\AppData\Local\Packages\5319275A.WhatsAppDesktop_cv1g1gvanyjgm"
    r"\LocalState\sessions\862D5FCB3650FAECB0C280F9DF4713A39ACA9747\transfers\2026-47"
)
DEFAULT_OUTPUT = "index_candidate_2026-11-22"
COLLECTION_NAME = "electronics_candidate_20261122"
EMBED_BATCH_SIZE = 32
VISION_BATCH_SIZE = 4


def _image_hash(path: str) -> str:
    with Image.open(path) as source:
        image = source.convert("RGBA")
        width, height = image.size
        extrema = image.getextrema()
        pixels = image.tobytes()
    first_pixel = pixels[:4]
    exact_uniform = bool(first_pixel) and all(low == high for low, high in extrema)
    near_uniform = (
        extrema[3][0] == extrema[3][1]
        and all(high - low <= 3 for low, high in extrema[:3])
    )
    if near_uniform and not exact_uniform:
        # PDF extractors sometimes add one or two gray levels of raster noise
        # to otherwise blank placeholders. Canonicalize those pixels without
        # collapsing different image sizes into the same image identity.
        rgb = [int(round(((low + high) / 2) / 4) * 4) for low, high in extrema[:3]]
        signature = f"near-uniform:{width}x{height}:{rgb}:{extrema[3][0]}".encode("ascii")
        return hashlib.sha256(signature).hexdigest()
    if exact_uniform:
        # Empty one-color extraction artifacts are the same visible image even
        # when PDF encoders gave them different dimensions or metadata.
        signature = b"uniform:" + first_pixel
    else:
        signature = f"{width}x{height}:".encode("ascii") + pixels
    return hashlib.sha256(signature).hexdigest()


def _uniform_image_description(path: str) -> str | None:
    with Image.open(path) as source:
        image = source.convert("RGBA")
        extrema = image.getextrema()
        exact_uniform = all(low == high for low, high in extrema)
        near_uniform = (
            extrema[3][0] == extrema[3][1]
            and all(high - low <= 3 for low, high in extrema[:3])
        )
        if not exact_uniform and not near_uniform:
            return None
        width, height = image.size
        ranges = extrema[:3]
        rgb = tuple(int(round(((low + high) / 2) / 4) * 4) for low, high in ranges)
        red, green, blue = rgb
        alpha = extrema[3][0]
    if alpha == 0:
        color = "transparent"
    elif red == green == blue:
        color = "black" if red < 16 else "white" if red > 239 else f"uniform gray {red}"
    else:
        color = f"uniform color rgb({red},{green},{blue})"
    if exact_uniform:
        return f"TEXT ONLY: Blank solid {color} image with no visible text or diagram content."
    range_text = ", ".join(f"{low}–{high}" for low, high in ranges)
    return (
        f"TEXT ONLY: Blank near-uniform {color} image ({width}×{height} px; "
        f"RGB ranges {range_text}); no visible text or diagram content."
    )


def _save_state(path: Path, state: dict[str, object]) -> None:
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _upsert_batches(store: HybridStore, chunks: list[DocumentChunk]) -> None:
    for start in range(0, len(chunks), EMBED_BATCH_SIZE):
        store.upsert(chunks[start : start + EMBED_BATCH_SIZE])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf-dir", type=Path, default=DEFAULT_PDF_DIR)
    parser.add_argument("--output-name", default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    expected = {
        "DC 2.pdf",
        "DC Unit 3 part 2.pdf",
        "DC NOTES-1.pdf",
        "ANALOG COMMUNICATIONS notes-4-110.pdf",
        "DC Unit 4.pdf",
        "DC Unit 3 Part 1.pdf",
    }
    available = sorted(args.pdf_dir.glob("*.pdf"))
    found = {path.name for path in available}
    if expected - found:
        raise SystemExit(f"Missing source PDFs: {sorted(expected - found)}")
    pdf_paths = [path for path in available if path.name in expected]
    extras = sorted(path.name for path in available if path.name not in expected)
    if extras:
        print(f"Ignoring PDFs outside the six requested sources: {extras}", flush=True)

    base = get_settings()
    output_dir = base.data_dir / args.output_name
    settings = replace(base, data_dir=output_dir)
    store = HybridStore(settings, collection_name=COLLECTION_NAME)
    state_path = output_dir / "per_image_descriptions.json"
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
        entries_by_id = {
            str(item["id"]): item
            for item in state.get("entries", [])
            if str(item.get("file", "")) in expected
        }
        descriptions: dict[str, str] = {}
        for item in entries_by_id.values():
            image_path = str(item["image_path"])
            digest = _image_hash(image_path)
            item["image_sha256"] = digest
            uniform_description = _uniform_image_description(image_path)
            if uniform_description:
                item["description"] = uniform_description
            if item.get("description"):
                descriptions.setdefault(digest, str(item["description"]))
    else:
        descriptions = {}
        entries_by_id: dict[str, dict[str, object]] = {}

    all_chunks: list[DocumentChunk] = []
    page_text: dict[tuple[str, int], str] = {}
    for pdf_path in pdf_paths:
        _, chunks = ingest_pdf(pdf_path, settings)
        all_chunks.extend(chunks)
        by_page: dict[int, list[str]] = {}
        for chunk in chunks:
            if chunk.content_type in {"text", "table"} and chunk.text:
                by_page.setdefault(chunk.page, []).append(chunk.text)
        page_text.update({(pdf_path.name, page): " ".join(parts)[:1800] for page, parts in by_page.items()})

    # The candidate folder may contain records from a prior run that included
    # unrelated PDFs. Remove only rows whose source is outside the requested
    # six files, then regenerate its BM25 sidecar under the candidate lock.
    inventory = store.collection.get(include=["metadatas"])
    unrelated_ids = [
        identifier
        for identifier, metadata in zip(inventory["ids"], inventory["metadatas"])
        if str(metadata.get("source_file", "")) not in expected
    ]
    if unrelated_ids:
        with store._index_lock():
            store._dirty_path.write_text("pending", encoding="ascii")
            store.collection.delete(ids=unrelated_ids)
            store._rebuild_bm25_records()
        print(
            f"Removed {len(unrelated_ids)} records from non-requested PDFs in the candidate only",
            flush=True,
        )

    text_chunks = [chunk for chunk in all_chunks if chunk.content_type != "diagram"]
    existing_text_ids = set(store.collection.get(ids=[chunk.id for chunk in text_chunks])['ids'])
    pending_text = [chunk for chunk in text_chunks if chunk.id not in existing_text_ids]
    _upsert_batches(store, pending_text)
    print(f"Text/table records indexed: {len(text_chunks)} total, {len(pending_text)} new", flush=True)

    diagrams = [chunk for chunk in all_chunks if chunk.content_type == "diagram" and chunk.image_path]
    groups: dict[str, list[DocumentChunk]] = {}
    for chunk in diagrams:
        groups.setdefault(_image_hash(str(chunk.image_path)), []).append(chunk)

    # Refresh descriptions for blank/near-blank extraction artifacts whose old
    # model-generated generic text was saved before the artifact detector ran.
    for digest, group in groups.items():
        blank_description = _uniform_image_description(str(group[0].image_path))
        if blank_description:
            descriptions[digest] = blank_description
            for chunk in group:
                if chunk.id in entries_by_id:
                    entries_by_id[chunk.id]["description"] = blank_description

    # A prior run may have saved a visual hash before it persisted every record
    # sharing that image. Rehydrate all per-image records from the current PDFs.
    for digest, group in groups.items():
        if digest not in descriptions:
            continue
        description = descriptions[digest]
        for chunk in group:
            entries_by_id.setdefault(chunk.id, {
                "id": chunk.id,
                "file": chunk.source_file,
                "page": chunk.page,
                "image_path": chunk.image_path,
                "image_sha256": digest,
                "description": description,
                "status": "described",
            })

    shared_descriptions = {value: key for key, value in descriptions.items()}
    todo = [(digest, group) for digest, group in groups.items() if digest not in descriptions]
    print(
        f"Diagram records: {len(diagrams)}; unique image files: {len(groups)}; "
        f"description batches pending: {len(todo)}",
        flush=True,
    )

    for start in range(0, len(todo), VISION_BATCH_SIZE):
        batch = todo[start : start + VISION_BATCH_SIZE]
        completed: list[tuple[str, list[DocumentChunk], str]] = []
        batch_descriptions: dict[str, str] = {}
        model_batch = [item for item in batch if not _uniform_image_description(str(item[1][0].image_path))]
        try:
            model_texts = describe_diagram_batch(
                [str(group[0].image_path) for _, group in model_batch], settings
            )
        except ValueError as exc:
            print(f"Batch response was not valid JSON; retrying images individually: {exc}", flush=True)
            model_texts = [describe_diagram(str(group[0].image_path), settings) for _, group in model_batch]
        model_by_hash = {digest: value for (digest, _), value in zip(model_batch, model_texts)}
        for digest, group in batch:
            representative = group[0]
            description = _uniform_image_description(str(representative.image_path)) or model_by_hash[digest].strip()
            if not description:
                raise RuntimeError(f"Vision model returned an empty description: {representative.id}")
            prior_hash = shared_descriptions.get(description) or batch_descriptions.get(description)
            if prior_hash and prior_hash != digest:
                description = describe_diagram(
                    str(representative.image_path),
                    settings,
                    additional_instruction=(
                        "Your first description matched a different image. Inspect this image closely and "
                        "name its distinct visible labels, values, components, or text. Do not use a generic "
                        "description. If the pixels genuinely repeat the other image, say so."
                    ),
                ).strip()
                prior_hash = shared_descriptions.get(description) or batch_descriptions.get(description)
            if not description or (prior_hash and prior_hash != digest):
                raise RuntimeError(
                    "Two non-identical images received the same description after a targeted retry; "
                    f"stopping for review: {representative.source_file}, page {representative.page}, "
                    f"{representative.image_path}"
                )
            completed.append((digest, group, description))
            batch_descriptions[description] = digest

        for digest, group, description in completed:
            descriptions[digest] = description
            for chunk in group:
                entry = {
                    "id": chunk.id,
                    "file": chunk.source_file,
                    "page": chunk.page,
                    "image_path": chunk.image_path,
                    "image_sha256": digest,
                    "description": description,
                    "status": "described",
                }
                entries_by_id[chunk.id] = entry
        state = {
            "embedding_model": settings.embedding_model,
            "vision_model": settings.vision_model,
            "collection": COLLECTION_NAME,
            "total_diagram_records": len(diagrams),
            "unique_images": len(groups),
            "completed_unique_images": len(descriptions),
            "entries": list(entries_by_id.values()),
        }
        _save_state(state_path, state)

        enriched = []
        for digest, group, description in completed:
            for chunk in group:
                evidence = page_text.get((chunk.source_file, chunk.page), "")
                text = f"DIAGRAM DESCRIPTION: {description}"
                if evidence:
                    text += f"\n\nPAGE EVIDENCE: {evidence}"
                enriched.append(
                    DocumentChunk(
                        id=chunk.id,
                        text=text,
                        source_file=chunk.source_file,
                        page=chunk.page,
                        content_type="diagram",
                        document_hash=chunk.document_hash,
                        image_path=chunk.image_path,
                    )
                )
        existing_ids = set(store.collection.get(ids=[chunk.id for chunk in enriched])['ids'])
        _upsert_batches(store, [chunk for chunk in enriched if chunk.id not in existing_ids])
        shared_descriptions.update(batch_descriptions)
        print(
            f"Saved image batch {start // VISION_BATCH_SIZE + 1}: "
            f"{min(start + len(batch), len(todo))}/{len(todo)} unique descriptions; "
            f"indexed {len(enriched)} image records",
            flush=True,
        )

    missing = [chunk for chunk in diagrams if chunk.id not in entries_by_id]
    if missing:
        raise RuntimeError(f"Description inventory is incomplete: {len(missing)} images remain")
    # Recover safely if a prior run saved a completed batch JSON file but was
    # interrupted before writing that batch to Chroma.
    indexed_diagrams = store.collection.get(
        ids=[chunk.id for chunk in diagrams], include=["documents"]
    )
    indexed_text = dict(zip(indexed_diagrams["ids"], indexed_diagrams["documents"]))
    pending_diagrams = []
    for chunk in diagrams:
        description = descriptions[_image_hash(str(chunk.image_path))]
        evidence = page_text.get((chunk.source_file, chunk.page), "")
        expected_text = f"DIAGRAM DESCRIPTION: {description}"
        if evidence:
            expected_text += f"\n\nPAGE EVIDENCE: {evidence}"
        if indexed_text.get(chunk.id) != expected_text:
            pending_diagrams.append(chunk)
    if pending_diagrams:
        enriched_pending = []
        for chunk in pending_diagrams:
            digest = _image_hash(str(chunk.image_path))
            description = descriptions[digest]
            evidence = page_text.get((chunk.source_file, chunk.page), "")
            text = f"DIAGRAM DESCRIPTION: {description}"
            if evidence:
                text += f"\n\nPAGE EVIDENCE: {evidence}"
            enriched_pending.append(
                DocumentChunk(
                    id=chunk.id,
                    text=text,
                    source_file=chunk.source_file,
                    page=chunk.page,
                    content_type="diagram",
                    document_hash=chunk.document_hash,
                    image_path=chunk.image_path,
                )
            )
        for start in range(0, len(enriched_pending), EMBED_BATCH_SIZE):
            store.upsert(enriched_pending[start : start + EMBED_BATCH_SIZE], overwrite=True)
        print(f"Reconciled {len(enriched_pending)} described diagram records into Chroma", flush=True)
    _save_state(
        state_path,
        {
            "embedding_model": settings.embedding_model,
            "vision_model": settings.vision_model,
            "collection": COLLECTION_NAME,
            "total_diagram_records": len(diagrams),
            "unique_images": len(groups),
            "completed_unique_images": len(descriptions),
            "entries": list(entries_by_id.values()),
        },
    )
    records = store._load_bm25_records()
    indexed_ids = set(store.collection.get()['ids'])
    if len(indexed_ids) != len(all_chunks):
        raise RuntimeError(f"Candidate index has {len(indexed_ids)} records, expected {len(all_chunks)}")
    print(
        f"Candidate ready: collection={COLLECTION_NAME}; records={len(records)}; "
        f"diagram records={len(diagrams)}; data_dir={output_dir}",
        flush=True,
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    main()
