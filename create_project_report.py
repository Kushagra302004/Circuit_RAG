from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "output"
OUT_FILE = OUT_DIR / "Multimodal_RAG_for_Circuit_Diagrams_Final_Report.docx"
FIGURE_FILE = OUT_DIR / "system_architecture.png"
LOGO_FILE = Path(r"C:\Users\Saket\AppData\Local\Temp\codex-clipboard-13789502-6821-4f7b-9b5d-d20423399b49.png")
STUDENTS = (
    ("AASTHA RAJ SINGH", "06915002823"),
    ("KUSHAGRA PANDEY", "07815002823"),
    ("ABHI RANA", "09815002823"),
)

NAVY = "17365D"
LIGHT_BLUE = "DCE6F1"
PALE_BLUE = "F4F8FC"
GRAY = "D9E2F3"
BLACK = RGBColor(0, 0, 0)


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_border(cell, color="D9D9D9", size="8") -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = tc_pr.first_child_found_in("w:tcBorders")
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = qn(f"w:{edge}")
        element = borders.find(tag)
        if element is None:
            element = OxmlElement(f"w:{edge}")
            borders.append(element)
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), size)
        element.set(qn("w:color"), color)


def set_cell_margins(cell, top=100, start=120, bottom=100, end=120) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for side, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{side}"))
        if node is None:
            node = OxmlElement(f"w:{side}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def keep_table_row_together(row) -> None:
    """Prevent a single table row from splitting across two pages."""
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)


def set_fixed_table_widths(table, widths) -> None:
    table.autofit = False
    for row in table.rows:
        for cell, width in zip(row.cells, widths):
            cell.width = width


def add_page_field(paragraph) -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend((begin, instr, separate, text, end))


def configure_section(section, page_numbers=False, number_format="decimal", start=None) -> None:
    # MSIT's report guideline specifies international A4 paper.
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1.5)
    section.right_margin = Inches(1)
    section.header_distance = Inches(0.45)
    section.footer_distance = Inches(0.45)
    footer = section.footer
    footer.is_linked_to_previous = False
    for p in footer.paragraphs:
        p._element.getparent().remove(p._element)
    if page_numbers:
        p = footer.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_page_field(p)
        pg_num = OxmlElement("w:pgNumType")
        pg_num.set(qn("w:fmt"), number_format)
        if start is not None:
            pg_num.set(qn("w:start"), str(start))
        section._sectPr.append(pg_num)


def set_run_font(run, size=12, bold=False, italic=False, color=BLACK) -> None:
    run.font.name = "Times New Roman"
    run._element.rPr.rFonts.set(qn("w:ascii"), "Times New Roman")
    run._element.rPr.rFonts.set(qn("w:hAnsi"), "Times New Roman")
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color


def add_text(paragraph, text, size=12, bold=False, italic=False) -> None:
    run = paragraph.add_run(text)
    set_run_font(run, size, bold, italic)


def set_paragraph_spacing(paragraph, before=0, after=6, line=1.5) -> None:
    fmt = paragraph.paragraph_format
    fmt.space_before = Pt(before)
    fmt.space_after = Pt(after)
    fmt.line_spacing = line


def add_body(doc, text, first_line=True) -> None:
    p = doc.add_paragraph(style="Body Text")
    if first_line:
        p.paragraph_format.first_line_indent = Inches(0.3)
    add_text(p, text)


def add_bullet(doc, text, level=0) -> None:
    p = doc.add_paragraph(style="List Bullet" if level == 0 else "List Bullet 2")
    add_text(p, text)


def add_heading(doc, text, level=1, numbered=True) -> None:
    p = doc.add_paragraph(style=f"Heading {level}")
    add_text(p, text, 16 if level == 1 else 13, bold=True)
    # Keep a clear visual separation between a subsection title and its body text.
    if level == 2:
        p.add_run().add_break(WD_BREAK.LINE)
    p.paragraph_format.line_spacing = 1.1
    p.paragraph_format.space_before = Pt(12 if level == 1 else 8)
    p.paragraph_format.space_after = Pt(6)
    # Subsections can follow a paragraph across a page boundary. Keeping them
    # with the next paragraph caused Word to overlap the two in PDF export.
    p.paragraph_format.keep_with_next = level == 1
    if level == 1:
        p.paragraph_format.page_break_before = True


def add_caption(doc, text, kind="Figure") -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_paragraph_spacing(p, before=4, after=10, line=1.0)
    add_text(p, text, 11, italic=True)


def add_table(doc, headers, rows, widths=None) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if widths:
        set_fixed_table_widths(table, widths)
    header = table.rows[0]
    set_repeat_table_header(header)
    keep_table_row_together(header)
    for idx, value in enumerate(headers):
        cell = header.cells[idx]
        set_cell_shading(cell, NAVY)
        set_cell_border(cell)
        set_cell_margins(cell)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_paragraph_spacing(p, after=0, line=1.1)
        run = p.add_run(value)
        set_run_font(run, 10, bold=True, color=RGBColor(255, 255, 255))
    for row_index, row_values in enumerate(rows):
        cells = table.add_row().cells
        keep_table_row_together(table.rows[-1])
        for idx, value in enumerate(row_values):
            cell = cells[idx]
            set_cell_shading(cell, PALE_BLUE if row_index % 2 else "FFFFFF")
            set_cell_border(cell)
            set_cell_margins(cell)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if idx == 0 and len(str(value)) < 18 else WD_ALIGN_PARAGRAPH.LEFT
            set_paragraph_spacing(p, after=0, line=1.12)
            add_text(p, str(value), 10)
    doc.add_paragraph().paragraph_format.space_after = Pt(3)
    return table


