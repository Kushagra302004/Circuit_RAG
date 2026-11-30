from __future__ import annotations

import json
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path

import chromadb
from rank_bm25 import BM25Okapi

from .config import Settings
from .models import DocumentChunk, RetrievedChunk
from .ollama import embed


def tokenize(value: str) -> list[str]:
    return re.findall(r"[a-zA-Z0-9_+-]+", value.lower())


class HybridStore:
    BM25_VERSION = "1"

    def __init__(self, settings: Settings, collection_name: str | None = None) -> None:
        self.settings = settings
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(settings.chroma_dir))
        self.collection = self.client.get_or_create_collection(
            name=collection_name or settings.collection_name, metadata={"hnsw:space": "cosine"}
        )

    @contextmanager
    def _index_lock(self):
        lock_path = self.settings.data_dir / ".index.lock"
        with lock_path.open("a+b") as lock_file:
            lock_file.seek(0, os.SEEK_END)
            if lock_file.tell() == 0:
                lock_file.write(b"\0")
                lock_file.flush()
            if os.name == "nt":
                import msvcrt

                while True:
                    try:
                        lock_file.seek(0)
                        msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        time.sleep(0.05)
                try:
                    yield
                finally:
                    lock_file.seek(0)
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def has_document(self, document_hash: str) -> bool:
        return bool(self.collection.get(where={"document_hash": document_hash}, limit=1)["ids"])

    def _embed(self, texts: list[str]) -> list[list[float]]:
        return embed(texts, self.settings)

    def embed_queries(self, queries: list[str]) -> list[list[float]]:
        """Embed a query batch in one request using the configured index model."""
        return self._embed(queries)

    def upsert(self, chunks: list[DocumentChunk], *, overwrite: bool = False) -> int:
        if not chunks:
            return 0
        embeddings = self._embed([chunk.text for chunk in chunks])
        with self._index_lock():
            records = self._load_bm25_records_locked()
            existing = set(self.collection.get(ids=[chunk.id for chunk in chunks])["ids"])
            selected = [
                (chunk, embedding)
                for chunk, embedding in zip(chunks, embeddings)
                if overwrite or chunk.id not in existing
            ]
            if not selected:
                return 0

            new_chunks = [item[0] for item in selected]
            self._dirty_path.write_text("pending", encoding="ascii")
            self.collection.upsert(
                ids=[chunk.id for chunk in new_chunks],
                documents=[chunk.text for chunk in new_chunks],
                metadatas=[chunk.metadata() for chunk in new_chunks],
                embeddings=[item[1] for item in selected],
            )
            updates = {chunk.id: self._record(chunk) for chunk in new_chunks}
            records = [updates.pop(str(record["id"]), record) for record in records]
            records.extend(updates.values())
            self._write_bm25_records(records)
            self._dirty_path.unlink(missing_ok=True)
            return len(new_chunks)

    def _record(self, chunk: DocumentChunk) -> dict[str, object]:
        return {"id": chunk.id, "text": chunk.text, "metadata": chunk.metadata()}

    @property
    def _dirty_path(self) -> Path:
        return self.settings.data_dir / ".bm25_dirty"

    @property
    def _version_path(self) -> Path:
        return self.settings.data_dir / ".bm25_version"

    def _write_bm25_records(self, records: list[dict[str, object]]) -> None:
        temporary_path = self.settings.bm25_path.with_suffix(".json.tmp")
        temporary_path.write_text(json.dumps(records, indent=2), encoding="utf-8")
        os.replace(temporary_path, self.settings.bm25_path)

    def _rebuild_bm25_records(self) -> list[dict[str, object]]:
        records: list[dict[str, object]] = []
        offset = 0
        while True:
            batch = self.collection.get(
                limit=1000,
                offset=offset,
                include=["documents", "metadatas"],
            )
            ids = batch["ids"]
            records.extend(
                {"id": identifier, "text": text, "metadata": metadata}
                for identifier, text, metadata in zip(ids, batch["documents"], batch["metadatas"])
            )
            if len(ids) < 1000:
                break
            offset += len(ids)
        self._write_bm25_records(records)
        self._version_path.write_text(self.BM25_VERSION, encoding="ascii")
        self._dirty_path.unlink(missing_ok=True)
        return records

    def _load_bm25_records_locked(self) -> list[dict[str, object]]:
        needs_rebuild = (
            self._dirty_path.exists()
            or not self.settings.bm25_path.exists()
            or not self._version_path.exists()
            or self._version_path.read_text(encoding="ascii") != self.BM25_VERSION
        )
        if not needs_rebuild:
            try:
                return json.loads(self.settings.bm25_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                pass
        return self._rebuild_bm25_records()

    def _load_bm25_records(self) -> list[dict[str, object]]:
        with self._index_lock():
            return self._load_bm25_records_locked()

    @staticmethod
    def _to_chunk(identifier: str, text: str, metadata: dict[str, object]) -> DocumentChunk:
        return DocumentChunk(
            id=identifier,
            text=text,
            source_file=str(metadata["source_file"]),
            page=int(metadata["page"]),
            content_type=str(metadata["content_type"]),
            document_hash=str(metadata["document_hash"]),
            image_path=str(metadata["image_path"]) if metadata.get("image_path") else None,
        )

    @staticmethod
    def _matches(
        metadata: dict[str, object],
        content_type: str | None,
        source_file: str | None,
        page_start: int | None,
        page_end: int | None,
    ) -> bool:
        page = int(metadata["page"])
        return (
            (not content_type or metadata["content_type"] == content_type)
            and (not source_file or metadata["source_file"] == source_file)
            and (page_start is None or page >= page_start)
            and (page_end is None or page <= page_end)
        )

    def source_files(self) -> list[str]:
        return sorted({str(item["metadata"]["source_file"]) for item in self._load_bm25_records()})

    def dense_search(
        self,
        query: str,
        limit: int,
        content_type: str | None = None,
        source_file: str | None = None,
        page_start: int | None = None,
        page_end: int | None = None,
        query_embedding: list[float] | None = None,
    ) -> list[RetrievedChunk]:
        record_count = self.collection.count()
        if not record_count:
            return []
        conditions: list[dict[str, object]] = []
        if content_type:
            conditions.append({"content_type": content_type})
        if source_file:
            conditions.append({"source_file": source_file})
        if page_start is not None and page_end is not None and page_start == page_end:
            conditions.append({"page": page_start})
        else:
            if page_start is not None:
                conditions.append({"page": {"$gte": page_start}})
            if page_end is not None:
                conditions.append({"page": {"$lte": page_end}})
        where = conditions[0] if len(conditions) == 1 else {"$and": conditions} if conditions else None
        result = self.collection.query(
            query_embeddings=[query_embedding] if query_embedding is not None else self._embed([query]),
            # Multiple image records can share one page-level description.
            # Fetch extra candidates so page de-duplication does not shrink k.
            n_results=min(limit * 3, record_count),
            where=where,
        )
        ids = result.get("ids", [[]])[0]
        documents = result.get("documents", [[]])[0]
        metadata = result.get("metadatas", [[]])[0]
        distances = result.get("distances", [[]])[0]
        results: list[RetrievedChunk] = []
        seen_diagram_pages: set[tuple[str, int]] = set()
        for identifier, text, item_metadata, distance in zip(ids, documents, metadata, distances):
            chunk = self._to_chunk(identifier, text, item_metadata)
            if chunk.content_type == "diagram":
                page_key = (chunk.source_file, chunk.page)
                if page_key in seen_diagram_pages:
                    continue
                seen_diagram_pages.add(page_key)
            results.append(RetrievedChunk(chunk, 1 - float(distance)))
            if len(results) >= limit:
                break
        return results

    def bm25_search(
        self,
        query: str,
        limit: int,
        content_type: str | None = None,
        source_file: str | None = None,
        page_start: int | None = None,
        page_end: int | None = None,
    ) -> list[RetrievedChunk]:
        records = [
            record
            for record in self._load_bm25_records()
            if self._matches(dict(record["metadata"]), content_type, source_file, page_start, page_end)
        ]
        if not records:
            return []
        index = BM25Okapi([tokenize(str(record["text"])) for record in records])
        scores = index.get_scores(tokenize(query))
        ranked = sorted(enumerate(scores), key=lambda item: item[1], reverse=True)
        results: list[RetrievedChunk] = []
        seen_diagram_pages: set[tuple[str, int]] = set()
        for i, score in ranked:
            if score <= 0:
                continue
            record = records[i]
            metadata = dict(record["metadata"])
            if metadata["content_type"] == "diagram":
                page_key = (str(metadata["source_file"]), int(metadata["page"]))
                if page_key in seen_diagram_pages:
                    continue
                seen_diagram_pages.add(page_key)
            results.append(
                RetrievedChunk(
                    self._to_chunk(str(record["id"]), str(record["text"]), metadata),
                    float(score),
                )
            )
            if len(results) >= limit:
                break
        return results
