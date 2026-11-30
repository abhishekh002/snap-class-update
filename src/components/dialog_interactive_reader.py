import io
import mimetypes
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import streamlit as st
from google.genai import errors
from docx import Document
from docx.opc.exceptions import PackageNotFoundError as DocxPackageNotFoundError
from pptx import Presentation
from pptx.exc import PackageNotFoundError as PptxPackageNotFoundError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from src.ai.digitizer import explain_note_concept
from src.ai.agent import ask_snapclass_ai
from src.components.assessment_flow import render_assessment_tab
from src.components.markdown_utils import sanitize_mermaid_blocks
from src.components.live_test import render_live_test_tab
from src.components.tts_player import render_tts_player
from src.database.notes_db import get_note_download


MAX_PREVIEW_CHARS = 8000


def _limit_preview(text: str) -> str:
    if len(text) > MAX_PREVIEW_CHARS:
        return text[:MAX_PREVIEW_CHARS].rstrip() + "\n\n*Preview truncated.*"
    return text


def _extract_document_text(file_bytes: bytes, suffix: str) -> str:
    if suffix in {".txt", ".md", ".markdown"}:
        text = file_bytes[: MAX_PREVIEW_CHARS + 1].decode(
            "utf-8-sig", errors="replace"
        )
        return _limit_preview(text)

    if suffix == ".pdf":
        pages = []
        char_count = 0
        for page_number, page in enumerate(
            PdfReader(io.BytesIO(file_bytes)).pages, start=1
        ):
            page_text = page.extract_text() or ""
            if not page_text.strip():
                continue
            page_text = f"### Page {page_number}\n\n{page_text.strip()}"
            pages.append(page_text)
            char_count += len(page_text)
            if char_count > MAX_PREVIEW_CHARS:
                break
        return _limit_preview("\n\n".join(pages))

    if suffix == ".docx":
        document = Document(io.BytesIO(file_bytes))
        parts = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
        for table in document.tables:
            parts.extend(
                " | ".join(cell.text.strip() for cell in row.cells)
                for row in table.rows
            )
        return _limit_preview("\n\n".join(parts))

    if suffix == ".pptx":
        presentation = Presentation(io.BytesIO(file_bytes))
        slides = []
        char_count = 0
        for slide_number, slide in enumerate(presentation.slides, start=1):
            parts = []
            for shape in slide.shapes:
                if shape.has_text_frame and shape.text.strip():
                    parts.append(shape.text.strip())
                if shape.has_table:
                    parts.extend(
                        " | ".join(cell.text.strip() for cell in row.cells)
                        for row in shape.table.rows
                    )
            if parts:
                slide_text = f"### Slide {slide_number}\n\n" + "\n\n".join(parts)
                slides.append(slide_text)
                char_count += len(slide_text)
                if char_count > MAX_PREVIEW_CHARS:
                    break
        return _limit_preview("\n\n".join(slides))

    if suffix == ".zip":
        with ZipFile(io.BytesIO(file_bytes)) as archive:
            names = archive.namelist()
        if not names:
            return "The ZIP archive is empty."
        return _limit_preview(
            "Files in this archive:\n\n" + "\n".join(f"- {name}" for name in names[:200])
        )

    return ""


