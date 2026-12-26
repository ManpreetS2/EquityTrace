"""Movement on the date line: drag the date, rolling figures, and a chart that follows.

The page is complete without this file. Python draws the date line, the figures and the chart as
plain HTML; the script below only moves between days that Python has already drawn or sent. It
picks among finished texts and positions and works out no research figure. Everything it writes
goes in as text, never as HTML.

It needs ``streamlit.components.v2``. Where that is missing, or where ``MOTION`` in ``theme.py``
switches the date line off, the normal Streamlit slider drives the day instead.

The behaviour is ported by hand from beUI (MIT). See ``THIRD_PARTY_NOTICES.md`` beside this file.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import streamlit as st

from equitytrace.ui.theme import EASE, MOTION

_JS = r"""
const still = window.matchMedia("(prefers-reduced-motion: reduce)");
const $ = (node, css) => node.querySelector(css);
const $$ = (node, css) => [...node.querySelectorAll(css)];

const BOX = ".st-key-et_linebox", PAGE = '[data-testid="stMainBlockContainer"]';

export default function ({ data, parentElement: host, setTriggerValue }) {
  let gone = false, tries = 0;
  const begin = () => {
    if (gone) return;
    // Streamlit may call this just before it places the element on the page.
    if (!host.closest(BOX) || !host.closest(PAGE)) {
      if (tries++ < 120) requestAnimationFrame(begin);
      return;
    }
    const me = (host.__et ??= start(host));
    me.send = (day) => setTriggerValue("day", day);
    me.update(data);
  };
  begin();
  return () => {
    gone = true;
    setTimeout(() => {
      if (!host.isConnected && host.__et) { host.__et.stop(); delete host.__et; }
    });
  };
}

