# EquityTrace demo (synthetic data)

Two offline demonstrations share the same engine. **Everything here is fictional.**
No SEC email, no Twelve Data key and no internet access are needed.

| Demo | Command | What it is |
| --- | --- | --- |
| Interactive research demo | `uv run --extra demo python scripts/launch_demo.py` | Local Streamlit UI over a seven-issuer synthetic dataset |
| Command-line smoke fixture | `uv run python scripts/demo_research.py` | Four sessions, two issuers, writes an HTML report and JSON exports |

## Interactive demo

```bash
uv run --extra demo python scripts/launch_demo.py
```

Open <http://127.0.0.1:8501>. The server binds to `127.0.0.1` only and Streamlit
usage statistics are disabled. Useful flags: `--port`, `--no-browser`,
`--directory DIR`, `--prepare` (build the dataset before starting),
`--prepare-only` (build and exit) and `--rebuild` (rebuild; deletes saved demo runs).

`uv sync --all-groups --locked` also installs the UI (the lock file contains the
`demo` extra and group). Without Streamlit the launcher prints the install command.

### The screens

| Screen | What it answers | Name before v1.1.0 |
| --- | --- | --- |
| Overview | What could you have known on a given day, and what was held after it? | Overview |
| Companies | What did one company's filings say, and when were they public? | Data explorer |
| Strategy | How should companies be picked? Check it, then run it. | Strategy builder |
| Results | How did a saved run turn out next to its benchmark? | Results |
| Decisions | Why was each company picked, and which filings were behind it? | Inspect decisions |
| Reports | Download the report and the JSON records of a saved run. | Reports & exports |
| Guide | How the engine works and what it does not do. | Methodology & guide |

### The date line

*Overview* and *Decisions* have a row for each company and a mark for each filing:

* a filled mark was public on the chosen day;
* a dashed ring came out later, so it was not used;
* a ringed, light green mark is behind a company that was held.

Move the day by dragging the date, with the arrow keys, *Home* and *End* while the date has the
focus, or with *Earlier* and *Later*. Everything below the line follows it. The date line first
opens on a day when some filings were not public yet, 29 Feb 2024 with the demo data.

*Results* uses the same date on its chart: the lines are solid up to that day and faint after it. Point at
the chart, or use the arrow keys on it, to read both values on any day.

If your system asks for less motion, the date still works but nothing is animated. To switch one
movement off for everyone, set its
`"on"` to `False` in `MOTION` in `src/equitytrace/ui/theme.py`. With `date_line` off, a normal slider
takes the place of the dragged date.

### Ten-step walkthrough (manual verification checklist)

1. **Start** the app with the command above. The browser opens by itself
   and the terminal asks for nothing. The overview says the demo has not been prepared
   yet. Every screen has a note that the companies, filings and prices are
   made up.
2. **Click *Load synthetic demo*.** The database is built in a few seconds under
   `data/demo/` (gitignored). Nothing is created until you click.
3. **Companies:** pick `SYBR`, set *Show what was public on* to 2024-03-13, then use
   the *Compare two dates* tab ("Use the SYBR example"). FY2023 statements are
   *Unavailable* on the 13th and on the 14th at 16:15 ET, and appear from the 15th,
   because the 10-K is accepted on 2024-03-14 at 16:30 ET.
4. **Strategy:** choose a preset (for example *ROA quality · top 3 · equal
   weight · monthly*) and press *Load preset into the form*.
5. **Modify** a parameter (how many to hold, measure, weights, how often to
   choose again, or costs under *More settings*). Nothing runs
   when a field changes.
6. **Check:** the form is checked as you edit. The JSON and economic fingerprint are in
   the last fold. Invalid input (for example 0 companies to hold) shows the validation message
   and disables *Run backtest*.
7. **Run backtest.** This is the only action that executes research. A second click
   on the unchanged strategy opens the saved run; *Run again* under the same fold lets you create a new one.
