"""Run eval_questions.json through the same retrieval, answer, and diagram paths as app.py."""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import time
from dataclasses import replace
from pathlib import Path

from src.circuit_rag.config import get_settings
from src.circuit_rag.generation import INSUFFICIENT_EVIDENCE, answer_question
from src.circuit_rag.models import RetrievedChunk
from src.circuit_rag.retrieval import focus_answer_evidence, relevant_diagrams, relevant_table_images, retrieve
from src.circuit_rag.storage import HybridStore


ROOT = Path(__file__).resolve().parent
QUESTIONS = ROOT / "eval_questions.json"


def _expected_pages(row: dict[str, object]) -> set[tuple[str, int]]:
    return {
        (str(source["file"]), int(page))
        for source in row.get("expected_sources", [])
        for page in source.get("pages", [])
        if source.get("file")
    }


def _expected_diagram_pages(row: dict[str, object]) -> set[tuple[str, int]]:
    sources = row.get("expected_diagram_sources") or row.get("expected_sources", [])
    return {
        (str(source["file"]), int(page))
        for source in sources
        for page in source.get("pages", [])
        if source.get("file")
    }


def _pages(items: list[RetrievedChunk]) -> list[dict[str, object]]:
    return [
        {
            "file": item.chunk.source_file,
            "page": item.chunk.page,
            "type": item.chunk.content_type,
            "score": round(float(item.score), 6),
            "image_path": item.chunk.image_path,
        }
        for item in items
    ]


def _answer_source_check(answer: str, evidence: list[RetrievedChunk], expected: set[tuple[str, int]]) -> bool:
    citations = re.findall(r"\[([^\],]+),\s*p\.\s*(\d+)\]", answer, flags=re.IGNORECASE)
    allowed = {(item.chunk.source_file, item.chunk.page) for item in evidence}
    cited = {(name.strip(), int(page)) for name, page in citations}
    return bool(cited) and cited <= allowed and cited <= expected