def make_architecture_figure(path: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    width, height = 1800, 690
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 38)
        small = ImageFont.truetype("arial.ttf", 27)
        title_font = ImageFont.truetype("arialbd.ttf", 34)
    except OSError:
        font = small = title_font = ImageFont.load_default()

    boxes = [
        (60, 235, 310, 420, "PDF Documents", "Text, tables,\nand diagrams"),
        (405, 150, 715, 280, "Ingestion", "PyMuPDF, OCR fallback,\nimage extraction"),
        (405, 390, 715, 530, "Diagram Understanding", "Local vision descriptions\nlinked to page images"),
        (825, 235, 1115, 420, "Hybrid Index", "Chroma vectors + BM25\nSHA-256 deduplication"),
        (1220, 150, 1520, 280, "Retrieval", "Dense + sparse search\nRRF and filters"),
        (1220, 390, 1520, 530, "Grounded Answer", "Local Ollama response\nwith file and page citations"),
    ]
    for x1, y1, x2, y2, title, text in boxes:
        draw.rounded_rectangle((x1, y1, x2, y2), radius=22, fill="#EAF2F8", outline="#17365D", width=4)
        draw.text((x1 + 18, y1 + 22), title, fill="#17365D", font=title_font)
        draw.multiline_text((x1 + 18, y1 + 75), text, fill="#000000", font=small, spacing=8)
    arrow = "→"
    draw.text((330, 302), arrow, fill="#17365D", font=font)
    draw.text((735, 302), arrow, fill="#17365D", font=font)
    draw.text((1135, 302), arrow, fill="#17365D", font=font)
    draw.line((560, 280, 560, 390), fill="#17365D", width=4)
    draw.polygon([(560, 390), (548, 366), (572, 366)], fill="#17365D")
    draw.line((1370, 280, 1370, 390), fill="#17365D", width=4)
    draw.polygon([(1370, 390), (1358, 366), (1382, 366)], fill="#17365D")
    draw.rounded_rectangle((1545, 235, 1740, 420), radius=22, fill="#FDF2E9", outline="#17365D", width=4)
    draw.text((1570, 260), "Streamlit UI", fill="#17365D", font=title_font)
    draw.multiline_text((1570, 320), "Question, answer,\nevidence, diagram\npreview", fill="#000000", font=small, spacing=8)
    draw.text((1518, 302), arrow, fill="#17365D", font=font)
    img.save(path)


def cover_page(doc, inner=False) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "MAHARAJA SURAJMAL INSTITUTE OF TECHNOLOGY", 15, bold=True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "Guru Gobind Singh Indraprastha University, Delhi", 13)
    if LOGO_FILE.exists():
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(2)
        p.add_run().add_picture(str(LOGO_FILE), height=Inches(0.55))
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "MINOR PROJECT REPORT", 17, bold=True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "MULTIMODAL RAG FOR CIRCUIT DIAGRAMS", 20, bold=True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "An Intelligent Retrieval Augmented System for Electronics Documentation", 14, italic=True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "Submitted in partial fulfillment of the requirements for the award of", 12)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "Bachelor of Technology in Electronics and Communication Engineering", 12, bold=True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "Under the Supervision of", 12)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "Dr. Nishtha", 12, bold=True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "Academic Session: 2026-27", 12, bold=True)
    p.paragraph_format.space_after = Pt(8)
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_fixed_table_widths(table, [Inches(5.1)])
    # Keep all three team members on the cover without pushing the page over.
    submitted_by = "\n".join(f"{name.title()} ({number})" for name, number in STUDENTS)
    for cell, title, value in zip(table.rows[0].cells, ("Submitted by",), (submitted_by,)):
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_text(p, title + "\n", 12, bold=True)
        add_text(p, value, 10)
    for _ in range(1):
        doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "C-4, Janakpuri, New Delhi - 110058", 11)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "Affiliated to Guru Gobind Singh Indraprastha University, Delhi", 11)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "November 2026", 11)


def add_declaration(doc) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "DECLARATION", 16, bold=True)
    doc.add_paragraph()
    add_body(doc, "We, Aastha Raj Singh, Kushagra Pandey and Abhi Rana, hereby declare that the work presented in this report titled Multimodal RAG for Circuit Diagrams is our original work carried out as part of the Minor Project for the seventh semester of the B.Tech programme in Electronics and Communication Engineering.")
    add_body(doc, "The report has not been submitted, in whole or in part, to any other institution for the award of any degree or diploma. Wherever the work of others has been used, it has been acknowledged in the references.")
    doc.add_paragraph()
    table = doc.add_table(rows=4, cols=3)
    set_fixed_table_widths(table, [Inches(2.8), Inches(1.8), Inches(1.6)])
    records = (("Student Name", "Enrollment No.", "Signature"), *[(name.title(), number, "") for name, number in STUDENTS])
    for r, row_values in enumerate(records):
        for c, value in enumerate(row_values):
            cell = table.rows[r].cells[c]
            set_cell_border(cell)
            set_cell_margins(cell, 130, 140, 130, 140)
            p = cell.paragraphs[0]
            add_text(p, value, 11, bold=(r == 0))


