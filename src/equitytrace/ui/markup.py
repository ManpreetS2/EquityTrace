"""The one place where the screens hand HTML to Streamlit.

Every builder that puts stored or typed text into HTML passes it through :func:`esc` first.
"""

from __future__ import annotations

from datetime import date, datetime
from html import escape

import streamlit as st

from equitytrace.demo.views import EASTERN


def esc(value: object) -> str:
    """Text as data: safe inside an element and inside a quoted attribute."""
    return escape(str(value), quote=True)


def show(html: str) -> None:
    st.html(html)


def fmt_day(value: datetime | date) -> str:
    """A day as people read it, such as 29 Feb 2024. A moment is read in New York time."""
    day = value.astimezone(EASTERN).date() if isinstance(value, datetime) else value
    return f"{day.day} {day:%b %Y}"
