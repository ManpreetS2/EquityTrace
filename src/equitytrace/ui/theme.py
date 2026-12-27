"""The demo's look: every colour, size and shape that Streamlit's own theme cannot set.

Two places hold the whole look. ``.streamlit/config.toml`` has the font, the corner radius and the
colours of what Streamlit draws. ``LOOK`` below has the colours of what EquityTrace draws, each for
light and dark. To change the look, change those two and the font files in ``static/``; the rules
under ``_CSS`` only use the names. Movement has its own switches in ``MOTION``.

Everything here is a constant: no user or database text reaches this file, and nothing is loaded
from the internet. If a future Streamlit renames an element, the page falls back to its plain look.
"""

from __future__ import annotations

import base64
from typing import Any

import streamlit as st

# name: (light, dark)
LOOK: dict[str, tuple[str, str]] = {
    "page": ("#FFFFFF", "#0C1513"),
    "ink": ("#0B2622", "#E8F0ED"),
    "muted": ("#4A5E59", "#A9BAB5"),
    "hair": ("#DFE7E4", "#2A3834"),  # thin lines
    "zero": ("#8AA29B", "#6C827B"),  # the line at the starting value
    "heavy": ("#00463C", "#8FD9C4"),  # the bar above a card
    "accent": ("#00705F", "#8FD9C4"),  # ranks and dots
    "bad": ("#C23A24", "#FF8F7C"),
    "hot": ("#FF6F59", "#FF6F59"),  # the chosen day
    "hot-ink": ("#2A0B06", "#2A0B06"),
    "strategy": ("#00463C", "#E6F5C8"),
    "bench": ("#7D918B", "#8A9C97"),
    "bench-ink": ("#566A64", "#A9BAB5"),
    "note": ("#E6F5C8", "#2B3A1F"),
    "note-ink": ("#0B2622", "#E6F5C8"),
    # On the band.
    "band": ("#00463C", "#00332B"),
    "band-ink": ("#FFFFFF", "#FFFFFF"),
    "band-muted": ("#CBDDD8", "#BFD3CD"),
    "band-rule": ("#40756D", "#33615A"),
    "band-later": ("#A3BFBA", "#99B5AF"),  # a filing that came out later
    "band-held": ("#E6F5C8", "#E6F5C8"),
    "band-button": ("#FFFFFF", "#FFFFFF"),
    "band-button-ink": ("#00463C", "#00332B"),
}
# The shape of a mark on the date line: width, height, radius.
MARK_SHAPE = ("16px", "16px", "50%")

# Movement. One switch per motion: set ``on`` to False to remove it, or change its length in
# milliseconds. A reader who asks their system for less motion gets none of it, only the change.
MOTION: dict[str, dict[str, Any]] = {
    # The date line is dragged, and its line glides to the day. Off: the normal slider is back.
    "date_line": {"on": True, "ms": 260},
    # The "Result so far" figures roll from the old value to the new one.
    "figures": {"on": True, "ms": 280},
    # The solid part of the result grows or shrinks to the day; values can be read off the lines.
    "chart": {"on": True, "ms": 260},
    # The menu marker slides to the open screen, and buttons give a little when pressed.
    "menu": {"on": True, "ms": 260, "press_ms": 120, "press_scale": 0.97},
}
EASE = "cubic-bezier(0.16, 1, 0.3, 1)"  # quick start, soft stop

# A stepped record of evidence, cut by the chosen day: solid up to it, faint after it.
_STEPS = (
    '<path d="M3 24h9v-8h7" fill="none" stroke="#FFFFFF" stroke-width="3"/>'
    '<path d="M19 16V8h10" fill="none" stroke="#FFFFFF" stroke-width="3" '
    'stroke-opacity="0.55" stroke-dasharray="3 2.5"/>'
    f'<path d="M19 3v26" fill="none" stroke="{LOOK["hot"][0]}" stroke-width="3"/></svg>'
)
_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="32" height="32">'
PAGE_ICON = f'{_SVG}<rect width="32" height="32" rx="6" fill="{LOOK["band"][0]}"/>{_STEPS}'
_MARK_URI = "data:image/svg+xml;base64," + base64.b64encode((_SVG + _STEPS).encode()).decode()
_WORDMARK = (
    f'<div class="et-brand"><img src="{_MARK_URI}" alt="" width="28" height="28">'
    "<span>EquityTrace</span></div>"
)

