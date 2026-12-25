import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_fresh_environment.py"
spec = importlib.util.spec_from_file_location("fresh_environment_guard", SCRIPT)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_rejects_existing_output_and_symlink(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    existing = tmp_path / "existing"
    existing.mkdir()
    link = tmp_path / "alias"
    link.symlink_to(existing, target_is_directory=True)
    for target in (existing, link):
        with pytest.raises(ValueError, match="already exists"):
            module.validate_output(repo, target)


def test_rejects_checkout_and_symlinked_parent(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(repo, target_is_directory=True)
    for target in (repo / "output", alias / "output", Path("relative")):
        with pytest.raises(ValueError):
            module.validate_output(repo, target)


def test_accepts_new_sibling_without_creating_it(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    output = tmp_path / "new-output"
    assert module.validate_output(repo, output) == output
    assert not output.exists()


@pytest.mark.parametrize("case", ["ignored", "untracked", "wrong_head"])
def test_cli_rejects_unbound_source(tmp_path: Path, case: str) -> None:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "src").mkdir()
    shutil.copy(SCRIPT, repo / "scripts" / SCRIPT.name)
    (repo / ".gitignore").write_text("*.ignored\n")
    (repo / "src" / "tracked.py").write_text("VALUE = 1\n")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=t@example.invalid",
            "commit",
            "-qm",
            "fixture",
        ],
        check=True,
    )
    sha = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    if case == "ignored":
        (repo / "src" / "extra.ignored").write_text("unexpected")
    elif case == "untracked":
        (repo / "src" / "extra.py").write_text("unexpected")
    else:
        sha = "0" * 40
    output = tmp_path / "evidence"
    result = subprocess.run(
        [
            sys.executable,
            str(repo / "scripts" / SCRIPT.name),
            "--output",
            str(output),
            "--expected-sha",
            sha,
            "--cache",
            str(tmp_path),
            "--validate-only",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert {
        "ignored": "ignored additions",
        "untracked": "not clean",
        "wrong_head": "does not match",
    }[case] in result.stderr
    assert not output.exists()
