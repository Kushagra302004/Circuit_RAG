# CircuitRAG

An MSIT/GGSIPU ECE minor-project prototype for answering questions about electronics PDFs using retrieved text, tables, and circuit-diagram descriptions. Every answer is constrained to retrieved evidence and cites the source file and page.

## What Phase A provides

- PDF ingestion for selectable text, detected tables, embedded images, and scanned pages through Tesseract OCR.
- Vision-generated diagram descriptions, embedded as text alongside page and image metadata.
- SHA-256 document and chunk deduplication.
- Persistent Chroma vector search, BM25 keyword search, Reciprocal Rank Fusion, optional adaptive result sizing, metadata filters, and optional Cohere reranking.
- A minimal Streamlit UI for indexing PDFs, asking questions, and viewing retrieved evidence.

## Local setup

1. Run `powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Install`.
2. Ensure the local Ollama server is running with `ollama serve`. The default local models are `gemma3:4b` for vision/answers and `nomic-embed-text:latest` for embeddings.
3. For scanned PDFs, install [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) and ensure `tesseract` is available on `PATH`.
4. Activate the environment with `.\.venv\Scripts\Activate.ps1`.
5. Start the app with `.\.venv\Scripts\streamlit.exe run app.py`. Using this project-local command avoids accidentally launching a global Streamlit installation with missing dependencies.

Local indexes, extracted images, and uploads live under `data/` and are excluded from Git. To re-index from scratch, delete the contents of that directory while the app is stopped.

PDF uploads are limited to 50 MB to keep local ingestion memory use bounded.

## Retrieval configuration

`config.yaml` contains non-secret local model and retrieval settings. It enables adaptive top-K by default; optional multi-query retrieval is off because it adds a local model call and latency. The sidebar supports source-file, content-type, and page-range filters. Environment variables in `.env` override the Ollama model settings.

To enable the optional Cohere reranker, add a valid `COHERE_API_KEY` to `.env`; do not place it in `config.yaml` or source control.

## Limits

This is a local prototype. Quality depends on the supplied documents, OCR legibility, vision descriptions, and retrieval results. No accuracy claim has been measured yet. Unsupported file types and PDFs requiring OCR without Tesseract produce a clear error.
