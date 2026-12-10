"""Check a fresh, offline installation without touching an existing environment.

This is an installation control, not a capacity, crash, or live-provider test.
Outputs must be a new directory outside the checkout. No network fallback occurs.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def validate_output(repo: Path, output: Path) -> Path:
    if not output.is_absolute():
        raise ValueError("output must be an absolute path")
    if output.exists() or output.is_symlink():
        raise ValueError("output already exists")
    parent = output.parent.resolve(strict=True)
    resolved = parent / output.name
    if resolved == repo.resolve() or resolved.is_relative_to(repo.resolve()):
        raise ValueError("output must be outside the checkout")
    return resolved


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--expected-sha", required=True)
    parser.add_argument("--cache", required=True, type=Path, help="existing local uv cache")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parent.parent
    try:
        out = validate_output(repo, args.output)
        if len(args.expected_sha) != 40 or any(
            c not in "0123456789abcdef" for c in args.expected_sha
        ):
            raise ValueError("expected SHA must be 40 lowercase hexadecimal characters")
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, text=True, capture_output=True, check=True
        ).stdout.strip()
        if head != args.expected_sha:
            raise ValueError("checkout HEAD does not match expected SHA")
        if subprocess.run(
            ["git", "status", "--porcelain"], cwd=repo, text=True, capture_output=True, check=True
        ).stdout.strip():
            raise ValueError("checkout is not clean")
        ignored = subprocess.run(
            ["git", "ls-files", "--others", "--ignored", "--exclude-standard", "--", "src"],
            cwd=repo,
            capture_output=True,
            check=True,
        ).stdout
        if ignored:
            raise ValueError("ignored additions or artifacts exist under src")
        cache = args.cache.resolve(strict=True)
        if not cache.is_dir():
            raise ValueError("cache must be an existing directory")
        uv = shutil.which("uv")
        if not uv:
            raise ValueError("uv is not available")
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    if args.validate_only:
        print("preflight accepted; no environment created")
        return 0
    try:
        out.mkdir(mode=0o700)
    except OSError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    home = out / "home"
    home.mkdir(mode=0o700)
    # Build only the committed tree, never ignored or generated checkout contents.
    archive = out / "source.tar"
    source = out / "source"
    source.mkdir()
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(home),
        "UV_CACHE_DIR": str(cache),
        "UV_PROJECT_ENVIRONMENT": str(out / "venv"),
        "UV_OFFLINE": "1",
        "UV_NO_CONFIG": "1",
        "UV_PYTHON_DOWNLOADS": "never",
        "PYTHONNOUSERSITE": "1",
        "EQUITYTRACE_SEC_EMAIL": "fixture@example.invalid",
    }
    for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "SSL_CERT_FILE"):
        if key in os.environ:
            env[key] = os.environ[key]
    commands = [
        ["git", "archive", "--format=tar", f"--output={archive}", head],
        ["tar", "-xf", str(archive), "-C", str(source)],
        [uv, "lock", "--check", "--offline"],
        [uv, "sync", "--all-groups", "--no-editable", "--locked", "--offline", "--python", "3.12"],
        [
            uv,
            "run",
            "--offline",
            "--no-sync",
            "python",
            "-c",
            (
                "import pathlib,sys,equitytrace; "
                "p=pathlib.Path(equitytrace.__file__).resolve(); print(p); "
                "assert p.is_relative_to(pathlib.Path(sys.prefix).resolve())"
            ),
        ],
        [uv, "run", "--offline", "--no-sync", "equitytrace", "--help"],
    ]
    results: list[dict[str, object]] = []
    for index, command in enumerate(commands):
        try:
            result = subprocess.run(
                command,
                cwd=source if index >= 2 else repo,
                env=env,
                text=True,
                capture_output=True,
                timeout=600,
                check=False,
            )
            code, stdout, stderr = result.returncode, result.stdout, result.stderr
        except (OSError, subprocess.TimeoutExpired) as exc:
            code, stdout, stderr = 124, "", str(exc)
        (out / f"{index:02d}.log").write_text(stdout + "\n" + stderr, encoding="utf-8")
        results.append({"command": command, "exit": code})
        if code:
            break
    (out / "result.json").write_text(
        json.dumps({"head": head, "offline": True, "results": results}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"fresh-environment evidence: {out}; exit={results[-1]['exit']}")
    return 0 if len(results) == len(commands) and results[-1]["exit"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
