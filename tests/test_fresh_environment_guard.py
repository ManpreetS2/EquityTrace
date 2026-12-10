import importlib.util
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