def add_certificate(doc) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "CERTIFICATE", 16, bold=True)
    doc.add_paragraph()
    add_body(doc, "This is to certify that the project report entitled Multimodal RAG for Circuit Diagrams has been carried out by Aastha Raj Singh, Kushagra Pandey and Abhi Rana of the Department of Electronics and Communication Engineering, Maharaja Surajmal Institute of Technology, Delhi, in partial fulfillment of the requirements for the award of the B.Tech degree.")
    add_body(doc, "To the best of our knowledge, the work reported herein is original and has been completed under appropriate academic guidance.")
    for _ in range(5):
        doc.add_paragraph()
    table = doc.add_table(rows=1, cols=2)
    set_fixed_table_widths(table, [Inches(3.1), Inches(3.1)])
    for cell, label in zip(
        table.rows[0].cells,
        (
            "Signature of Supervisor\n\nDr. Nishtha",
            "Signature of HOD, ECE\n\nDr. Sudesh Pahal",
        ),
    ):
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_text(p, label, 12)


def add_acknowledgement(doc) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "ACKNOWLEDGEMENT", 16, bold=True)
    doc.add_paragraph()
    add_body(doc, "We express our sincere gratitude to the Department of Electronics and Communication Engineering, Maharaja Surajmal Institute of Technology, for providing the academic environment and facilities required for this minor project.")
    add_body(doc, "We are thankful to our project supervisor for guidance, feedback and encouragement throughout the development of the prototype. We also thank the faculty members and peers who supported the review of the project scope, electronics learning material and demonstration workflow.")
    add_body(doc, "Finally, we acknowledge our families and friends for their continued support during the completion of this work.")


def add_contents(doc) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "TABLE OF CONTENTS", 16, bold=True)
    p.paragraph_format.space_after = Pt(14)
    rows = [
        ("Acknowledgement", "i"), ("Table of Contents", "ii"), ("Abstract", "iii"),
        ("List of Figures and Tables", "iv"), ("List of Abbreviations", "v"),
        ("Chapter 1 Introduction", "1"), ("Chapter 2 Literature Survey", "3"),
        ("Chapter 3 Requirements and Methodology", "5"), ("Chapter 4 System Design", "7"),
        ("Chapter 5 Implementation", "9"), ("Chapter 6 Testing Results and Limitations", "11"),
        ("Chapter 7 Conclusion and Future Work", "13"), ("References", "14"),
        ("Appendix A Local Setup and Use", "15"), ("Appendix B Representative Test Questions", "16"),
    ]
    for name, page in rows:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.25)
        p.paragraph_format.right_indent = Inches(0.25)
        set_paragraph_spacing(p, after=5, line=1.2)
        p.paragraph_format.tab_stops.add_tab_stop(
            Inches(5.8), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS
        )
        add_text(p, name, 11)
        p.add_run().add_tab()
        add_text(p, page, 11)


def add_lists(doc) -> None:
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "LIST OF FIGURES AND TABLES", 16, bold=True)
    doc.add_paragraph()
    add_text(doc.add_paragraph(), "Figures", 13, bold=True)
    figures = ["Figure 4.1  High level architecture of the proposed CircuitRAG system ........ 7"]
    for item in figures: add_text(doc.add_paragraph(style="List Number"), item, 11)
    add_text(doc.add_paragraph(), "Tables", 13, bold=True)
    tables = [
        "Table 1.1  Project objectives and measurable deliverables ........ 1",
        "Table 3.1  Functional requirements ........ 5",
        "Table 3.2  Main implementation tools and roles ........ 6",
        "Table 4.1  Stored metadata for retrievable units ........ 8",
        "Table 5.1  Module responsibilities ........ 9",
        "Table 6.1  Functional test scenarios and observed outcomes ........ 11",
    ]
    for item in tables: add_text(doc.add_paragraph(style="List Number"), item, 11)
    doc.add_page_break()
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "LIST OF ABBREVIATIONS", 16, bold=True)
    rows = [
        ("BM25", "Best Matching 25 probabilistic ranking function"),
        ("ECE", "Electronics and Communication Engineering"),
        ("LLM", "Large Language Model"),
        ("OCR", "Optical Character Recognition"),
        ("PDF", "Portable Document Format"),
        ("RAG", "Retrieval Augmented Generation"),
        ("RRF", "Reciprocal Rank Fusion"),
        ("UI", "User Interface"),
    ]
    add_table(doc, ["Abbreviation", "Meaning"], rows, [Inches(1.3), Inches(4.9)])