def _save_progress(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    os.replace(temporary, path)


def run() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--collection", default="electronics_documents")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--label", default="index")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--ids", nargs="*", help="Optionally evaluate only these question IDs")
    args = parser.parse_args()

    questions = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    if args.ids:
        selected_ids = set(args.ids)
        questions = [question for question in questions if question["id"] in selected_ids]
    settings = replace(get_settings(), data_dir=args.data_dir)
    store = HybridStore(settings, collection_name=args.collection)
    rows: list[dict[str, object]] = []
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.resume and args.output.exists():
        with args.output.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
    completed_ids = {str(row["id"]) for row in rows}
    for number, question in enumerate(questions, 1):
        if question["id"] in completed_ids:
            print(f"{args.label} {number}/{len(questions)} {question['id']}: already saved", flush=True)
            continue
        started = time.perf_counter()
        expected = _expected_pages(question)
        hybrid_evidence = retrieve(question["question"], store, settings)[: settings.final_limit]
        evidence = list(hybrid_evidence)
        diagram_candidates = retrieve(
            question["question"], store, settings, content_type="diagram", limit=max(settings.final_limit, 12)
        )
        diagrams = relevant_diagrams(question["question"], diagram_candidates)
        table_images = relevant_table_images(question["question"], [*hybrid_evidence, *diagram_candidates])
        evidence = [item for item in evidence if item.chunk.content_type != "diagram"]
        seen = {item.chunk.id for item in evidence}
        evidence.extend(item for item in [*diagrams, *table_images] if item.chunk.id not in seen)
        evidence = focus_answer_evidence(evidence, diagrams, table_images)
        answer_trace: dict[str, object] = {}
        answer = answer_question(question["question"], evidence, settings, audit=answer_trace)
        retrieved_pages = [(item.chunk.source_file, item.chunk.page) for item in hybrid_evidence]
        diagram_pages = [(item.chunk.source_file, item.chunk.page) for item in diagrams]
        expected_retrieved = expected & set(retrieved_pages)
        diagram_expected = bool(question.get("diagram_expected"))
        expected_diagram_pages = _expected_diagram_pages(question) if diagram_expected else set()
        expected_diagrams = expected_diagram_pages & set(diagram_pages)
        citation_ok = _answer_source_check(answer, evidence, expected) if expected else "not applicable"
        is_out_of_scope = question["category"] == "not_in_pdfs"
        honest = (answer.strip() == INSUFFICIENT_EVIDENCE) if is_out_of_scope else "not scored"
        diagram_retrieval_top1 = (
            bool(diagram_candidates and
                 (diagram_candidates[0].chunk.source_file, diagram_candidates[0].chunk.page) in expected)
            if diagram_expected else "not applicable"
        )
        diagram_retrieval_top5 = bool(expected & {
            (item.chunk.source_file, item.chunk.page) for item in diagram_candidates[:5]
        }) if diagram_expected else "not applicable"
        output = {
            "index_label": args.label,
            "question": question,
            "answer": answer,
            "retrieval_top5": _pages(hybrid_evidence),
            "answer_evidence": _pages(evidence),
            "diagram_candidates": _pages(diagram_candidates),
            "displayed_diagrams": _pages(diagrams),
            "answer_table_images": _pages(table_images),
            "answer_trace": answer_trace,
            "retrieval_top1_hit": bool(retrieved_pages and retrieved_pages[0] in expected),
            "retrieval_top5_hit": bool(expected_retrieved),
            "diagram_retrieval_top1_hit": diagram_retrieval_top1,
            "diagram_retrieval_top5_hit": diagram_retrieval_top5,
            "diagram_expected_pages_found": [list(x) for x in sorted(expected_diagrams)],
            "diagram_expected_page_count": len(expected_diagram_pages),
            "diagram_extra_pages": [list(x) for x in sorted(set(diagram_pages) - expected_diagram_pages)],
            "citation_source_check": citation_ok,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
        }
        rows.append(
            {
                "index": args.label,
                "id": question["id"],
                "category": question["category"],
                "question": question["question"],
                "expected_sources": json.dumps(question["expected_sources"], ensure_ascii=False),
                "top1_hit": output["retrieval_top1_hit"],
                "top5_hit": output["retrieval_top5_hit"],
                "diagram_top1_hit": diagram_retrieval_top1,
                "diagram_top5_hit": diagram_retrieval_top5,
                "diagram_expected": diagram_expected,
                "diagram_shown": bool(diagrams),
                "diagram_expected_pages_found": json.dumps(output["diagram_expected_pages_found"]),
                "diagram_extra_pages": json.dumps(output["diagram_extra_pages"]),
                "source_citations_valid": citation_ok,
                "correct": "manual review required",
                "format": "manual review required",
                "diagram_relevant": "manual review required",
                "honest_absence": honest,
                "answer": answer,
                "full_output": json.dumps(output, ensure_ascii=False),
            }
        )
        _save_progress(args.output, rows)
        completed_ids.add(question["id"])
        print(
            f"{args.label} {number}/{len(questions)} {question['id']}: "
            f"top5={'hit' if output['retrieval_top5_hit'] else 'miss'} "
            f"diagrams={len(diagrams)} elapsed={output['elapsed_seconds']:.1f}s",
            flush=True,
        )

    in_scope = [row for row in rows if row.get("category") != "not_in_pdfs"]
    top1 = sum(str(row["top1_hit"]).casefold() == "true" for row in in_scope)
    top5 = sum(str(row["top5_hit"]).casefold() == "true" for row in in_scope)
    print(f"{args.label} retrieval totals (in-scope): top1={top1}/{len(in_scope)} top5={top5}/{len(in_scope)}", flush=True)
    print(f"Saved full outputs to {args.output}", flush=True)


if __name__ == "__main__":
    run()
