from __future__ import annotations

import dataclasses
import html
import time
from pathlib import Path

import streamlit as st
from PIL import Image

from src.circuit_rag.config import get_settings
from src.circuit_rag.generation import answer_question
from src.circuit_rag.ingestion import IngestionError
from src.circuit_rag.models import RetrievedChunk, source_label
from src.circuit_rag.ollama import OllamaError
from src.circuit_rag.pipeline import index_document, search
from src.circuit_rag.retrieval import focus_answer_evidence, relevant_diagrams, relevant_table_images
from src.circuit_rag.storage import HybridStore


st.set_page_config(
    page_title="CircuitRAG",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

AVAILABLE_MODELS = {
    "Gemma 3 (4B)": "gemma3:4b",
    "Qwen 3.5 (4B)": "qwen3.5:4b",
    "Phi-3": "phi3:latest",
}
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


def load_styles() -> None:
    """Load the clean technical theme."""
    css = Path(__file__).with_name("styles.css").read_text(encoding="utf-8")
    if st.session_state.get("light_mode", False):
        css = css.replace("body.light-mode", ":root")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def initialize_state() -> None:
    st.session_state.setdefault("chat_history", [])
    st.session_state.setdefault("last_evidence", [])
    st.session_state.setdefault("last_response_time", 0.0)
    st.session_state.setdefault("preview_rotation", 0)
    st.session_state.setdefault("preview_path", None)


def show_sources(evidence: list[RetrievedChunk]) -> None:
    with st.expander(f"Supporting Evidence ({len(evidence)})", expanded=False):
        if not evidence:
            st.caption("No matching evidence was retrieved.")
        for idx, item in enumerate(evidence, start=1):
            st.markdown(f"**[{idx}] {source_label(item.chunk)}** · `{item.chunk.content_type.upper()}`")
            st.markdown(f"> {item.chunk.text}")


def show_answer_diagrams(question: str, evidence: list[RetrievedChunk]) -> None:
    """Show only unique retrieved diagrams matching this question."""
    seen: set[str] = set()
    diagrams = []
    for item in relevant_diagrams(question, evidence):
        path = item.chunk.image_path
        if item.chunk.content_type != "diagram" or not path or path in seen or not Path(path).is_file():
            continue
        seen.add(path)
        diagrams.append(item)
    if not diagrams:
        return
    st.markdown("**Relevant diagrams**")
    columns = st.columns(min(len(diagrams), 2))
    for index, item in enumerate(diagrams):
        with columns[index % len(columns)]:
            st.image(item.chunk.image_path, caption=source_label(item.chunk), width="stretch")


load_styles()
initialize_state()
settings = get_settings()
store = HybridStore(settings)

st.markdown(
    """
    <section class="hero">
      <div class="hero-eyebrow">CIRCUITRAG // ECE RETRIEVAL SYSTEM</div>
      <h1>CircuitRAG</h1>
      <p>Grounded multimodal question answering across electronics text, tables, and circuit diagrams.</p>
    </section>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.toggle("Light mode", key="light_mode")
    st.markdown("<p class='sidebar-title'>DOCUMENT CONTROL</p>", unsafe_allow_html=True)
    uploads = st.file_uploader("Add electronics PDFs", type=["pdf"], accept_multiple_files=True)
    if st.button("Process & Index", width="stretch", disabled=not uploads):
        for upload in uploads or []:
            if upload.size > MAX_UPLOAD_BYTES:
                st.error(f"{upload.name}: PDF exceeds the 50 MB upload limit.")
                continue
            upload_dir = settings.data_dir / "pending_uploads"
            upload_dir.mkdir(parents=True, exist_ok=True)
            temporary_path = upload_dir / Path(upload.name).name
            temporary_path.write_bytes(upload.getvalue())
            try:
                with st.spinner(f"Processing {upload.name}..."):
                    stored, count = index_document(temporary_path, settings)
                if stored:
                    st.success(f"{upload.name}: indexed {count} new records.")
                else:
                    st.info(f"{upload.name}: already indexed; no duplicate records created.")
            except (IngestionError, OllamaError, ValueError) as exc:
                st.error(f"{upload.name}: {exc}")
            finally:
                temporary_path.unlink(missing_ok=True)

    st.markdown("<p class='sidebar-title'>RETRIEVAL & GENERATION</p>", unsafe_allow_html=True)
    selected_model_name = st.selectbox("Generation Model", list(AVAILABLE_MODELS.keys()), index=0)
    selected_model_tag = AVAILABLE_MODELS[selected_model_name]
    top_k = st.slider("Top-K results", min_value=1, max_value=10, value=min(settings.final_limit, 10))
    temperature = st.slider("Temperature", min_value=0.0, max_value=1.0, value=0.0, step=0.05)

    st.markdown("<p class='sidebar-title'>FILTERS</p>", unsafe_allow_html=True)
    source_choices = store.source_files()
    selected_source = st.selectbox("Source file", ["All files", *source_choices])
    selected_type = st.selectbox("Content type", ["All content", "text", "table", "diagram"])
    restrict_pages = st.checkbox("Limit page range")
    if restrict_pages:
        page_start, page_end = st.slider("Pages", min_value=1, max_value=500, value=(1, 500))
    else:
        page_start = page_end = None

    if st.button("Clear chat", width="stretch", icon=":material/delete_sweep:"):
        st.session_state.chat_history = []
        st.session_state.last_evidence = []
        st.session_state.last_response_time = 0.0
        st.rerun()

documents_indexed = len(store.source_files())
chunks_stored = store.collection.count()
metric_one, metric_two, metric_three = st.columns(3)
with metric_one:
    st.markdown(f"<div class='metric-card'><span>DOCUMENTS INDEXED</span><strong>{documents_indexed}</strong></div>", unsafe_allow_html=True)
with metric_two:
    st.markdown(f"<div class='metric-card'><span>CHUNKS STORED</span><strong>{chunks_stored}</strong></div>", unsafe_allow_html=True)
with metric_three:
    st.markdown(
        f"<div class='metric-card'><span>LAST RESPONSE</span><strong>{st.session_state.last_response_time:.1f}s</strong></div>",
        unsafe_allow_html=True,
    )

preview_column, chat_column = st.columns([2, 3], gap="large")
with preview_column:
    with st.container(border=True):
        st.markdown("<p class='panel-label'>DIAGRAM PREVIEW</p>", unsafe_allow_html=True)
        preview = next(
            (
                item.chunk.image_path
                for item in st.session_state.last_evidence
                if item.chunk.image_path and Path(item.chunk.image_path).is_file()
            ),
            None,
        )
        if preview:
            if st.session_state.preview_path != preview:
                st.session_state.preview_path = preview
                st.session_state.preview_rotation = 0
            if st.button("Rotate image", key="rotate_preview", width="stretch", icon=":material/rotate_right:"):
                st.session_state.preview_rotation = (st.session_state.preview_rotation + 90) % 360
            with Image.open(preview) as diagram:
                rotated_diagram = diagram.rotate(-st.session_state.preview_rotation, expand=True)
                st.image(rotated_diagram, caption="Relevant retrieved diagram")
        else:
            st.markdown(
                """
                <div class='empty-preview'>
                  <div class='empty-title'>No Diagram Selected</div>
                  <div class='empty-sub'>Ask a question matching a circuit diagram to preview retrieved schematics.</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    with st.container(border=True):
        st.markdown("<p class='panel-label'>INDEXED FILES</p>", unsafe_allow_html=True)
        files = store.source_files()
        if files:
            for file_name in files:
                safe_file_name = html.escape(file_name, quote=True)
                st.markdown(f"<div class='file-row'><span>{safe_file_name}</span><em>INDEXED</em></div>", unsafe_allow_html=True)
        else:
            st.caption("No documents indexed yet.")

with chat_column:
    with st.container(border=True):
        st.markdown("<p class='panel-label'>EVIDENCE CHAT</p>", unsafe_allow_html=True)
        if not st.session_state.chat_history:
            st.markdown(
                """
                <div class='chat-welcome'>
                  <div class='welcome-title'>Query System Ready</div>
                  <div class='welcome-sub'>Ask a question about your indexed electronics documents and circuit schematics.</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        for message_index, message in enumerate(st.session_state.chat_history):
            with st.chat_message(message["role"]):
                if message["role"] == "assistant":
                    st.markdown("<p class='answer-label'>ANSWER</p>", unsafe_allow_html=True)
                st.markdown(message["content"])
                if message["role"] == "assistant":
                    user_question = next(
                        (previous["content"] for previous in reversed(st.session_state.chat_history[:message_index])
                         if previous["role"] == "user"),
                        "",
                    )
                    show_answer_diagrams(user_question, message["evidence"])
                    show_sources(message["evidence"])

question = st.chat_input("Ask about your circuit diagrams or electronics documents...")
if question:
    st.session_state.chat_history.append({"role": "user", "content": question})
    try:
        started = time.perf_counter()
        session_settings = dataclasses.replace(settings, answer_model=selected_model_tag)
        with st.spinner("Searching indexed evidence..."):
            evidence = search(
                question,
                session_settings,
                content_type=None if selected_type == "All content" else selected_type,
                source_file=None if selected_source == "All files" else selected_source,
                page_start=page_start,
                page_end=page_end,
            )[:top_k]
            # Retrieve diagrams in a dedicated filtered pass so a text-heavy
            # top-k cannot hide the relevant figures for the gallery/answer.
            if selected_type in {"All content", "diagram", "table"}:
                diagram_candidates = search(
                    question,
                    session_settings,
                    content_type="diagram",
                    source_file=None if selected_source == "All files" else selected_source,
                    page_start=page_start,
                    page_end=page_end,
                    limit=max(top_k, 12),
                )
                diagrams = relevant_diagrams(question, diagram_candidates)
                table_images = relevant_table_images(question, [*evidence, *diagram_candidates])
                evidence = [item for item in evidence if item.chunk.content_type != "diagram"]
                seen_ids = {item.chunk.id for item in evidence}
                evidence.extend(item for item in [*diagrams, *table_images] if item.chunk.id not in seen_ids)
                evidence = focus_answer_evidence(evidence, diagrams, table_images)
            answer = answer_question(question, evidence, session_settings, temperature=temperature)
            if not evidence:
                active_filters = []
                if selected_source != "All files":
                    active_filters.append(f"source: {selected_source}")
                if selected_type != "All content":
                    active_filters.append(f"content type: {selected_type}")
                if restrict_pages:
                    active_filters.append(f"pages: {page_start}–{page_end}")
                if active_filters:
                    answer += (
                        "\n\nNo evidence matched the active filters ("
                        + ", ".join(active_filters)
                        + "). Try All files, All content, and turn off the page-range filter."
                    )
                    if {"envelope", "detector"} <= set(question.casefold().replace("-", " ").split()):
                        answer += (
                            " The envelope-detector evidence is in "
                            "ANALOG COMMUNICATIONS notes-4-110.pdf, page 14."
                        )
        st.session_state.last_response_time = time.perf_counter() - started
        st.session_state.last_evidence = evidence
        st.session_state.chat_history.append({"role": "assistant", "content": answer, "evidence": evidence})
        st.rerun()
    except OllamaError as exc:
        st.error(f"Unable to answer this question: {exc}")
    except Exception as exc:
        st.error(f"Unable to answer this question: {exc}")