def add_abstract(doc) -> None:
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(p, "ABSTRACT", 16, bold=True)
    doc.add_paragraph()
    add_body(doc, "Electronics learning material contains explanatory text, tables, circuit figures and handwritten or scanned diagrams. A conventional keyword search cannot reliably connect a natural-language question to all of these evidence types. This project presents CircuitRAG, a local multimodal retrieval-augmented generation prototype for electronics PDF documents. The system extracts text, detected tables and diagram images from a PDF, records the source file and page for every unit, and generates a searchable textual description for each circuit diagram. It stores embeddings in ChromaDB, maintains a BM25 index, and fuses dense and sparse rankings using Reciprocal Rank Fusion.")
    add_body(doc, "A Streamlit interface supports PDF indexing, source and content-type filters, question answering, retrieved-evidence inspection and relevant diagram preview. A local Ollama deployment is used for diagram descriptions, embeddings and answer generation. The answer prompt is constrained to retrieved evidence and is required to cite the source file and page; when the evidence is insufficient, the system returns an explicit abstention instead of guessing. File-level and chunk-level SHA-256 hashes prevent repeated uploads from creating duplicate records.")
    add_body(doc, "The prototype has been tested functionally with an electronics syllabus, five EDC unit documents and a microwave-resonator document. It demonstrates end-to-end ingestion, hybrid retrieval and evidence-grounded answers. Formal accuracy comparison against a text-only baseline remains future work; therefore, this report does not claim a measured accuracy improvement.")
    p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(8)
    add_text(p, "Keywords: ", 12, bold=True)
    add_text(p, "multimodal RAG, circuit diagrams, hybrid retrieval, ChromaDB, BM25, Ollama, Streamlit.", 12, italic=True)


def add_chapter_1(doc) -> None:
    add_heading(doc, "CHAPTER 1 INTRODUCTION")
    add_heading(doc, "1.1 Background", 2)
    add_body(doc, "Electronics documents are inherently multimodal. A student may need a paragraph for a definition, a table for parameter values and a circuit diagram for the connection or operation of a device. In lengthy PDF notes and datasheets, locating the right evidence manually is slow and often separates a figure from the text that explains it. This makes it difficult to answer focused questions while retaining a traceable source.")
    add_body(doc, "Retrieval-Augmented Generation, or RAG, combines retrieval from a bounded knowledge base with language-model generation. Instead of relying only on a model's general knowledge, the model receives selected document evidence at answer time. The approach is suitable for a student project because it allows the answer to cite the exact document and page used for a claim.")
    add_heading(doc, "1.2 Problem Statement", 2)
    add_body(doc, "The problem addressed in this work is the absence of a simple local system that can answer natural-language questions over electronics PDFs containing text, tables and circuit diagrams, while showing where the answer came from. A text-only search may miss relevant visual material, whereas a general chatbot may answer without support from the supplied documents. The system must also avoid duplicate indexing when a user uploads the same PDF more than once.")
    add_heading(doc, "1.3 Objectives", 2)
    add_table(doc, ["Objective", "Deliverable in the prototype"], [
        ("Ingest electronics PDFs", "Extract page-level text, tables and diagram images; use OCR fallback for scanned pages when available."),
        ("Make diagrams searchable", "Create a local vision description linked to each diagram image and its source page."),
        ("Retrieve relevant evidence", "Combine Chroma dense retrieval and BM25 keyword search with Reciprocal Rank Fusion."),
        ("Generate grounded answers", "Answer from retrieved evidence only and show source-file and page citations."),
        ("Provide an accessible interface", "Allow document upload, indexing, filtering, question entry and evidence inspection in Streamlit."),
        ("Avoid duplicate records", "Use SHA-256 hashes for document and chunk-level deduplication."),
    ], [Inches(2.0), Inches(4.2)])
    add_caption(doc, "Table 1.1 Project objectives and measurable deliverables", "Table")
    add_heading(doc, "1.4 Scope", 2)
    add_body(doc, "The scope is a local prototype for a bounded electronics-document corpus. Supported inputs are PDF files. The current corpus includes an Electronic Devices and Circuits syllabus, five unit notes covering PN-junction diodes, rectifiers and filters, BJT, transistor biasing and FET, and a microwave-resonator lecture document. The system is intended for educational retrieval and demonstration, not for safety-critical circuit design or a substitute for verified engineering calculations.")
    add_heading(doc, "1.5 Constraints", 2)
    add_bullet(doc, "Answer quality depends on the clarity and coverage of the supplied PDFs, OCR output and diagram descriptions.")
    add_bullet(doc, "The local Ollama model may return conservative insufficient-evidence responses for short or ambiguous questions.")
    add_bullet(doc, "Cohere reranking is optional and is not part of the claimed local evaluation result.")
    add_bullet(doc, "No held-out benchmark or measured comparison with a text-only baseline has been completed at the time of this report.")