_NAMES = "".join(f"--et-{name}:light-dark({day},{night});" for name, (day, night) in LOOK.items())
_SHAPE = "".join(f"--et-mark-{side}:{size};" for side, size in zip("whr", MARK_SHAPE, strict=True))
_CSS = """
/* ---- the page: a full-width band, the note, then the body */
.stMainBlockContainer { max-width: none; padding: 0; }
.stMainBlockContainer > [data-testid="stVerticalBlock"] { gap: 0; }
.stAppHeader { background: transparent; height: 0; min-height: 0; }
.stApp { font-variant-numeric: tabular-nums; }
.st-key-et_hero, .st-key-et_body, .st-key-et_note {
  padding-inline: max(var(--et-g), calc(50vw - 44rem));
}
.st-key-et_hero {
  background: var(--et-band); color: var(--et-band-ink); padding-bottom: 2.125rem; gap: 1.25rem;
}
.st-key-et_body { padding-top: 3.25rem; padding-bottom: 4rem; }
.st-key-et_body h2 { letter-spacing: -0.01em; line-height: 1.1; padding: 0 0 0.75rem; }
.st-key-et_body h4 { padding: 0 0 0.375rem; }
.st-key-et_body [data-testid="stElementContainer"]:has(h2):not(:first-child) {
  margin-top: 2.5rem; }
.et-sr {
  position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%);
}
[data-testid="stCaptionContainer"] { opacity: 1; color: var(--et-muted); max-width: 60rem; }
[data-testid="stCaptionContainer"] p { color: inherit; }

/* ---- the note stays in view: at the bottom edge until its own place comes up, then on top */
[data-testid="stLayoutWrapper"]:has(> .st-key-et_note) {
  position: sticky; top: 0; bottom: 0; z-index: 50;
}
.st-key-et_note { background: var(--et-note); color: var(--et-note-ink); }
.st-key-et_note p { margin: 0; padding: 0.5rem 0; font-size: 0.875rem; line-height: 1.4; }

/* ---- navigation: one row of words that scrolls sideways on a narrow screen */
.st-key-et_bar { padding-top: 1.125rem; flex-wrap: nowrap; gap: 1.5rem; }
.st-key-et_bar > :first-child { flex: none; width: auto; }
.et-brand {
  display: flex; align-items: center; gap: 0.625rem; font-size: 1.1875rem; font-weight: 700;
  white-space: nowrap;
}
.et-brand img { display: block; }
.st-key-et_bar > .st-key-screen { flex: 1 1 0; min-width: 0; }
.st-key-screen .stRadio { width: 100%; }
.st-key-screen [role="radiogroup"] {
  position: relative; display: flex; flex-wrap: nowrap; overflow-x: auto; gap: 1.625rem;
  padding: 4px; scrollbar-width: none;
}
.st-key-screen [role="radiogroup"] > :first-child { margin-left: auto; }
.st-key-screen [role="radiogroup"] > div { flex: 0 0 auto; }
.st-key-screen [data-testid="stRadioOption"] {
  margin: 0; padding: 0.375rem 0 0.25rem; min-height: 2.25rem; border-radius: 0; cursor: pointer;
  border-bottom: 3px solid transparent;
}
.st-key-screen [data-testid="stRadioOption"] > div > div:not([data-testid]) { display: none; }
.st-key-screen [data-testid="stRadioOption"] p {
  white-space: nowrap; font-size: 0.9375rem; color: var(--et-band-ink);
}
@media (hover: hover) {
  .st-key-screen [data-testid="stRadioOption"]:hover { border-color: var(--et-band-later); }
}
.st-key-screen [data-testid="stRadioOption"][data-selected="true"] { border-color: var(--et-hot);
  }
.st-key-screen [data-testid="stRadioOption"][data-selected="true"] p { font-weight: 700; }
.st-key-screen [data-testid="stRadioOption"][data-focus-visible] {
  outline: 2px solid var(--et-band-ink); outline-offset: 1px;
}
/* The marker slides where the browser can tie it to the chosen word; elsewhere it just moves. */
@supports (anchor-name: --a) and (left: anchor(--a left)) {
  .stApp:has(.et-moves) .st-key-screen [data-testid="stRadioOption"][data-selected="true"] {
    anchor-name: --et-open; border-color: transparent;
  }
  .stApp:has(.et-moves) .st-key-screen [role="radiogroup"]::after {
    content: ""; position: absolute; height: 3px; background: var(--et-hot); pointer-events: none;
    left: anchor(--et-open left); width: anchor-size(--et-open width);
    top: calc(anchor(--et-open bottom) - 3px);
    transition: left var(--et-menu-ms) var(--et-ease), width var(--et-menu-ms) var(--et-ease);
  }
}

/* ---- the headline and what stands beside it */
.st-key-et_hero h1 {
  margin: 0; padding: 0; font-size: clamp(2.125rem, 4.2vw, 3.75rem); line-height: 1.03;
  font-weight: 700; letter-spacing: -0.02em; text-wrap: balance; color: inherit;
  overflow-wrap: anywhere;
}
.et-lead { margin: 0; font-size: 1.125rem; line-height: 1.5; max-width: 46ch; }
.et-hint { margin: 0; font-size: 0.9375rem; color: var(--et-band-muted); }
.st-key-et_hero label p, .st-key-et_hero [data-testid="stCaptionContainer"] {
  color: var(--et-band-muted);
}
.st-key-et_hero :is(.stButton, .stPopover) button {
  min-height: 2.75rem; padding-inline: 1.125rem; border: 0; border-radius: var(--et-r);
  background: var(--et-band-button); color: var(--et-band-button-ink);
}
.st-key-et_hero .stButton button p { font-weight: 600; }
.st-key-et_hero :is(.stButton, .stPopover) button:hover:enabled { filter: brightness(0.93); }
.st-key-et_hero .stButton button:is(:disabled, :disabled:hover) {
  opacity: 0.45; background: var(--et-band-button); color: var(--et-band-button-ink);
}
/* The saved run is a quiet choice, not an action. */
.st-key-et_hero .stPopover button {
  background: transparent; color: var(--et-band-ink); padding-inline: 0; min-height: 2.25rem;
}
.st-key-et_hero .stPopover button p {
  font-size: 0.9375rem; text-decoration: underline; text-underline-offset: 4px;
  text-decoration-color: var(--et-band-later);
}
.st-key-et_hero :is(button, input, [tabindex]):focus-visible {
  outline: 3px solid var(--et-hot); outline-offset: 2px; box-shadow: none;
}

/* ---- the normal slider, where the date line cannot be dragged */
.st-key-et_day [data-testid="stSliderTickBar"],
.st-key-et_day [data-testid="stSliderThumbValue"] { display: none; }
.st-key-et_day .stSlider { padding-inline: 0.5rem; }
.st-key-et_day .stSlider [role="group"] > div > div:first-child {
  background: var(--et-band-rule); height: 5px; border-radius: 3px;
}
.st-key-et_day .stSlider [role="group"] > div > div:nth-child(2) { background: var(--et-hot); }

/* ---- the date line */
.st-key-et_linebox { position: relative; }
.et-line {
  position: relative; --et-l: 11.875rem; --et-e: 3.25rem; padding-top: 2.25rem; margin-top: 1rem;
  max-width: 100%;
}
.et-lane {
  display: grid; grid-template-columns: var(--et-l) minmax(0, 1fr) var(--et-e);
  align-items: center; height: 2.375rem;
}
.et-lane > b {
  font-weight: 500; font-size: 0.9375rem; white-space: nowrap; overflow: hidden;
  text-overflow: ellipsis; padding-right: 0.75rem;
}
.et-lane.et-held > b { font-weight: 700; }
.et-lane > span {
  font-size: 0.875rem; font-weight: 700; text-align: right; color: var(--et-band-held);
}
.et-track { position: relative; height: 100%; }
.et-track::before {
  content: ""; position: absolute; inset: 50% 0 auto; border-top: 1px solid var(--et-band-rule);
}
.et-track i, .et-key i {
  width: var(--et-mark-w); height: var(--et-mark-h); border-radius: var(--et-mark-r);
}
.et-track i {
  position: absolute; top: 50%; translate: -50% -50%; z-index: 2;
}
.et-now { background: var(--et-band-ink); }
.et-later {
  border: 2px dashed var(--et-band-muted); background: var(--et-band);
  box-shadow: 0 0 0 3px var(--et-band); /* keeps the date line clear of the dashes */
}
.et-used {
  background: var(--et-band-held);
  box-shadow: 0 0 0 4px var(--et-band), 0 0 0 6px var(--et-band-held);
}
.et-over {
  position: absolute; top: 0; bottom: 1.75rem; left: var(--et-l); right: var(--et-e);
  pointer-events: none; z-index: 1;
}
.et-ptr { position: absolute; top: 0; bottom: 0; width: 0; z-index: 3; }
.et-over .et-ptr { z-index: 1; }
.et-ptr::before {
  content: ""; position: absolute; top: 1.5rem; bottom: 0; left: -1.5px; width: 3px;
  background: var(--et-hot);
}
.et-ptr b {
  position: absolute; top: 0; left: 0; background: var(--et-hot); color: var(--et-hot-ink);
  padding: 0.1875rem 0.625rem; font-size: 0.875rem; line-height: 1.375rem; white-space: nowrap;
  border-radius: var(--et-r); font-weight: 700;
}
.et-years {
  position: relative; height: 1.75rem; margin: 0 var(--et-e) 0 var(--et-l); font-size: 0.875rem;
  color: var(--et-band-muted);
}
.et-years span { position: absolute; top: 0.375rem; }
.et-key {
  display: flex; flex-wrap: wrap; gap: 0.5rem 1.75rem; padding-top: 1rem; font-size: 0.875rem;
  color: var(--et-band-muted);
}
.et-key span { display: inline-flex; align-items: center; gap: 0.75rem; }
.et-key i { scale: 0.75; flex: none; }
/* Many companies: lower rows that scroll in a box of their own, under the date and above the years.
   The box is a little wider, so that its scrollbar stands beside the rows and not on them. */
.et-many { container-type: inline-size; }
.et-scroll {
  max-height: 32rem; overflow-y: auto; margin-right: -1rem;
  scrollbar-color: var(--et-band-later) transparent; scrollbar-width: thin;
}
.et-many .et-lane { height: 1.75rem; width: 100cqw; }
.et-scroll:focus-visible { outline: 3px solid var(--et-hot); outline-offset: 2px; }

/* ---- dragging the date */
.st-key-et_motion, [data-testid="stLayoutWrapper"]:has(> .st-key-et_motion),
.st-key-et_top, [data-testid="stLayoutWrapper"]:has(> .st-key-et_top) {
  position: absolute; width: 1px; height: 1px; overflow: hidden;
}
[data-et-live] :is(.et-line, .et-plot) { touch-action: pan-y; cursor: ew-resize; }
[data-et-live] .et-lane > b { cursor: default; }
[data-et-live] .et-ptr b { cursor: grab; pointer-events: auto; }
[data-et-live] .et-ptr b::before, [data-et-live] .et-ptr b::after {
  content: ""; display: inline-block; width: 0.3125rem; height: 0.3125rem;
  margin: 0 0.4rem 0.1rem 0;
  border: solid currentColor; border-width: 0 0 2px 2px; rotate: 45deg;
}
[data-et-live] .et-ptr b::after { margin: 0 0 0.1rem 0.4rem; rotate: 225deg; }
[data-et-drag], [data-et-drag] * { cursor: grabbing !important; user-select: none; }
[data-et-focus] .et-ptr b { outline: 3px solid var(--et-band-ink); outline-offset: 2px; }

/* ---- what it held */
.et-picks { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 2.25rem 2.75rem; }
.et-picks article {
  border-top: 4px solid var(--et-heavy); padding-top: 1rem; display: grid; gap: 0.625rem;
  align-content: start;
}
.et-picks header { display: flex; gap: 0.75rem; align-items: center; }
.et-picks em {
  font-style: normal; font-size: 2.75rem; font-weight: 700; line-height: 1;
  color: var(--et-accent);
}
.et-picks em.et-norank { font-size: 1rem; }
.et-picks header > div { min-width: 0; }
.et-picks h3 {
  margin: 0; padding: 0; font-size: 1.125rem; line-height: 1.2; overflow-wrap: anywhere;
}
.et-picks small { font-size: 0.875rem; color: var(--et-muted); }
.et-picks strong { margin-left: auto; font-size: 1.375rem; }
.et-picks p { margin: 0; }
.et-picks .et-how { font-size: 0.875rem; color: var(--et-muted); }
.et-picks ul { list-style: none; margin: 0; padding: 0; font-size: 0.875rem; }
.et-picks li {
  display: flex; gap: 0.5rem; align-items: center; margin: 0; padding: 0.1875rem 0;
  font-size: inherit;
}
.et-picks li i {
  width: 0.6875rem; height: 0.6875rem; border-radius: 50%; background: var(--et-accent);
  flex: none;
}
.et-picks li span { margin-left: auto; color: var(--et-muted); text-align: right; }
.et-picks li.et-leak, .et-picks li.et-leak span { color: var(--et-bad); font-weight: 700; }
.et-picks li.et-leak i { background: none; border: 2px dashed var(--et-bad); }

/* ---- the result: solid up to the chosen day, faint after it */
.st-key-et_sofar { margin-top: 3rem; }
.et-figures { display: grid; gap: 1.125rem; margin: 0; }
dl.et-figures.et-figures, .et-figures.et-figures * { margin: 0; padding: 0; }
.et-figures div { display: flex; flex-direction: column; }
.et-figures dd {
  margin: 0; font-size: 2.75rem; line-height: 1.05; font-weight: 700; letter-spacing: -0.02em;
  white-space: nowrap;
}
.et-figures dt { font-weight: 400; }
.et-figures .et-bad dd { color: var(--et-bad); }
.et-chart { padding: 2.25rem 0 0 3.25rem; --et-s: var(--et-strategy); --et-b: var(--et-bench); }
.et-plot { position: relative; height: 20.5rem; }
.et-faint, .et-solid { position: absolute; inset: 0; }
.et-faint { opacity: 0.28; }
.et-plot div i { position: absolute; inset: 0; mask-size: 100% 100%; mask-repeat: no-repeat; }
.et-plot div .et-strat { background: var(--et-s); mask-image: var(--et-one); }
.et-plot div .et-bench { background: var(--et-b); mask-image: var(--et-two); }
.et-grid {
  position: absolute; left: 0; right: 0; border-top: 1px solid var(--et-h, var(--et-hair));
}
.et-grid.et-zero { border-color: var(--et-z, var(--et-zero)); }
.et-plot s {
  position: absolute; top: var(--y); transform: translate(var(--x), -50%); text-decoration: none;
  font-weight: 700; font-size: 0.875rem;
  line-height: 1;
  padding: 0.3125rem; white-space: nowrap; background: var(--et-under, var(--et-page));
}
.et-plot s.et-strat { color: var(--et-s); }
.et-plot s.et-bench { color: var(--et-bt, var(--et-bench-ink)); }
.et-plot u {
  position: absolute; right: 100%; margin-right: 0.625rem; transform: translateY(-50%);
  font-size: 0.8125rem; text-decoration: none; white-space: nowrap;
  color: var(--et-t, var(--et-muted));
}
.et-plot .et-ptr { top: -1.75rem; }
.et-dates {
  position: relative; height: 1.75rem; font-size: 0.8125rem; color: var(--et-t, var(--et-muted));
}
.et-dates span { position: absolute; top: 0.5rem; transform: translateX(-50%); }
.et-dates .et-first { left: 0; transform: none; }
.et-dates .et-last { right: 0; transform: none; }
.et-read {
  position: absolute; top: 0; bottom: 0; border-left: 1px solid currentColor;
  pointer-events: none;
  z-index: 4;
}
.et-read[hidden] { display: none; }
.et-read p {
  position: absolute; left: 0.5rem; bottom: 0.5rem; margin: 0; padding: 0.375rem 0.625rem;
  white-space: pre; font-size: 0.8125rem; line-height: 1.45; border-radius: var(--et-r);
  background: var(--et-note); color: var(--et-note-ink);
}
.et-read.et-left p { left: auto; right: 0.5rem; }
.et-plot:focus-visible { outline: 3px solid var(--et-hot); outline-offset: 4px; }
/* On the band of the Results screen. */
.st-key-et_hero .et-chart {
  --et-s: var(--et-band-held); --et-b: var(--et-band-later); --et-bt: var(--et-band-ink);
  --et-t: var(--et-band-muted); --et-under: var(--et-band); --et-h: var(--et-band-rule);
  --et-z: var(--et-band-later);
}

/* ---- the rest of the page */
.st-key-et_body [class*="st-key-et_card_"] {
  border-top: 4px solid var(--et-heavy); padding: 1rem 0 1.5rem; gap: 0.5rem;
}
.st-key-et_body [class*="st-key-et_card_"] [data-testid="stMarkdownContainer"]:has(h4) {
  margin-bottom: 0;
}
.st-key-et_body [data-testid="stMetric"] { border-top: 1px solid var(--et-hair);
  padding-top: 0.75rem; }
.st-key-et_body [data-testid="stMetricValue"] { letter-spacing: -0.02em; line-height: 1.15; }
.st-key-et_body [role="tab"][aria-selected="true"] p { color: var(--et-accent); font-weight: 600; }
.st-key-et_body [data-testid="stExpander"] details {
  border: 0; border-top: 1px solid var(--et-hair); border-radius: 0;
}
.st-key-et_body [data-testid="stExpander"] summary { padding-inline: 0; font-weight: 600; }
.st-key-et_body [data-testid="stExpanderDetails"] { padding-inline: 0; }

.et-terms {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(13rem, 1fr)); gap: 1.25rem 1rem;
}
dl.et-terms.et-terms, .et-terms.et-terms * { margin: 0; padding: 0; }
.et-terms.et-terms > div { border-top: 1px solid var(--et-hair); padding-top: 0.75rem; }
.et-terms dt { font-weight: 600; }
.et-terms dd { font-size: 1.75rem; font-weight: 700; letter-spacing: -0.02em; line-height: 1.3; }
.et-terms small { display: block; font-size: 0.875rem; color: var(--et-muted); }
.st-key-et_limits ul { columns: 2; column-gap: 2.75rem; margin: 0; padding: 0; }
.st-key-et_limits li {
  break-inside: avoid; margin: 0 0 0.375rem 1.25rem; padding: 0; font-size: 0.9375rem;
}
.st-key-et_limits { margin-bottom: 1rem; }
.st-key-et_body .st-key-et_runline { margin-top: 1rem; align-items: center; }

.st-key-et_body [data-testid="stMarkdownContainer"] th { color: var(--et-muted); }

/* ---- press feedback */
.stApp:has(.et-moves) button:not(:disabled) {
  transition: transform var(--et-press-ms) var(--et-ease);
}
.stApp:has(.et-moves) button:not(:disabled):active { transform: scale(var(--et-press-scale)); }

/* ---- narrower screens */
@media (max-width: 900px) {
  .et-picks { grid-template-columns: minmax(0, 1fr); }
  .st-key-et_hero [data-testid="stColumn"], .st-key-et_sofar [data-testid="stColumn"] {
    min-width: 100%;
  }
}
@media (max-width: 700px) {
  .st-key-et_limits ul { columns: 1; }
  .st-key-et_body [data-testid="stHorizontalBlock"]:has([class*="st-key-et_card_"]) { gap: 1rem; }
  .st-key-et_bar { gap: 1.25rem; }
  .st-key-et_hero > [data-testid="stLayoutWrapper"] [data-testid="stHorizontalBlock"],
  .st-key-et_hero [data-testid="stHorizontalBlock"]:has(h1) { gap: 1.25rem; }
  .st-key-screen [role="radiogroup"] { margin-right: calc(-1 * var(--et-g)); }
  .et-line { --et-l: 0px; --et-e: 0px; }
  .et-lane, .et-many .et-lane {
    grid-template-columns: minmax(0, 1fr) auto; height: auto; padding-top: 0.5rem;
  }
  .et-lane > :is(b, span) { grid-row: 1; line-height: 1.4; }
  .et-track { grid-column: 1 / -1; height: 1.625rem; }
  .et-chart { padding-left: 2.75rem; }
  .et-figures { gap: 1.25rem; }
  .et-plot s { top: var(--ny); transform: translate(var(--nx), -50%); }
  /* The six steps: one row to tap for each. The button covers its row. */
  .st-key-et_steps, .st-key-et_steps [data-testid="stHorizontalBlock"] { gap: 0; }
  .st-key-et_steps [class*="st-key-et_card_"] {
    position: relative; min-height: 3.25rem; padding: 0; justify-content: center;
    border-top: 1px solid var(--et-hair);
  }
  .st-key-et_steps [data-testid="stElementContainer"]:has(> .stMarkdown p) { display: none; }
  .st-key-et_steps h4 { padding: 0; font-size: 1rem; line-height: 3.25rem; }
  .st-key-et_steps [data-testid="stElementContainer"]:has(.stButton) {
    position: absolute; inset: 0; width: auto;
  }
  .st-key-et_steps [data-testid="stElementContainer"]:has(.stButton) * { width: 100%; }
  .st-key-et_steps .stButton button { height: 3.25rem; }
  .st-key-et_steps .stButton button {
    border: 0; background: none; padding: 0; color: var(--et-accent);
  }
  .st-key-et_steps .stButton button :is(div, span) { justify-content: flex-end; text-align: right; }
  .st-key-et_steps .stButton button p { text-align: right; font-size: 0.9375rem; }
  .st-key-et_day { gap: 0.625rem; }
  .et-hint { font-size: 0.875rem; white-space: nowrap; }
}
@media (prefers-reduced-motion: reduce) {
  .stApp *, .stApp *::before, .stApp *::after { transition: none !important;
  animation: none !important; }
  .stApp:has(.et-moves) button:active { transform: none; }
}
"""


def apply_theme() -> None:
    """Add the static styles. Call once per run, before any other element."""
    menu = MOTION["menu"]
    times = (
        f"--et-menu-ms:{menu['ms']}ms;--et-press-ms:{menu['press_ms']}ms;"
        f"--et-press-scale:{menu['press_scale']};--et-ease:{EASE}"
    )
    # --et-r is the corner radius (baseRadius in config.toml), --et-g the margin of the page.
    names = f".stApp{{{_NAMES}{_SHAPE}--et-r:4px;--et-g:max(5vw,18px);{times}}}"
    st.html(f"<style>{names}{_CSS}</style>")


def muted_text() -> str:
    """The quiet text colour as a value, for charts, which cannot read the names above."""
    theme = getattr(getattr(st, "context", None), "theme", None)
    return LOOK["muted"][1 if getattr(theme, "type", None) == "dark" else 0]


def wordmark() -> None:
    # The menu and press motions are rules that only count while this class is on the page.
    st.html(
        _WORDMARK.replace("et-brand", "et-brand et-moves") if MOTION["menu"]["on"] else _WORDMARK
    )
