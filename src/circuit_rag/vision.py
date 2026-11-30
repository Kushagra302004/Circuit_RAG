from __future__ import annotations

import base64
import io
import json
from pathlib import Path
import re

from PIL import Image

from .config import Settings
from .ollama import chat


def describe_diagram(
    image_path: str, settings: Settings, additional_instruction: str | None = None
) -> str:
    encoded = _encode_image(image_path)
    return chat(
        settings.vision_model,
        [
            {
                "role": "system",
                "content": (
                    "Describe this exact extracted PDF image for retrieval in 1-3 sentences, at most 55 words. "
                    "Begin with exactly one type label: DIAGRAM:, TEXT ONLY:, TABLE:, or CHART:. "
                    "If the pixels show only paragraphs, labels, formula text, or a table with no graphical "
                    "apparatus, choose TEXT ONLY: or TABLE:. Do not call prose a diagram just because it "
                    "describes one; the words 'block diagram' inside a paragraph do not count. Choose DIAGRAM: "
                    "only when lines, boxes, arrows, circuit symbols, or a comparable schematic are visibly "
                    "drawn in the image itself. For diagrams, "
                    "name visible blocks/components and their connections or signal flow. For tables/charts, "
                    "name the subject, labels, and visible values. For text-only images, summarize the visible "
                    "topic and say no diagram is shown. Only report legible details; state uncertainty "
                    "instead of guessing. Do not reuse a page-level caption."
                ),
            },
            {
                "role": "user",
                "content": "Describe this image. " + (additional_instruction or ""),
                "images": [encoded],
            },
        ],
        settings,
        max_tokens=100,
    )


def describe_diagram_batch(image_paths: list[str], settings: Settings) -> list[str]:
    """Describe a small ordered image batch in one vision call for faster indexing."""
    if not image_paths:
        return []
    if len(image_paths) == 1:
        return [describe_diagram(image_paths[0], settings)]
    images = [_encode_image(path) for path in image_paths]
    response = chat(
        settings.vision_model,
        [
            {
                "role": "system",
                "content": (
                    "Describe every attached image independently. Return JSON only as an array of objects "
                    "with integer image_index (starting at 0) and description. Each description must be "
                    "1-3 sentences and at most 55 words, beginning with exactly one type label: DIAGRAM:, "
                    "TEXT ONLY:, TABLE:, or CHART:. If pixels show only paragraphs, labels, formula text, "
                    "or a table with no graphical apparatus, choose TEXT ONLY: or TABLE:. Do not call prose a "
                    "diagram just because it describes one; the words 'block diagram' in a paragraph do not count. "
                    "Choose DIAGRAM: only when lines, boxes, arrows, circuit symbols, or a comparable schematic "
                    "are visibly drawn in the image itself. For diagrams name visible "
                    "blocks/components and connections or signal flow. For tables/charts name the subject, "
                    "labels, and visible values. For text-only images summarize the topic and say no diagram "
                    "is shown. Use legible details only; do not guess or reuse another image's description."
                ),
            },
            {
                "role": "user",
                "content": f"Describe these {len(images)} images in their attached order, separately.",
                "images": images,
            },
        ],
        settings,
        max_tokens=100 * len(images),
    )
    normalized = response.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", normalized, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        normalized = fenced.group(1)
    parsed = json.loads(normalized)
    if not isinstance(parsed, list) or len(parsed) != len(images):
        raise ValueError("Vision model returned the wrong number of per-image descriptions.")
    by_index = {}
    for item in parsed:
        if not isinstance(item, dict) or not isinstance(item.get("image_index"), int):
            raise ValueError("Vision model returned a malformed per-image description.")
        by_index[item["image_index"]] = str(item.get("description", "")).strip()
    if set(by_index) != set(range(len(images))) or any(not value for value in by_index.values()):
        raise ValueError("Vision model returned missing or empty per-image descriptions.")
    return [by_index[index] for index in range(len(images))]


def _encode_image(image_path: str) -> str:
    image = Path(image_path)
    with Image.open(image) as source:
        source.thumbnail((1400, 1400))
        buffer = io.BytesIO()
        source.convert("RGB").save(buffer, format="JPEG", quality=85, optimize=True)
    return base64.b64encode(buffer.getvalue()).decode("ascii")