def add_chapter_2(doc) -> None:
    add_heading(doc, "CHAPTER 2 LITERATURE SURVEY")
    add_heading(doc, "2.1 Retrieval Augmented Generation", 2)
    add_body(doc, "Lewis et al. introduced Retrieval-Augmented Generation as a framework that combines parametric language-model knowledge with non-parametric retrieved documents [1]. The key implication for this project is that answers can be tied to a selected evidence set rather than produced as unconstrained prose. CircuitRAG adopts this principle through an answer prompt that restricts factual claims to retrieved chunks.")
    add_heading(doc, "2.2 Sparse Retrieval with BM25", 2)
    add_body(doc, "BM25 is a probabilistic ranking approach that rewards terms shared by a query and document while controlling the impact of term frequency and document length [2]. It is valuable for electronics documents because exact technical words, component names and model labels can be strong evidence. However, keyword search alone can miss paraphrases and semantically related descriptions.")
    add_heading(doc, "2.3 Dense Retrieval and Rank Fusion", 2)
    add_body(doc, "Dense retrieval represents a query and a document chunk as embedding vectors and ranks them by similarity. It can recover semantically related wording but may be less reliable for exact notation. Reciprocal Rank Fusion combines positions from separate ranked lists without requiring their score scales to match [3]. The project uses RRF to merge BM25 and Chroma vector results so that either retrieval method can contribute a relevant source.")
    add_heading(doc, "2.4 Multimodal Technical Documents", 2)
    add_body(doc, "Technical PDFs often store circuit information in figures rather than in nearby paragraphs. The original project synopsis proposed image-region embeddings. During implementation, the diagram strategy was changed to local generated descriptions embedded as text. This creates a common searchable representation for text, tables and diagrams and is practical with the available local models. The trade-off is that a generated description can omit fine visual details that a direct image embedding or specialist circuit parser might preserve.")
    add_heading(doc, "2.5 Research Gap and Project Position", 2)
    add_body(doc, "Much RAG work targets text-centric corpora. Electronics material adds symbols, interconnections, waveform plots and tabular parameters. The present work is positioned as an implementable student prototype that keeps the source image path and page metadata alongside a generated description. It does not claim to solve schematic parsing, netlist extraction or formal circuit verification; instead, it demonstrates evidence-based question answering over mixed document content.")


def add_chapter_3(doc) -> None:
    add_heading(doc, "CHAPTER 3 REQUIREMENTS AND METHODOLOGY")
    add_heading(doc, "3.1 Functional Requirements", 2)
    add_table(doc, ["ID", "Requirement", "Implementation status"], [
        ("FR1", "Accept electronics PDF files and reject unsupported file types clearly.", "Implemented"),
        ("FR2", "Extract text, tables, page numbers and diagram images.", "Implemented"),
        ("FR3", "Create searchable diagram representations linked to images and pages.", "Implemented with local vision and fallback linkage"),
        ("FR4", "Prevent repeated uploads from duplicating indexed records.", "Implemented"),
        ("FR5", "Retrieve evidence using dense and lexical search.", "Implemented"),
        ("FR6", "Generate cited answers or an insufficient-evidence response.", "Implemented"),
        ("FR7", "Show evidence and a relevant diagram in a local web UI.", "Implemented"),
    ], [Inches(0.6), Inches(3.8), Inches(1.8)])
    add_caption(doc, "Table 3.1 Functional requirements", "Table")
    add_heading(doc, "3.2 Non Functional Requirements", 2)
    add_bullet(doc, "Local-first operation: the default indexing and generation workflow uses locally hosted Ollama models.")
    add_bullet(doc, "Traceability: every stored record includes source file, page, content type and optional image path.")
    add_bullet(doc, "Persistence: vector and BM25 indexes are stored under the local data directory.")
    add_bullet(doc, "Usability: the UI should make upload, index state, questions, citations and evidence visible without requiring command-line use.")
    add_heading(doc, "3.3 Tools and Technology Choices", 2)
    add_table(doc, ["Tool or component", "Role in the system"], [
        ("Python", "Application logic, PDF processing and data models."),
        ("PyMuPDF", "Page extraction, selectable text, tables and embedded image handling."),
        ("Tesseract OCR", "Optional text recovery for scanned PDF pages."),
        ("Ollama with Gemma 3 4B", "Local diagram description and answer generation."),
        ("nomic embed text", "Local text-embedding model for vector retrieval."),
        ("ChromaDB", "Persistent vector database with metadata filtering."),
        ("BM25", "Sparse lexical retrieval over stored chunks."),
        ("Streamlit", "Local interface for upload, retrieval, answer display and source inspection."),
    ], [Inches(2.0), Inches(4.2)])
    add_caption(doc, "Table 3.2 Main implementation tools and roles", "Table")
    add_heading(doc, "3.4 Methodology", 2)
    add_body(doc, "The work followed an incremental prototype methodology. First, PDF ingestion and local storage were made reliable. Next, diagram images were converted to local textual descriptions so that they could participate in the same retrieval pipeline as text. Hybrid retrieval, source metadata and evidence-grounded generation were then added. Finally, the Streamlit interface was refined to expose indexing, retrieval filters, cited answers, evidence and diagram preview. Functional tests were performed during each stage; formal retrieval metrics remain a planned evaluation activity.")