@st.dialog("📖 Interactive Living Note Reader", width="large")
def interactive_reader_dialog(note: dict):
    st.subheader(f"📖 {note.get('title', 'Study Note')}")
    st.caption(f"Subject: **{note.get('subject_name')}** | Teacher: **{note.get('teacher_name')}** | Uploaded: {note.get('created_at')}")

    note_content = note.get("description", "")
    preview_content = note_content
    file_path = note.get("file_path")
    preview_notice = None
    note_download = None
    note_file_bytes = None
    if (
        "(AI Blackboard Notes)" in str(note.get("title") or "")
        and str(note.get("file_name") or "").endswith("_digitized_notes.md")
    ):
        st.info(
            "This older digitized note only saved its Markdown transcription. "
            "Its original blackboard photo was not stored and cannot be recovered from this note."
        )
    if file_path:
        try:
            note_download = get_note_download(note)
        except Exception as error:
            preview_notice = f"Could not load the original file: {error}"
        else:
            if note_download:
                note_file_bytes = note_download[0]

    preview_image = False
    if file_path:
        if note_file_bytes is None:
            if not preview_notice:
                preview_notice = "The original file is not available."
        else:
            suffix = Path(note.get("file_name") or file_path).suffix.lower()
            if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
                preview_image = True
            elif suffix in {".txt", ".md", ".markdown", ".pdf", ".docx", ".pptx", ".zip"}:
                try:
                    extracted_content = _extract_document_text(note_file_bytes, suffix)
                except (
                    BadZipFile,
                    DocxPackageNotFoundError,
                    OSError,
                    PdfReadError,
                    PptxPackageNotFoundError,
                    ValueError,
                ) as error:
                    preview_notice = f"Could not preview this file: {error}"
                else:
                    if extracted_content.strip():
                        preview_content = extracted_content
                        if suffix != ".zip":
                            note_content = extracted_content
                    elif suffix == ".pdf":
                        preview_notice = (
                            "No selectable text was found. This may be a scanned PDF; "
                            "download the original file to view it."
                        )
                    else:
                        preview_notice = "No readable text was found in this file."
            elif suffix == ".ppt":
                preview_notice = (
                    "Legacy PowerPoint files cannot be previewed. Please download "
                    "the original or upload it as a .pptx file."
                )
            else:
                preview_notice = (
                    f"Preview is not supported for {suffix or 'this file type'}. "
                    "You can still download the original file."
                )

    if (
        "(AI Blackboard Notes)" in str(note.get("title") or "")
        and note_file_bytes
        and Path(note.get("file_name") or "").suffix.lower() == ".md"
    ):
        try:
            preview_content = note_file_bytes.decode("utf-8-sig")
            note_content = preview_content
        except UnicodeDecodeError:
            preview_notice = "The digitized note file is not valid UTF-8 Markdown."

    preview_content = sanitize_mermaid_blocks(preview_content)
    note_content = sanitize_mermaid_blocks(note_content)

    read_aloud_text = str(preview_content or "").strip()
    if not read_aloud_text:
        read_aloud_text = str(note_content or "").strip()
    if not read_aloud_text:
        read_aloud_text = str(note.get("title") or "").strip()
    if not read_aloud_text:
        read_aloud_text = "No readable text is available for this note."
        st.info("No note text was found; Play will read this message.")
    st.html(
        """
        <style>
        .stDialog > div:has(#note-reader-player-anchor) {
            overflow: visible !important;
        }
        .stDialog div[data-testid="stVerticalBlock"]:has(#note-reader-player-anchor)
        > div[data-testid="stElementContainer"]:has(> iframe[title="st.iframe"]) {
            position: sticky;
            top: 0;
            z-index: 10;
            padding: 0.4rem 0;
            background: #0e1117;
        }
        </style>
        <div id="note-reader-player-anchor" style="font-size:1.1rem;font-weight:600;">
            🔊 Listen to this note
        </div>
        """
    )
    render_tts_player(read_aloud_text, f"note_content_{note['id']}")

    st.markdown("""
        <style>
            .stDialog div[data-testid="stTabs"] > div[role="tablist"] {
                display: flex;
                gap: .55rem;
                padding: .45rem;
                border: 0;
                border-radius: 999px;
                background: #fff0f8;
            }
            .stDialog div[data-testid="stTabs"] button[role="tab"] {
                flex: 1 1 0;
                min-height: 3rem;
                border: 1px solid #ed3b9d;
                border-radius: 999px;
                background: #ed3b9d;
                color: #fff !important;
                font-weight: 700;
                transition: transform .18s ease, box-shadow .18s ease;
            }
            .stDialog div[data-testid="stTabs"] button[role="tab"] * {
                color: #fff !important;
            }
            .stDialog div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] {
                background: #c9257e;
                border-color: #c9257e;
                box-shadow: 0 5px 14px rgba(201,37,126,.22);
            }
            .stDialog div[data-testid="stTabs"] button[role="tab"]:hover {
                transform: translateY(-1px);
                box-shadow: 0 5px 14px rgba(201,37,126,.2);
            }
            .stDialog [data-testid="stFormSubmitButton"] button,
            .stDialog [data-testid="stButton"] button[kind="primary"] {
                border: 1px solid #ed3b9d !important;
                border-radius: 999px !important;
                background: #ed3b9d !important;
                color: #fff !important;
                font-weight: 700 !important;
                box-shadow: 0 5px 14px rgba(201,37,126,.16) !important;
            }
            .stDialog [data-testid="stFormSubmitButton"] button:hover,
            .stDialog [data-testid="stButton"] button[kind="primary"]:hover {
                border-color: #c9257e !important;
                background: #c9257e !important;
                transform: translateY(-1px);
            }
            .note-question-heading {
                margin: .25rem 0 1rem;
                padding: 18px 20px;
                border: 1px solid #f4c5df;
                border-left: 5px solid #ed3b9d;
                border-radius: 16px;
                background: linear-gradient(120deg,#fff7fb,#fff0f8);
            }
            .note-question-heading span {
                color: #c9257e;
                font-size: .68rem;
                font-weight: 700;
                letter-spacing: .13em;
                text-transform: uppercase;
            }
            .note-question-heading h3 {
                margin: 5px 0 0;
                color: #48243a;
                font-size: 1.25rem;
            }
            @media (max-width: 640px) {
                .stDialog div[data-testid="stTabs"] > div[role="tablist"] {
                    flex-wrap: wrap;
                    border-radius: 18px;
                }
                .stDialog div[data-testid="stTabs"] button[role="tab"] {
                    flex-basis: 100%;
                }
            }
        </style>
    """, unsafe_allow_html=True)

    tab_read, tab_assessment, tab_live_test, tab_qa = st.tabs(
        ["📖 Read & Explain", "📝 Assessment", "⏱️ Live Tests", "💬 Talk to Note"]
    )

    with tab_read:
        st.markdown("### Document Content")
        with st.container(height=260, border=True):
            if preview_image and note_file_bytes:
                st.image(note_file_bytes, width="stretch")
                if note_content:
                    st.markdown(note_content)
            else:
                st.markdown(
                    preview_content
                    if preview_content
                    else "*No text preview available for this document.*"
                )
        if preview_notice:
            st.info(preview_notice)

        col_dl, col_eli5 = st.columns([1, 1])
        with col_dl:
            download = note_download
            if not file_path:
                try:
                    download = get_note_download(note)
                except Exception as error:
                    st.error(f"Could not download this note: {error}")
                    download = None
            if download:
                file_bytes, file_name = download
                st.download_button(
                    label=(
                        "⬇️ Download Original Image"
                        if Path(file_name).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
                        else "⬇️ Download Original File"
                    ),
                    data=file_bytes,
                    file_name=file_name,
                    mime=(
                        mimetypes.guess_type(file_name)[0]
                        or "application/octet-stream"
                    ),
                    key=f"reader_dl_{note['id']}",
                    on_click="ignore",
                    width="stretch",
                )
                if (
                    "(AI Blackboard Notes)" in str(note.get("title") or "")
                    and Path(file_name).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
                    and note_content.strip()
                ):
                    notes_title = str(note.get("title") or "Digitized Notes")
                    safe_name = "".join(
                        character if character.isalnum() or character in "-_" else "_"
                        for character in notes_title
                    ).strip("_") or "digitized_notes"
                    notes_bytes = f"# {notes_title}\n\n{note_content}\n".encode("utf-8")
                    st.download_button(
                        label="⬇️ Download Digitized Notes (.md)",
                        data=notes_bytes,
                        file_name=f"{safe_name}.md",
                        mime="text/markdown; charset=utf-8",
                        key=f"reader_md_dl_{note['id']}",
                        on_click="ignore",
                        width="stretch",
                    )
        with col_eli5:
            eli5_cache_key = f"eli5_cache_{note['id']}"
            if st.button(
                "💡 Explain in Simple Terms (ELI5)",
                type="primary",
                key=f"eli5_btn_{note['id']}",
                width="stretch",
            ):
                if eli5_cache_key not in st.session_state:
                    try:
                        with st.spinner("AI Tutor is simplifying the concepts..."):
                            simplified = explain_note_concept(note_content)
                    except errors.ServerError:
                        st.warning(
                            "Gemini is temporarily busy. Please wait a moment and try again."
                        )
                    except errors.APIError as error:
                        st.error(f"Could not simplify this note: {error}")
                    else:
                        st.session_state[eli5_cache_key] = simplified

        if eli5_cache_key in st.session_state:
            explanation = st.session_state[eli5_cache_key]
            with st.popover(
                "💡 Open simplified explanation",
                icon=":material/auto_awesome:",
                width="stretch",
            ):
                st.markdown("### 💡 Simplified Explanation")
                st.markdown(sanitize_mermaid_blocks(explanation))
                render_tts_player(explanation, f"eli5_{note['id']}")

    with tab_assessment:
        render_assessment_tab(note)

    with tab_live_test:
        render_live_test_tab(note, note_content)

    with tab_qa:
        st.markdown("""
            <section class="note-question-heading">
              <span>Nexusclass AI Tutor</span>
              <h3>Ask Any Question About This Note</h3>
            </section>
        """, unsafe_allow_html=True)
        doc_q = st.text_input("Ask AI Tutor about this lecture:", placeholder="e.g. What is the difference between step 2 and step 3?", key=f"doc_q_{note['id']}")
        if st.button("Ask Question", key=f"btn_doc_q_{note['id']}"):
            if doc_q.strip():
                with st.spinner("Analyzing document..."):
                    prompt = f"Regarding the following lecture notes:\n\n{note_content}\n\nStudent asks: {doc_q}\nProvide a clear, direct answer."
                    ans = ask_snapclass_ai(prompt)
                    st.session_state[f"qa_ans_{note['id']}"] = ans

        if f"qa_ans_{note['id']}" in st.session_state:
            st.markdown("#### Answer:")
            st.markdown(
                sanitize_mermaid_blocks(
                    st.session_state[f"qa_ans_{note['id']}"]
                )
            )
            render_tts_player(
                st.session_state[f"qa_ans_{note['id']}"],
                f"note_answer_{note['id']}",
            )
