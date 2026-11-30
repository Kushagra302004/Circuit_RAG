from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DocumentChunk:
    id: str
    text: str
    source_file: str
    page: int
    content_type: str
    document_hash: str
    image_path: str | None = None

    def metadata(self) -> dict[str, str | int]:
        data: dict[str, str | int] = {
            "source_file": self.source_file,
            "page": self.page,
            "content_type": self.content_type,
            "document_hash": self.document_hash,
        }
        if self.image_path:
            data["image_path"] = self.image_path
        return data


@dataclass(frozen=True)
class RetrievedChunk:
    chunk: DocumentChunk
    score: float


def source_label(chunk: DocumentChunk) -> str:
    return f"{Path(chunk.source_file).name}, p. {chunk.page}"