def add_chapter_4(doc) -> None:
    add_heading(doc, "CHAPTER 4 SYSTEM DESIGN")
    add_heading(doc, "4.1 Architecture Overview", 2)
    add_body(doc, "CircuitRAG follows a modular pipeline. The ingestion side separates a PDF into retrievable units. The retrieval side searches vector and BM25 indexes, fuses ranks and applies optional filters. The generation side receives the selected evidence and produces a citation-aware answer. The user interface exposes this sequence while retaining the diagram image needed for visual inspection.")
    make_architecture_figure(FIGURE_FILE)
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(FIGURE_FILE), width=Inches(6.15))
    add_caption(doc, "Figure 4.1 High level architecture of the proposed CircuitRAG system")
    add_heading(doc, "4.2 Ingestion and Content Separation", 2)
    add_body(doc, "Each PDF is assigned a SHA-256 document hash. The ingestion module reads the document page by page, extracts selectable text, detects tabular content and saves diagram images. When selectable text is absent, an OCR fallback can be used if Tesseract is available. Text is split into manageable chunks, while tables and diagrams remain separate content types so that their origin is visible in the returned evidence.")
    add_heading(doc, "4.3 Diagram Representation Decision", 2)
    add_body(doc, "The synopsis proposed direct image-region embeddings. The deployed prototype instead uses generated diagram descriptions. A local vision model describes a diagram, and the resulting text is embedded in the same vector space as extracted text and table content. The original image path, source document and page are stored with this record. This decision simplifies local implementation and gives the language model textual context, but it may lose small labels or detailed topology that a dedicated image encoder could preserve. Direct image-region embeddings remain a future comparison path.")
    add_heading(doc, "4.4 Storage Model", 2)
    add_table(doc, ["Field", "Purpose"], [
        ("id", "Stable identifier generated for each retrievable unit."),
        ("text", "Chunk text, table representation or diagram description."),
        ("source file", "Original PDF name used in citations and filtering."),
        ("page", "Page number used to trace the answer to evidence."),
        ("content type", "Text, table or diagram."),
        ("document hash", "File-level SHA-256 value used for deduplication."),
        ("image path", "Local path to a diagram image when applicable."),
    ], [Inches(1.8), Inches(4.4)])
    add_caption(doc, "Table 4.1 Stored metadata for retrievable units", "Table")
    add_heading(doc, "4.5 Hybrid Retrieval and Grounding", 2)
    add_body(doc, "For each question, CircuitRAG performs dense search in ChromaDB and lexical search using BM25. The rankings are merged with RRF. The implementation can adapt the final number of results when a rank-score drop indicates weaker evidence. Metadata filters can restrict retrieval by source file, content type and page range. An optional Cohere reranker is configured separately through an environment variable, but it is not required for the local default path.")
    add_body(doc, "The generation prompt requires a direct answer from retrieved evidence only. Claims must carry source-file and page citations. If no retrieved context is available, the system returns a fixed insufficient-evidence response. Retrieved image files are also passed to the local model when they are relevant and available.")


def add_chapter_5(doc) -> None:
    add_heading(doc, "CHAPTER 5 IMPLEMENTATION")
    add_heading(doc, "5.1 Module Responsibilities", 2)
    add_table(doc, ["Module", "Responsibility"], [
        ("config.py", "Loads non-secret settings from config.yaml and environment overrides."),
        ("ingestion.py", "Extracts page content, tables, images and OCR output from PDFs."),
        ("vision.py", "Produces local descriptions of extracted circuit diagrams."),
        ("storage.py", "Maintains persistent Chroma and BM25 indexes and handles metadata."),
        ("retrieval.py", "Runs dense and BM25 retrieval, RRF, filters and optional reranking."),
        ("generation.py", "Builds the grounded evidence prompt and applies the abstention rule."),
        ("pipeline.py", "Coordinates indexing and search operations."),
        ("app.py", "Implements the Streamlit user interface."),
    ], [Inches(1.5), Inches(4.7)])
    add_caption(doc, "Table 5.1 Module responsibilities", "Table")
    add_heading(doc, "5.2 Document Indexing Flow", 2)
    add_body(doc, "When a user uploads a PDF, the application validates its type and calculates its file hash. If the document was already indexed, the application reports that no duplicate records were created. Otherwise, it extracts text, tables and diagrams. Text and table chunks are embedded locally; diagrams are described with the local vision model and stored with their path and page metadata. The ChromaDB collection and BM25 index are then updated persistently.")
    add_heading(doc, "5.3 Query and Answer Flow", 2)
    add_body(doc, "A user submits a natural-language question from the Streamlit chat interface. The search layer uses dense and sparse retrieval, fuses the candidates, and applies configured filters. The selected evidence is shown in a supporting-evidence expander. The answer module provides the same evidence, and available diagram images, to the local model. The response is presented with citations in the form [source file, p. number]. If evidence is missing or irrelevant, the expected behavior is a clear insufficient-evidence response rather than a fabricated answer.")
    add_heading(doc, "5.4 User Interface", 2)
    add_body(doc, "The interface is intentionally functional rather than a full product design. The sidebar accepts PDF uploads, starts indexing and exposes model, top-k, temperature and retrieval-filter controls. The main area displays document and chunk counts, a diagram preview, indexed files, chat history, an evidence expander and a clear-chat action. A diagram selected by retrieval can be rotated locally for easier examination.")
    add_heading(doc, "5.5 Privacy and Configuration", 2)
    add_body(doc, "Model settings and retrieval settings are stored in a non-secret configuration file. API keys, including the optional Cohere reranking key, are read from a local environment file that is excluded from source control. The default workflow uses a local Ollama server, which keeps PDF content and prompts on the machine. If optional cloud reranking is enabled, the query and selected excerpts may leave the local machine; this option should therefore be enabled only with explicit approval.")


