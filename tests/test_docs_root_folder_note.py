"""Offline check: README and START_HERE both tell users to run from the repo root."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_root_folder_note_in_readme_and_start_here():
    for name in ("README.md", "START_HERE.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "from the repository root" in text, name
        assert "EQUITYTRACE_DATABASE_PATH" in text, name
