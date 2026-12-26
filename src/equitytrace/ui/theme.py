"""The demo's mark, wordmark and the few styles Streamlit's own theme cannot set.

Colours, type and corner radius live in ``.streamlit/config.toml``. Everything here is a
constant: no user or database text ever reaches ``st.html``, and nothing is loaded from the
internet. If a future Streamlit renames an element, the page falls back to its plain look.
"""

from __future__ import annotations

import base64

import streamlit as st

# A stepped record of evidence, cut by the "as-of" line: solid up to it, faint after it.
_MARK = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="32" height="32">'
    '<rect width="32" height="32" rx="6" fill="#17607A"/>'
    '<path d="M6 23h6v-6h7" fill="none" stroke="#FFFFFF" stroke-width="2.5"/>'
    '<path d="M19 17v-6h7" fill="none" stroke="#FFFFFF" stroke-width="2.5" '
    'stroke-opacity="0.45" stroke-dasharray="2.5 2"/>'
    '<path d="M19 5v22" fill="none" stroke="#F2C879" stroke-width="2"/></svg>'
)
PAGE_ICON = _MARK

_MARK_URI = "data:image/svg+xml;base64," + base64.b64encode(_MARK.encode()).decode()
_WORDMARK = (
    f'<div class="et-brand"><img src="{_MARK_URI}" alt="" width="32" height="32">'
    '<span class="et-name">EquityTrace</span>'
    '<span class="et-tag">Transparent equity research</span></div>'
)

_CSS = """
.stMainBlockContainer { max-width: 76rem; padding-top: 1.5rem; padding-bottom: 4rem; }
.stAppHeader { background: transparent; height: 0; min-height: 0; }
.et-brand { display: flex; align-items: center; gap: 0.625rem; }
.et-name { font-size: 1.25rem; font-weight: 700; letter-spacing: -0.01em; }
.et-tag { font-size: 0.875rem; opacity: 0.75; }

/* Navigation: one row of labels; it scrolls sideways on a narrow screen. */
.st-key-screen, .st-key-screen .stRadio { width: 100%; }
.st-key-screen [role="radiogroup"] {
  position: relative; flex-wrap: nowrap; overflow-x: auto; gap: 0.25rem; padding: 3px;
  scrollbar-width: thin;
}
.st-key-screen [role="radiogroup"] > div { flex: 0 0 auto; }
.st-key-screen [data-testid="stRadioOption"] {
  margin: 0; padding: 0.4rem 0.75rem; border-radius: 0.375rem; cursor: pointer;
}
.st-key-screen [data-testid="stRadioOption"] > div > div:not([data-testid]) { display: none; }
.st-key-screen [data-testid="stRadioOption"] p { white-space: nowrap; }
.st-key-screen [data-testid="stRadioOption"]:hover { background: rgba(110, 135, 148, 0.16); }
.st-key-screen [data-testid="stRadioOption"][data-selected="true"] { background: #17607A; }
.st-key-screen [data-testid="stRadioOption"][data-selected="true"] p {
  color: #FFFFFF; font-weight: 600;
}
.st-key-screen [data-testid="stRadioOption"]:has(input:focus-visible) {
  outline: 2px solid currentColor; outline-offset: 1px;
}

/* Streamlit fades captions below the 4.5:1 contrast that small text needs. */
[data-testid="stCaptionContainer"] { opacity: 0.8; }

/* The synthetic-data note stays in view while the page scrolls. */
[data-testid="stLayoutWrapper"]:has(> .st-key-et_note) { position: sticky; top: 0; z-index: 50; }
.st-key-et_note [data-testid="stAlertContainer"] { padding: 0.375rem 0.75rem; }
.st-key-et_note p { font-size: 0.875rem; }
"""


def apply_theme() -> None:
    """Add the static styles. Call once per run, before any other element."""
    st.html(f"<style>{_CSS}</style>")


def wordmark() -> None:
    st.html(_WORDMARK)
