"""The package smoke test derives its expected skfolio version from wheel metadata (issue #25)."""

from __future__ import annotations

import email
import importlib.util
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _smoke() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "package_smoke_pin_under_test", ROOT / "scripts" / "package_smoke.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _meta(*requires: str) -> email.message.Message:
    header = "".join(f"Requires-Dist: {item}\n" for item in requires)
    return email.message_from_string(f"Name: equitytrace\n{header}\n")


def test_pin_is_read_from_wheel_metadata_not_hardcoded() -> None:
    smoke = _smoke()
    assert smoke._exact_pin(_meta("duckdb>=1", "skfolio==9.9.9"), "skfolio") == "9.9.9"
    assert smoke._exact_pin(_meta("SKfolio == 2.0.1"), "skfolio") == "2.0.1"
    assert smoke._exact_pin(_meta("skfolio (==1.2.3)"), "skfolio") == "1.2.3"
    assert smoke._exact_pin(_meta("skfolio[extra]==1.2.3.post1"), "skfolio") == "1.2.3.post1"
    assert smoke._exact_pin(_meta("Scikit_Folio==1.0", "skfolio==3.0"), "skfolio") == "3.0"


@pytest.mark.parametrize(
    "requires",
    [
        (),  # missing
        ("skfolio>=1.2",),  # loose
        ("skfolio==1.0", "skfolio==2.0"),  # duplicate
        ("skfolio==1.2.*",),  # wildcard
        ("skfolio>=1.0,<2.0",),  # compound range
        ("skfolio==1.2.3,!=1.2.4",),  # compound with exact
        ("skfolio===1.2.3",),  # arbitrary equality
        ("skfolio==1.2.3; python_version >= '3.12'",),  # conditional
        ("skfolio==1.2.3; extra == 'demo'",),  # conditional on an extra
        ("skfolio==1.0", "skfolio==2.0; sys_platform == 'win32'"),  # one unconditional + one marker
        ("skfolio-extras==1.0",),  # different package only
    ],
)
def test_missing_loose_conditional_or_ambiguous_pin_fails_loudly(requires: tuple[str, ...]) -> None:
    with pytest.raises(SystemExit):
        _smoke()._exact_pin(_meta(*requires), "skfolio")


def test_smoke_script_has_no_hardcoded_skfolio_version() -> None:
    text = (ROOT / "scripts" / "package_smoke.py").read_text(encoding="utf-8")
    declared = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "dependencies"
    ]
    pin = next(d.split("==")[1] for d in declared if d.startswith("skfolio=="))
    assert f'"{pin}"' not in text and f"'{pin}'" not in text