function start(host) {
  const box = host.closest(BOX);
  const page = host.closest(PAGE);
  const off = new AbortController();
  const seen = new WeakSet();
  const last = {};        // what each part showed last, so that it can move on from there
  let data = null;
  let day = 0;            // the day on screen
  let waiting = null;     // a day sent to Python that has not come back yet
  let timer = 0;
  let scrolled = 0;

  const slide = document.createElement("div");
  slide.className = "et-slide";
  slide.setAttribute("role", "slider");
  slide.setAttribute("aria-label", "Decision day");
  host.append(slide);

  // ---- moving: every movement ends exactly on what the page would show without it
  const move = (node, frames, part) => {
    const { on, ms } = data.motion[part];
    if (on && !still.matches) node.animate(frames, { duration: ms, easing: data.ease });
  };
  const number = (text) => parseFloat(text.replace(/,/g, "").replace("\u2212", "-"));
  const roll = (node, from, to) => {
    const { on, ms } = data.motion.figures;
    const a = number(from), b = number(to);
    const run = (node.__run = (node.__run || 0) + 1);
    if (!on || still.matches || from === to || !isFinite(a + b)) { node.textContent = to; return; }
    const [, digits = ""] = to.match(/\.(\d+)/) || [];
    const unit = to.replace(/^[+\u2212]?[\d.,]+/, "");
    const began = performance.now();
    const frame = (now) => {
      if (node.__run !== run) return;
      const t = Math.min(1, Math.max(0, now - began) / ms);
      if (t === 1) { node.textContent = to; return; }
      const v = a + (b - a) * (1 - 2 ** (-10 * t));
      const sign = v < 0 ? "\u2212" : /^[+\u2212]/.test(to) ? "+" : "";
      node.textContent = sign + Math.abs(v).toFixed(digits.length) + unit;
      requestAnimationFrame(frame);
    };
    node.textContent = from;
    requestAnimationFrame(frame);
  };

  // ---- the parts of the page that show a day; the chart and the figures may stand further down
  const find = (part) => $$(part === parts.line ? box : page, part.css);
  const pointer = (area, now, part) => {
    const line = $(area, ".et-ptr"), flag = $(line, "b");
    const was = last[part];
    line.style.left = now.s + "%";
    flag.textContent = now.flag;
    flag.style.transform = `translateX(-${now.shift}%)`;
    if (was && was.s !== now.s) {
      move(line, [{ left: was.s + "%" }, { left: now.s + "%" }], part);
      move(flag, [
        { transform: `translateX(-${was.shift}%)` }, { transform: `translateX(-${now.shift}%)` },
      ], part);
    }
    last[part] = now;
  };
  const parts = {
    line: {
      css: ".et-line",
      paint(node, i, fresh) {
        const now = data.line?.[i];
        if (!now) return;
        pointer(node, now, "line");
        if (fresh) return;
        const used = new Set(now.used), held = new Set(now.held);
        for (const mark of $$(node, ".et-track i")) {
          const open = +mark.dataset.from <= i;
          const behind = used.has(mark.dataset.id) ? " et-used" : "";
          const css = (open ? "et-now" : "et-later") + behind;
          if (mark.className !== css) mark.className = css;
        }
        for (const lane of $$(node, ".et-lane")) {
          const on = held.has(+lane.dataset.lane);
          lane.classList.toggle("et-held", on);
          lane.lastElementChild.textContent = on ? "Held" : "";
        }
      },
    },
    chart: {
      css: ".et-chart",
      paint(node, i) {
        const now = data.chart?.[i];
        if (!now) return;
        const was = last.chart, solid = $(node, ".et-solid");
        const cut = (at) => `inset(-5% ${100 - at}% -5% 0)`;
        solid.style.clipPath = cut(now.s);
        if (was && was.s !== now.s) {
          move(solid, [{ clipPath: cut(was.s) }, { clipPath: cut(now.s) }], "chart");
        }
        $$(node, "s").forEach((tag, n) => {
          tag.style.left = now.s + "%";
          for (const [name, value] of Object.entries(now.tags[n])) {
            tag.style.setProperty(name, value);
          }
        });
        pointer(node, now, "chart");
      },
    },
    figures: {
      css: ".et-figures",
      paint(node, i) {
        const now = data.figures?.[i];
        if (!now) return;
        $$(node, "dd").forEach((cell, n) => {
          const [text, bad] = now[n];
          cell.parentElement.classList.toggle("et-bad", bad);
          roll(cell, last.figures?.[n]?.[0] ?? text, text);
        });
        last.figures = now;
      },
    },
  };
  const words = (i) => {
    const [title, lead] = data.heads[i];
    for (const [css, text] of [["h1", title], [".et-lead", lead]]) {
      const node = page && $(page, ".st-key-et_hero " + css);
      if (node && node.textContent !== text) node.textContent = text;
    }
  };

  const show = (i) => {
    day = i;
    for (const part of Object.values(parts)) {
      for (const node of find(part)) part.paint(node, i, false);
    }
    words(i);
    label();
  };
  const label = () => {
    slide.setAttribute("aria-valuemin", 0);
    slide.setAttribute("aria-valuemax", data.heads.length - 1);
    slide.setAttribute("aria-valuenow", day);
    slide.setAttribute("aria-valuetext", data.say[day]);
  };
  const keepPlace = (line) => { // a long list stays scrolled to where it was
    const list = $(line, ".et-scroll");
    if (list) list.scrollTop = scrolled;
  };
  // Python has drawn something again: move on from what was there, or keep a newer choice.
  const drawn = () => {
    if (!host.isConnected) { me.stop(); delete host.__et; return; }
    if (!data) return;
    let any = false;
    for (const part of Object.values(parts)) {
      for (const node of find(part)) {
        if (seen.has(node)) continue;
        seen.add(node);
        if (part === parts.line) keepPlace(node);
        any = true;
        const theirs = +node.dataset.day;
        if (waiting === null && !drag) day = theirs;
        if (data.heads[day]) part.paint(node, day, theirs === day);
      }
    }
    for (const plot of $$(page, ".et-plot")) if (!plot.__read) reader(plot);
    if (any && (waiting !== null || drag)) words(day);
    if (any) label();
  };
  const watch = new MutationObserver(drawn);
  watch.observe(page, { childList: true, subtree: true });

  // ---- choosing a day on the line itself
  let drag = null;
  const commit = (wait) => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (day === data.index) { waiting = null; return; }
      waiting = day;
      me.send(day);
      setTimeout(() => { if (waiting === day) waiting = null; }, 8000);
    }, wait);
    if (day !== data.index) waiting = day;
  };
  const axis = () => $(box, ".et-over") || $(box, ".et-plot");
  const days = () => data.line || data.chart;
  const nearest = (x) => {
    const area = axis().getBoundingClientRect();
    const at = ((x - area.left) / area.width) * 100;
    let best = 0;
    days().forEach((d, i) => { if (Math.abs(d.s - at) < Math.abs(days()[best].s - at)) best = i; });
    return best;
  };
  const to = (i) => { if (i !== day) show(i); };
  const on = (node, type, run, more) =>
    node.addEventListener(type, run, { signal: off.signal, ...more });
  if (box) {
    on(box, "scroll", (e) => {
      if (e.target.matches(".et-scroll")) scrolled = e.target.scrollTop;
    }, { capture: true });
    on(box, "pointerdown", (e) => {
      const area = axis()?.getBoundingClientRect();
      if (!data?.drag || !area || e.button || !e.target.closest(".et-line, .et-plot")) return;
      if (e.target.matches(".et-scroll")) return; // its scrollbar
      if (e.clientX < area.left - 60 || e.clientX > area.right + 60) return;
      drag = { x: e.clientX, y: e.clientY, from: day, moving: e.pointerType === "mouse" };
      if (drag.moving) { e.preventDefault(); grab(e); to(nearest(e.clientX)); }
    });
    const grab = (e) => {
      box.setPointerCapture(e.pointerId);
      box.dataset.etDrag = "";
      slide.focus({ preventScroll: true });
      delete box.dataset.etFocus;
    };
    on(box, "pointermove", (e) => {
      if (!drag) return;
      // A finger may be scrolling the page: wait until it clearly moves sideways.
      if (!drag.moving) {
        const x = Math.abs(e.clientX - drag.x), y = Math.abs(e.clientY - drag.y);
        if (x < 6 || x < y) return;
        drag.moving = true;
        grab(e);
      }
      to(nearest(e.clientX));
    });
    const end = (keep) => (e) => {
      if (!drag) return;
      const from = drag.from;
      if (keep && !drag.moving) to(nearest(e.clientX)); // a tap
      drag = null;
      delete box.dataset.etDrag;
      if (!keep) to(from);
      commit(0);
    };
    on(box, "pointerup", end(true));
    on(box, "pointercancel", end(false));
    on(slide, "focus", () => {
      if (slide.matches(":focus-visible")) box.dataset.etFocus = "";
    });
    on(slide, "blur", () => { delete box.dataset.etFocus; });
    on(slide, "keydown", (e) => {
      const end = data.heads.length - 1;
      const next = {
        ArrowLeft: day - 1, ArrowDown: day - 1, ArrowRight: day + 1, ArrowUp: day + 1,
        PageDown: day - 3, PageUp: day + 3, Home: 0, End: end,
      }[e.key];
      if (next === undefined) return;
      e.preventDefault();
      box.dataset.etFocus = "";
      to(Math.max(0, Math.min(end, next)));
      commit(250);
    });
  }

  // ---- reading both values of any day off the chart, with the pointer or the arrow keys
  const reader = (plot) => {
    plot.__read = true;
    if (!data.points || !data.motion.chart.on) return;
    let at = -1;
    const note = document.createElement("div");
    note.className = "et-read";
    note.hidden = true;
    const text = document.createElement("p");
    text.setAttribute("role", "status");
    note.append(text);
    plot.append(note);
    plot.tabIndex = 0;
    plot.setAttribute("role", "group");
    const read = (i) => {
      at = Math.max(0, Math.min(data.points.length - 1, i));
      const [x, when, own, , other] = data.points[at];
      note.hidden = false;
      note.style.left = x + "%";
      note.classList.toggle("et-left", x > 60);
      const second = other === null ? "" : `\nBenchmark ${other}`;
      text.textContent = `${when}\nStrategy ${own}${second}`;
    };
    const hide = () => { note.hidden = true; at = -1; };
    on(plot, "pointermove", (e) => {
      if (drag) { hide(); return; }
      const area = plot.getBoundingClientRect();
      const x = ((e.clientX - area.left) / area.width) * 100;
      let low = 0, high = data.points.length - 1;
      while (high - low > 1) {
        const mid = (low + high) >> 1;
        if (data.points[mid][0] < x) low = mid; else high = mid;
      }
      read(x - data.points[low][0] < data.points[high][0] - x ? low : high);
    });
    on(plot, "pointerleave", hide);
    on(plot, "blur", hide);
    on(plot, "keydown", (e) => {
      if (e.key === "Escape") { hide(); return; }
      const step = { ArrowLeft: -1, ArrowRight: 1, PageUp: 21, PageDown: -21 }[e.key];
      const edge = { Home: 0, End: data.points.length - 1 }[e.key];
      if (step === undefined && edge === undefined) return;
      e.preventDefault();
      const now = at < 0 ? data.points.findLastIndex((p) => p[0] <= data.chart[day].s) : at;
      read(edge ?? (at < 0 ? now : now + step));
    });
  };

  const me = {
    update(next) {
      data = next;
      if (waiting === data.index) waiting = null;
      slide.tabIndex = data.drag ? 0 : -1;
      slide.hidden = !data.drag;
      if (box) box.toggleAttribute("data-et-live", data.drag);
      if (waiting === null && !drag) day = data.index;
      drawn();
      label();
    },
    stop() { off.abort(); watch.disconnect(); clearTimeout(timer); },
  };
  return me;
}
"""


# A new screen starts at its top, with its name in view in the menu. Nothing here is animated.
_TOP_JS = """
export default function ({ data }) {
  const menu = document.querySelector('.st-key-screen [role="radiogroup"]');
  const word = menu?.querySelectorAll('[data-testid="stRadioOption"]')[data.place];
  if (!word || menu.__screen === data.place) return;
  const first = menu.__screen === undefined;
  menu.__screen = data.place;
  const a = word.getBoundingClientRect(), b = menu.getBoundingClientRect();
  menu.scrollLeft += a.left + a.width / 2 - b.left - b.width / 2;
  if (first) return;
  const top = () => document.querySelector('[data-testid="stMain"]')?.scrollTo(0, 0);
  // Again while the new screen is still being filled in.
  for (const wait of [0, 60, 200]) setTimeout(top, wait);
}
"""


def _on_page(name: str, script: str) -> Callable[..., Any] | None:
    """The Streamlit call that runs a script on the page itself, or None in an older Streamlit."""
    try:
        from streamlit.components.v2 import component
    except ImportError:
        return None
    return component(name, js=script, isolate_styles=False)


def _component() -> Callable[..., Any] | None:
    return _on_page("equitytrace_motion", _JS)


def start_at_top(place: int) -> None:
    """Show a newly opened screen from its top. ``place`` is its position in the menu."""
    run = _on_page("equitytrace_top", _TOP_JS)
    if run is not None:
        with st.container(key="et_top"):
            run(key="et_top_script", data={"place": place})


def can_drag() -> bool:
    """Whether the date line itself is the control. If not, show the normal slider."""
    return bool(MOTION["date_line"]["on"]) and _component() is not None


def mount(
    *,
    key: str,
    index: int,
    heads: Sequence[tuple[str, str]],
    say: Sequence[str],
    line: Sequence[dict[str, Any]] | None = None,
    chart: Sequence[dict[str, Any]] | None = None,
    points: Sequence[Sequence[Any]] | None = None,
    figures: Sequence[Sequence[tuple[str, bool]] | None] | None = None,
) -> None:
    """Let the parts of this screen move. ``session_state[key]`` holds the chosen day's index.

    Every list has one entry per day, except ``points``: one entry per saved valuation.
    """
    run = _component()
    parts = ("date_line", "figures", "chart")
    if run is None or not any(MOTION[part]["on"] for part in parts):
        return
    name = f"{key}_motion"
    count = len(heads)

    def chosen() -> None:
        day = (st.session_state.get(name) or {}).get("day")
        if isinstance(day, int) and not isinstance(day, bool) and 0 <= day < count:
            st.session_state[key] = day

    settings = {
        "line": MOTION["date_line"],
        "figures": MOTION["figures"],
        "chart": MOTION["chart"],
    }
    with st.container(key="et_motion"):
        run(
            key=name,
            data={
                "index": index,
                "heads": [list(head) for head in heads],
                "say": list(say),
                "line": line,
                "chart": chart,
                "points": points,
                "figures": figures,
                "drag": bool(MOTION["date_line"]["on"]) and count > 1,
                "motion": settings,
                "ease": EASE,
            },
            on_day_change=chosen,
        )