def add_chapter_6(doc) -> None:
    add_heading(doc, "CHAPTER 6 TESTING RESULTS AND LIMITATIONS")
    add_heading(doc, "6.1 Test Approach", 2)
    add_body(doc, "Testing focused on observable functional behavior rather than a benchmark score. The indexed local corpus contains seven electronics PDF documents, including the EDC syllabus, five EDC unit documents and a microwave-resonator lecture file. At the time of report preparation, the persistent indexes contained 749 records. Questions were selected to exercise definitions, rectifiers, transistor topics, diagram preview and unsupported or unrelated requests.")
    add_heading(doc, "6.2 Functional Test Scenarios", 2)
    add_table(doc, ["Scenario", "Expected behavior", "Observed outcome"], [
        ("Repeated PDF upload", "No duplicate records should be created.", "Duplicate detection reported the existing file and preserved the index count."),
        ("Dielectric-resonator question", "Relevant evidence and cited answer should be returned.", "Relevant page-1 text and diagram evidence were retrieved; a cited local answer was generated."),
        ("Unsupported input", "The user should receive a clear rejection message.", "Non-PDF input was rejected clearly."),
        ("Unrelated question", "System should abstain rather than guess.", "The fixed insufficient-evidence response was returned for an unrelated Paris electricity question."),
        ("Rectifier and filter query", "The relevant EDC Unit 2 source should be preferred.", "Source-title routing and hybrid retrieval prioritized the Rectifiers and Filters document."),
        ("Diagram preview", "A retrieved diagram should be shown and rotatable.", "Preview and 90-degree local rotation control were available when a diagram was selected."),
    ], [Inches(1.5), Inches(2.4), Inches(2.3)])
    add_caption(doc, "Table 6.1 Functional test scenarios and observed outcomes", "Table")
    add_heading(doc, "6.3 Interpretation of Current Results", 2)
    add_body(doc, "The completed checks establish that the end-to-end local flow works for the available documents: ingestion, deduplication, storage, hybrid retrieval, source-aware answer generation and UI evidence inspection. The tests also show that the system can refrain from answering an unrelated question. These are functional results, not a statistical evaluation. They do not establish that hybrid or multimodal retrieval is more accurate than a text-only baseline.")
    add_heading(doc, "6.4 Known Limitations", 2)
    add_bullet(doc, "A held-out test set and measured retrieval and answer-correctness metrics have not yet been completed.")
    add_bullet(doc, "The current local model can retrieve partially related evidence for broad transistor comparison questions; retrieval quality remains dependent on chunking and the source corpus.")
    add_bullet(doc, "Diagram descriptions can be incomplete, especially for handwritten, low-resolution or densely labeled diagrams.")
    add_bullet(doc, "A malformed PDF and a representative poor-OCR PDF were not available for final robustness testing.")
    add_bullet(doc, "The optional Cohere reranker was configured but not used to claim an improvement, because an external comparative evaluation was not performed.")


def add_chapter_7(doc) -> None:
    add_heading(doc, "CHAPTER 7 CONCLUSION AND FUTURE WORK")
    add_heading(doc, "7.1 Conclusion", 2)
    add_body(doc, "This project implements a working local prototype for evidence-grounded question answering over electronics PDFs. CircuitRAG accepts documents containing text, tables and circuit diagrams; extracts them into retrievable units; stores them with source and page metadata; combines vector and BM25 retrieval; and produces answers constrained to the retrieved evidence. The Streamlit interface makes the complete flow accessible through upload, indexing, question answering, supporting evidence and diagram preview.")
    add_body(doc, "A practical design decision was made to represent diagrams through locally generated descriptions rather than direct image-region embeddings. This approach allowed diagram information to enter the same hybrid retrieval path as text while retaining access to the original image. The project demonstrates functional integration and source traceability. It intentionally does not claim measured superiority over a text-only system until a controlled evaluation is completed.")
    add_heading(doc, "7.2 Future Work", 2)
    add_bullet(doc, "Create a held-out set of 10 to 20 questions spanning text, table and diagram-dependent evidence, then compare text-only, dense-only, BM25-only and hybrid variants.")
    add_bullet(doc, "Compare generated-description retrieval with direct image-text embeddings or circuit-specific vision models.")
    add_bullet(doc, "Improve table structure preservation and add citation-level highlighting of the supporting PDF content.")
    add_bullet(doc, "Add robustness tests for malformed PDFs, noisy scans and low-quality handwritten diagrams.")
    add_bullet(doc, "Evaluate the optional reranker only after documenting what data is sent externally and collecting measured precision results.")
    add_bullet(doc, "Package the approved local application for controlled deployment after persistent-storage and security requirements are defined.")


def add_references(doc) -> None:
    add_heading(doc, "REFERENCES")
    refs = [
        "[1] P. Lewis et al., Retrieval Augmented Generation for Knowledge Intensive NLP Tasks, Advances in Neural Information Processing Systems, 2020.",
        "[2] S. Robertson and H. Zaragoza, The Probabilistic Relevance Framework BM25 and Beyond, Foundations and Trends in Information Retrieval, vol. 3, no. 4, pp. 333-389, 2009.",
        "[3] G. V. Cormack, C. L. A. Clarke and S. Buettcher, Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods, in Proceedings of SIGIR, 2009, pp. 758-759.",
        "[4] Chroma, Chroma Documentation, Internet: https://docs.trychroma.com/ [accessed Nov. 17, 2026].",
        "[5] Ollama, Ollama Documentation, Internet: https://docs.ollama.com/ [accessed Nov. 17, 2026].",
        "[6] Streamlit, Streamlit Documentation, Internet: https://docs.streamlit.io/ [accessed Nov. 17, 2026].",
        "[7] Artifex Software, PyMuPDF Documentation, Internet: https://pymupdf.readthedocs.io/ [accessed Nov. 17, 2026].",
        "[8] G. J. Sussman and J. Wisdom, Structure and Interpretation of Classical Mechanics, Cambridge, MA: MIT Press, 2001, pp. 1-10.",
    ]
    for ref in refs:
        p = doc.add_paragraph(style="Body Text")
        p.paragraph_format.first_line_indent = Inches(-0.25)
        p.paragraph_format.left_indent = Inches(0.25)
        add_text(p, ref, 11)