8. **Results, then Decisions:** read NAV, drawdown, benchmark, turnover, costs and
   target allocations; then move the date to a rebalance and compare each source filing's
   public time with the decision time.
9. **Reports:** download the standalone HTML report.
10. **Download `request.json` and `result.json`** and compare them with the CLI
    (`research show` / `research export`, below). Regenerating a file from the
    same saved run gives identical bytes.

Then try the four *Diagnostic* presets: they end **UNAVAILABLE** with an explanation
(two share classes of one issuer, valuation measure without share counts, optimizer
without enough price history, prior-year evidence not yet public). No performance is
shown for them.

### The synthetic dataset

* 7 fictional issuers (CIKs `0990000001`–`0990000007`, a range the SEC has never
  assigned) and 8 securities; `SYGA` and `SYGB` are two classes of one issuer.
* Three fiscal years (FY2021–FY2023) of 10-K facts per issuer, filed after each fiscal
  year ends (for example FY2023 in February–March 2024). Facts become usable only
  from the filing's acceptance time (`available_at`).
* Daily prices 2022-07-01 to 2024-12-31 for the securities and a fictional benchmark
  `SYNX`, generated from a fixed-seed integer generator. The history is long enough
  for the 253 aligned closes that inverse-volatility and minimum-variance weighting
  need.
* Prices are generated **independently of the fundamentals**. No factor has a
  built-in edge, so strategies can lose money or trail the benchmark. That is the
  honest outcome.
* Bars are stored under the only supported provider label (`twelve_data`) because the
  provider enum has no other member; every bar's `source_metadata_json` says
  `synthetic: true`.
* The content is pinned by a SHA-256 digest in `tests/test_demo_data.py`.

### Same results from the command line

The UI and the CLI use the same models and services. After the dataset exists
(`--prepare-only` creates it without Streamlit):

```bash
uv run python scripts/launch_demo.py --prepare-only
uv run equitytrace research validate --strategy examples/demo/strategies/roa-equal-monthly.json
uv run equitytrace research run --strategy examples/demo/strategies/roa-equal-monthly.json \
    --database data/demo/equitytrace_demo.duckdb
uv run equitytrace research show RUN_ID --database data/demo/equitytrace_demo.duckdb
uv run equitytrace research export RUN_ID --output out --database data/demo/equitytrace_demo.duckdb
```

`examples/demo/strategies/*.json` are the same seven presets the UI offers. On Windows,
set `PYTHONIOENCODING=utf-8` if you pipe the CLI output.

### Safety rules the demo follows

* The demo database is separate from your own. The demo ignores
  `EQUITYTRACE_DATABASE_PATH`; its directory is `data/demo/` or `EQUITYTRACE_DEMO_DIR`.
* Only a database carrying the demo's marker manifest can be replaced, and only on an
  explicit rebuild. Re-loading an intact demo changes nothing and keeps saved runs.
* A failed build leaves no trusted partial dataset.
* Reruns, navigation, result inspection and downloads never prepare data or run a
  backtest. No DuckDB connection is cached across interactions.

### Limits

Hypothetical simulation; no live trading; non-vintage adjusted prices; fixed user
universe (survivorship); synthetic evidence only. This demo does **not** certify live
SEC ingestion capacity or crash recovery.

## Command-line smoke fixture

```bash
uv run python scripts/demo_research.py
```

Seeds a temporary DuckDB with two fictional issuers, FY2022 facts filed in March 2023
(prior-year comparatives in March 2022) and four January 2024 sessions, then runs the
real `BacktestEngine`, persists and reloads the run, and writes
`examples/demo/out/research_report.html` plus `export/request.json` / `result.json`
(gitignored). Pass `--output-dir` to choose another directory and `--keep-db` to keep
the temporary DuckDB.

## Packaging note

Both demos are **source-checkout oriented**. A wheel/sdist install ships the
`equitytrace.demo` and `equitytrace.ui` modules but not `scripts/` or `examples/`.
Use a clone of this repository to run them.
