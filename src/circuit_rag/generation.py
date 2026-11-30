from __future__ import annotations

import base64
from pathlib import Path
import re

from .config import Settings
from .models import RetrievedChunk, source_label
from .ollama import chat
from .retrieval import relevant_diagrams, relevant_table_images


INSUFFICIENT_EVIDENCE = "I don't have enough retrieved evidence in the indexed documents to answer that question."


def answer_question(
    question: str,
    evidence: list[RetrievedChunk],
    settings: Settings,
    temperature: float = 0.0,
    audit: dict[str, object] | None = None,
) -> str:
    if not evidence:
        if audit is not None:
            audit.update({"raw_model_answer": "", "guard_reason": "no_retrieved_evidence"})
        return INSUFFICIENT_EVIDENCE
    # Do not answer equipment-specific questions if the requested identifier
    # is absent from the retrieved evidence (for example, a part number).
    evidence_text = "\n".join(item.chunk.text for item in evidence).lower()
    identifiers = [
        token
        for token in re.findall(r"\b[a-z0-9-]{3,}\b", question.lower())
        if any(character.isdigit() for character in token)
    ]
    if any(identifier not in evidence_text for identifier in identifiers):
        if audit is not None:
            audit.update({"raw_model_answer": "", "guard_reason": "requested_identifier_missing"})
        return INSUFFICIENT_EVIDENCE
    context = "\n\n".join(
        f"SOURCE [{source_label(item.chunk)}] (content type: {item.chunk.content_type})\n{item.chunk.text}"
        for item in evidence
    )
    images: list[str] = []
    answer_images = [*relevant_diagrams(question, evidence), *relevant_table_images(question, evidence)]
    seen_paths: set[str] = set()
    for item in answer_images:
        path = item.chunk.image_path
        if path and path not in seen_paths and Path(path).is_file():
            seen_paths.add(path)
            images.append(base64.b64encode(Path(path).read_bytes()).decode("ascii"))

    answer = chat(
        settings.answer_model,
        [
            {
                "role": "system",
                "content": (
                    "Answer only from the retrieved evidence. Begin with a short direct answer. Use clear "
                    "Markdown headings and concise bullets for steps or lists. When the question asks for "
                    "tabular data or a comparison, use a Markdown table and preserve the values and labels "
                    "supported by the evidence. Never output raw OCR fragments or broken formatting. "
                    "Every factual sentence, bullet, and table row must include a citation in the provided "
                    "[filename, p. N] form; verify citations before responding. A citation must contain "
                    "only the filename and page inside the brackets; never add a content type or the word "
                    "diagram inside the citation. "
                    "When a retrieved diagram supports the answer, refer to it briefly and cite its page. "
                    "Do not discuss reference books, retrieval, or source documents unless the question asks for them. "
                    "If evidence is incomplete or does not contain the requested fact, say so plainly and "
                    "state only what the evidence supports. Never fill gaps with guesses. "
                    f"If evidence does not support an answer, respond exactly: {INSUFFICIENT_EVIDENCE} "
                    "Do not use outside knowledge."
                ),
            },
            {"role": "user", "content": f"Question: {question}\n\nRetrieved evidence:\n{context}", "images": images},
        ],
        settings,
        temperature=temperature,
        max_tokens=600,
    )
    if audit is not None:
        audit["raw_model_answer"] = answer
    # The local model sometimes prefixes a valid citation with "citation:".
    # Normalize that small formatting variation before checking the source.
    answer = re.sub(
        r"\[\s*citation:\s*([^,\]]+),\s*p\.\s*(\d+)\s*\]",
        r"[\1, p. \2]",
        answer,
        flags=re.IGNORECASE,
    )
    citations = re.findall(r"\[([^\],]+),\s*p\.\s*(\d+)\]", answer, flags=re.IGNORECASE)
    unique_evidence_sources = {
        (Path(item.chunk.source_file).name, item.chunk.page) for item in evidence
    }
    if not citations and answer.strip() != INSUFFICIENT_EVIDENCE and len(unique_evidence_sources) == 1:
        filename, page = next(iter(unique_evidence_sources))
        answer = f"{answer.rstrip()}\n\nSource: [{filename}, p. {page}]"
        citations = [(filename, str(page))]
    allowed_sources = {(Path(item.chunk.source_file).name, item.chunk.page) for item in evidence}
    source_by_stem = {Path(name).stem.casefold(): name for name, _ in allowed_sources}
    normalized_citations = []
    for filename, page in citations:
        exact_name = Path(filename.strip()).name
        canonical_name = next(
            (name for name, _ in allowed_sources if name.casefold() == exact_name.casefold()),
            source_by_stem.get(Path(exact_name).stem.casefold(), exact_name),
        )
        normalized_citations.append((filename, page, canonical_name))
    for original, page, canonical in normalized_citations:
        if original.strip() != canonical:
            answer = answer.replace(f"[{original}, p. {page}]", f"[{canonical}, p. {page}]")
    citations = [(canonical, page) for _, page, canonical in normalized_citations]
    if not citations:
        if audit is not None:
            audit["guard_reason"] = "model_answer_missing_citation"
        return INSUFFICIENT_EVIDENCE
    invalid = [
        (filename.strip(), int(page))
        for filename, page in citations
        if (filename.strip(), int(page)) not in allowed_sources
    ]
    if invalid:
        if audit is not None:
            audit["guard_reason"] = f"citation_not_in_retrieved_evidence:{invalid}"
        return INSUFFICIENT_EVIDENCE
    if audit is not None:
        audit["guard_reason"] = "accepted"
    return answer