def add_appendices(doc) -> None:
    add_heading(doc, "APPENDIX A LOCAL SETUP AND USE")
    add_heading(doc, "A.1 Local Setup", 2)
    add_bullet(doc, "Install the project Python dependencies by running the provided setup script with the install option.")
    add_bullet(doc, "Run the local Ollama service and ensure that Gemma 3 4B and nomic embed text are available.")
    add_bullet(doc, "For scanned PDF support, install Tesseract OCR and make it available on the system path.")
    add_bullet(doc, "Start the application through the project virtual environment using streamlit run app.py.")
    add_heading(doc, "A.2 Normal Use", 2)
    add_bullet(doc, "Upload one or more supported PDF documents.")
    add_bullet(doc, "Select Process and Index. Wait for the indexed confirmation or the already-indexed message.")
    add_bullet(doc, "Ask a specific electronics question. Use source, content-type or page filters when the question is narrow.")
    add_bullet(doc, "Read the cited answer and open Supporting Evidence to inspect each retrieved chunk.")
    add_bullet(doc, "Use the Diagram Preview card and rotate control when a relevant diagram is selected.")
    add_heading(doc, "APPENDIX B")
    add_heading(doc, "B.1 Representative Test Questions", 2)
    rows = [
        ("Text", "What is a dielectric resonator and how is it excited?"),
        ("Text", "What is the syllabus for Electronic Devices and Circuits?"),
        ("Rectifier", "Compare half-wave and full-wave rectifiers."),
        ("Filter", "Explain how a capacitor filter smooths the output of a full-wave rectifier."),
        ("BJT", "What is the role of the operating point in a transistor amplifier?"),
        ("Biasing", "Explain thermistor compensation in transistor biasing."),
        ("FET", "Compare JFET and MOSFET using the indexed Unit 5 material."),
        ("Abstention", "What is the annual cost of electricity in Paris?"),
    ]
    add_table(doc, ["Category", "Question"], rows, [Inches(1.2), Inches(5.0)])


def build() -> None:
    OUT_DIR.mkdir(exist_ok=True)
    doc = Document()
    configure_section(doc.sections[0], page_numbers=False)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Times New Roman"
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Times New Roman")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Times New Roman")
    normal.font.size = Pt(12)
    normal.font.color.rgb = BLACK
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_after = Pt(6)
    body = styles["Body Text"]
    body.font.name = "Times New Roman"; body.font.size = Pt(12); body.font.color.rgb = BLACK
    body._element.rPr.rFonts.set(qn("w:ascii"), "Times New Roman"); body._element.rPr.rFonts.set(qn("w:hAnsi"), "Times New Roman")
    body.paragraph_format.line_spacing = 1.5; body.paragraph_format.space_after = Pt(6)
    for name, size in (("Heading 1", 16), ("Heading 2", 13), ("Title", 22)):
        style = styles[name]
        style.font.name = "Times New Roman"; style.font.size = Pt(size); style.font.bold = True; style.font.color.rgb = BLACK
        style._element.rPr.rFonts.set(qn("w:ascii"), "Times New Roman"); style._element.rPr.rFonts.set(qn("w:hAnsi"), "Times New Roman")
        style.paragraph_format.space_before = Pt(10); style.paragraph_format.space_after = Pt(6)

    cover_page(doc)
    doc.add_page_break()
    cover_page(doc, inner=True)
    doc.add_page_break()
    add_declaration(doc)
    doc.add_page_break()
    add_certificate(doc)

    doc.add_section(WD_SECTION.NEW_PAGE); configure_section(doc.sections[-1], page_numbers=True, number_format="lowerRoman", start=1)
    add_acknowledgement(doc)
    doc.add_page_break(); add_contents(doc)
    doc.add_page_break(); add_abstract(doc)
    doc.add_page_break(); add_lists(doc)

    doc.add_section(WD_SECTION.NEW_PAGE); configure_section(doc.sections[-1], page_numbers=True, number_format="decimal", start=1)
    add_chapter_1(doc)
    add_chapter_2(doc)
    add_chapter_3(doc)
    add_chapter_4(doc)
    add_chapter_5(doc)
    add_chapter_6(doc)
    add_chapter_7(doc)
    add_references(doc)
    add_appendices(doc)

    doc.core_properties.title = "Multimodal RAG for Circuit Diagrams Project Report"
    doc.core_properties.subject = "Minor Project Report"
    doc.core_properties.author = "Aastha Raj Singh, Kushagra Pandey, Abhi Rana"
    doc.save(OUT_FILE)
    print(OUT_FILE)


if __name__ == "__main__":
    build()
