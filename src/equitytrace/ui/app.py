"""Streamlit entry point: ``streamlit run src/equitytrace/ui/app.py``.

A thin, local-only presentation layer. It prepares synthetic data and runs a
backtest only in response to explicit button clicks; every other rerun is a pure
read of already persisted state.
"""

from __future__ import annotations

import streamlit as st

from equitytrace.ui.components import SCREENS, synthetic_note
from equitytrace.ui.screens import (
    decisions,
    explorer,
    exports,
    methodology,
    overview,
    results,
    strategy,
)
from equitytrace.ui.state import get_service, persist_widget_state
from equitytrace.ui.theme import PAGE_ICON, apply_theme, wordmark

RENDERERS = {
    "Overview": overview.render,
    "Data explorer": explorer.render,
    "Strategy builder": strategy.render,
    "Results": results.render,
    "Inspect decisions": decisions.render,
    "Reports & exports": exports.render,
    "Methodology & guide": methodology.render,
}


def main() -> None:
    st.set_page_config(
        page_title="EquityTrace — Transparent Equity Research",
        page_icon=PAGE_ICON,
        layout="wide",
    )
    apply_theme()
    st.session_state.setdefault("screen", SCREENS[0])
    persist_widget_state()
    service = get_service()
    wordmark()
    st.radio("Screen", SCREENS, key="screen", horizontal=True, label_visibility="collapsed")
    synthetic_note()
    notice = st.session_state.pop("prepare_message", None)
    if notice:
        st.toast(str(notice))
    RENDERERS[str(st.session_state["screen"])](service)
    st.divider()
    st.caption(
        "Local offline demo. A research tool: not a trading application and not investment advice."
    )


if __name__ == "__main__":
    main()
