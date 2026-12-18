from pathlib import Path

import streamlit as st


def style_sunset(view: str):
    """Use a stable view name so widget reruns retain the visitor's scroll position."""
    scene = Path(__file__).with_name("sunset.html").read_text(encoding="utf-8")
    controller = Path(__file__).with_name("sunset.js").read_text(encoding="utf-8")
    st.markdown(scene, unsafe_allow_html=True)
    st.html(f'<script data-view="{view}">{controller}</script>', unsafe_allow_javascript=True)


def style_base_layout():
    st.markdown("""
        <style>
            @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Lora:wght@500;600;700&display=swap');

            :root {
                --sc-forest: #385844;
                --sc-sage: #829a79;
                --sc-terracotta: #b97453;
                --sc-coral: #c87869;
                --sc-cobalt: #dbe6d5;
                --sc-paper: #f5f3ec;
                --sc-card: #fffefa;
                --sc-ink: #26382e;
                --sc-muted: #65746a;
                --sc-line: #dce1d6;
            }

            #MainMenu, footer, header { visibility: hidden; }

            .stApp, [data-testid="stAppViewContainer"] {
                color: var(--sc-ink);
                background-color: var(--sc-paper);
            }

            .block-container { padding-top: 1.5rem !important; }

            h1, h2, h3, h4 {
                color: var(--sc-forest) !important;
                font-family: 'Lora', Georgia, serif !important;
                letter-spacing: -.025em;
            }

            h1 { font-size: clamp(2.1rem, 4vw, 3.25rem) !important; line-height: 1.12 !important; }
            h2 { font-size: clamp(1.65rem, 3vw, 2.15rem) !important; line-height: 1.2 !important; }

            body, input, textarea, select, [data-testid="stMarkdownContainer"],
            [data-testid="stWidgetLabel"] {
                font-family: 'DM Sans', 'Segoe UI', sans-serif;
            }

            [data-testid="stMarkdownContainer"] p { color: var(--sc-ink); }
            [data-testid="stWidgetLabel"],
            [data-testid="stCaptionContainer"],
            [data-testid="stMarkdownContainer"] small { color: var(--sc-muted) !important; }
            a { color: var(--sc-forest) !important; text-decoration-thickness: 1px; }

            .stButton > button,
            .stFormSubmitButton > button,
            .stDownloadButton > button {
                min-height: 2.65rem;
                padding: .55rem 1.15rem !important;
                border: 1.5px solid var(--sc-sage) !important;
                border-radius: 9px !important;
                background: #ffffff !important;
                color: var(--sc-forest) !important;
                font-weight: 600 !important;
                box-shadow: 0 3px 9px rgba(48,66,51,.09);
                transition: background-color .18s ease, color .18s ease, border-color .18s ease, transform .18s ease, box-shadow .18s ease;
            }

            .stButton > button p,
            .stFormSubmitButton > button p,
            .stDownloadButton > button p,
            .stButton > button span,
            .stFormSubmitButton > button span,
            .stDownloadButton > button span {
                color: inherit !important;
            }

            .stButton > button[kind="primary"],
            .stFormSubmitButton > button[kind="primary"],
            .stButton button[data-testid="stBaseButton-primary"],
            .stFormSubmitButton button[data-testid="stBaseButton-primary"] {
                border-color: var(--sc-forest) !important;
                background: var(--sc-forest) !important;
                color: #fffefa !important;
            }

            .stButton > button[kind="secondary"],
            .stFormSubmitButton > button[kind="secondary"],
            .stButton button[data-testid="stBaseButton-secondary"] {
                border-color: #c9b996 !important;
                background: #f8f5ed !important;
                color: #5d674f !important;
            }

            .stButton > button[kind="tertiary"] {
                border-color: #dedfd5 !important;
                background: #f2f3ed !important;
                color: var(--sc-forest) !important;
                box-shadow: none;
            }

            .stButton > button:hover,
            .stFormSubmitButton > button:hover,
            .stDownloadButton > button:hover {
                border-color: var(--sc-sage) !important;
                background: #e6ece1 !important;
                color: var(--sc-forest) !important;
                transform: translateY(-1px);
                box-shadow: 0 5px 12px rgba(38,56,46,.1);
            }

            .stButton > button[kind="primary"]:hover,
            .stFormSubmitButton > button[kind="primary"]:hover,
            .stButton button[data-testid="stBaseButton-primary"]:hover {
                border-color: #294a36 !important;
                background: #294a36 !important;
                color: white !important;
            }

            .stButton > button[kind="secondary"]:hover,
            .stButton button[data-testid="stBaseButton-secondary"]:hover {
                border-color: #a58b58 !important;
                background: #f1ebdc !important;
                color: #385844 !important;
            }

            .stButton > button:focus-visible,
            .stFormSubmitButton > button:focus-visible,
            .stDownloadButton > button:focus-visible {
                outline: 3px solid rgba(185,116,83,.55) !important;
                outline-offset: 2px;
            }

            input, textarea, [data-baseweb="select"] > div {
                border-color: #ded7c8 !important;
                border-radius: 8px !important;
                background-color: #fffefa !important;
            }

        </style>
    """, unsafe_allow_html=True)
