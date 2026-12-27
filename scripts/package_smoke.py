"""Build wheel/sdist and verify a clean install, not the repo source tree."""

from __future__ import annotations

import email
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path


def _run(cmd: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None) -> str:
    merged = os.environ.copy()
    # Child and parent must agree on one encoding whatever the ambient environment says. Without
    # this, PYTHONIOENCODING=utf-8 (child writes UTF-8) combined with a cp1252 locale (parent
    # decodes cp1252) fails on Windows while the commands themselves are healthy.
    merged["PYTHONUTF8"] = "1"
    merged["PYTHONIOENCODING"] = "utf-8"
    if env:
        merged.update(env)
    result = subprocess.run(
        cmd,
        cwd=cwd,
        env=merged,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return (result.stdout or "") + (result.stderr or "")


def _project_version(root: Path) -> str:
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    version = data["project"]["version"]
    if not isinstance(version, str) or not version:
        raise SystemExit("pyproject.toml is missing project.version")
    return version


def _normalize(path: str) -> str:
    return path.replace("\\", "/").lower()


def _assert_clean_names(names: list[str], *, label: str) -> None:
    for raw in names:
        lowered = _normalize(raw)
        base = lowered.rsplit("/", 1)[-1]
        if base == ".env" or base.startswith(".env."):
            raise SystemExit(f"{label} contains env file: {raw}")
        if base.endswith(".duckdb") or base.endswith(".wal"):
            raise SystemExit(f"{label} contains database file: {raw}")
        packed = f"/{lowered}/"
        for fragment in (
            ".pytest_cache",
            ".mypy_cache",
            ".ruff_cache",
            "/.venv/",
            "/venv/",
            "/__pycache__/",
            "/users/",
            "c:/users/",
        ):
            if fragment in packed or fragment in lowered:
                raise SystemExit(f"{label} contains forbidden path {raw!r}")


def _metadata_from_wheel(wheel: Path) -> email.message.Message:
    with zipfile.ZipFile(wheel) as archive:
        matches = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
        if len(matches) != 1:
            raise SystemExit(f"expected one METADATA file in wheel, found {matches}")
        return email.message_from_bytes(archive.read(matches[0]))


_EXACT_SPEC = re.compile(r"^\(?==(?P<version>[0-9][A-Za-z0-9._+!-]*)\)?$")
_REQ_NAME = re.compile(r"^\s*(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)")


def _canonical_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _exact_pin(meta: email.message.Message, package: str) -> str:
    """Return the version the wheel metadata pins ``package`` to (a single unconditional ``==X``).

    The pin lives only in pyproject.toml; the smoke test derives the expected installed version
    from the built wheel's own ``Requires-Dist`` so a dependency bump cannot desynchronize it.
    Anything it cannot turn into one exact version fails loudly rather than guessing: wildcard
    (``==1.2.*``), compound (``>=1,<2``), arbitrary-equality (``===``), loose, conditional
    (environment-marker) or duplicate requirements for the package.
    """
    target = _canonical_name(package)
    found: list[str] = []
    for requirement in meta.get_all("Requires-Dist") or []:
        match = _REQ_NAME.match(requirement)
        if match is None or _canonical_name(match.group("name")) != target:
            continue
        found.append(requirement)
    if len(found) != 1:
        raise SystemExit(
            f"expected exactly one {package} requirement in wheel metadata, found {found}"
        )
    requirement = found[0]
    body, marker, _ = requirement.partition(";")
    if marker:
        raise SystemExit(
            f"{package} requirement is conditional (environment marker): {requirement!r}"
        )
    rest = body[_REQ_NAME.match(body).end() :]  # type: ignore[union-attr]
    rest = re.sub(r"^\s*\[[^\]]*\]", "", rest).replace(" ", "")  # drop extras
    exact = _EXACT_SPEC.match(rest)
    if exact is None or "*" in rest or "," in rest:
        raise SystemExit(f"{package} requirement is not a single exact ==X pin: {requirement!r}")
    return exact.group("version")


def _has_license_file(names: list[str]) -> bool:
    return any(_normalize(name).rsplit("/", 1)[-1] in {"license", "license.txt"} for name in names)


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    version = _project_version(root)
    dist = root / "dist"
    if dist.exists():
        shutil.rmtree(dist)
    build = root / "build"
    if build.exists():
        shutil.rmtree(build)

    print(f"Building equitytrace {version}", flush=True)
    _run(["uv", "build"], cwd=root)

    wheel = dist / f"equitytrace-{version}-py3-none-any.whl"
    sdist = dist / f"equitytrace-{version}.tar.gz"
    wheels = list(dist.glob("*.whl"))
    sdists = list(dist.glob("*.tar.gz"))
    if wheels != [wheel]:
        raise SystemExit(f"expected exactly {wheel.name}, found {[p.name for p in wheels]}")
    if sdists != [sdist]:
        raise SystemExit(f"expected exactly {sdist.name}, found {[p.name for p in sdists]}")
    if ".dev" in version:
        print(f"Development version {version} is allowed on this branch.", flush=True)

    with zipfile.ZipFile(wheel) as archive:
        wheel_names = archive.namelist()
        entry = archive.read(
            next(name for name in wheel_names if name.endswith(".dist-info/entry_points.txt"))
        ).decode("utf-8")
    with tarfile.open(sdist, "r:gz") as archive:
        sdist_names = [member.name for member in archive.getmembers() if member.isfile()]
    _assert_clean_names(wheel_names, label="wheel")
    _assert_clean_names(sdist_names, label="sdist")

    meta = _metadata_from_wheel(wheel)
    if meta.get("Name") != "equitytrace":
        raise SystemExit(f"wheel Name={meta.get('Name')!r}")
    if meta.get("Version") != version:
        raise SystemExit(f"wheel Version={meta.get('Version')!r}, expected {version}")
    requires = meta.get("Requires-Python", "")
    if "3.12" not in requires:
        raise SystemExit(f"Requires-Python missing 3.12: {requires!r}")
    license_meta = (meta.get("License-Expression") or meta.get("License") or "").strip()
    if "MIT" not in license_meta:
        raise SystemExit(f"license metadata missing MIT: {license_meta!r}")
    if "equitytrace=equitytrace.cli:app" not in entry.replace(" ", "").lower():
        raise SystemExit(f"missing console entry point:\n{entry}")
    if not _has_license_file(wheel_names):
        raise SystemExit("wheel is missing the LICENSE file")
    if not _has_license_file(sdist_names):
        raise SystemExit("sdist is missing the LICENSE file")

    # The demo's fonts, their licence and the third-party notices travel with the code.
    ui = root / "src" / "equitytrace" / "ui"
    extras = [ui / "THIRD_PARTY_NOTICES.md", *sorted((ui / "static").iterdir())]
    needed = [f"equitytrace/ui/{path.relative_to(ui).as_posix()}" for path in extras]
    for label, names in (("wheel", wheel_names), ("sdist", sdist_names)):
        missing = [n for n in needed if not any(f"/{name}".endswith(f"/{n}") for name in names)]
        if missing:
            raise SystemExit(f"{label} is missing demo files: {missing}")

    skfolio_pin = _exact_pin(meta, "skfolio")
    import_probe = f"""
from pathlib import Path
import equitytrace
from importlib.metadata import version
path = Path(equitytrace.__file__).resolve()
print("VERSION", equitytrace.__version__)
print("META", version("equitytrace"))
print("FILE", path)
repo = Path({str(root)!r}).resolve()
if repo in path.parents and (repo / "src") in path.parents:
    raise SystemExit(f"imported repo source: {{path}}")
if equitytrace.__version__ != {version!r} or version("equitytrace") != {version!r}:
    raise SystemExit("installed version does not match pyproject")
for name in {needed!r}:
    if not (path.parent / name.removeprefix("equitytrace/")).is_file():
        raise SystemExit(f"the installed package has no {{name}}")
import skfolio
from importlib.metadata import version as pkg_version
if pkg_version("skfolio") != {skfolio_pin!r}:
    raise SystemExit(f"skfolio version {{pkg_version('skfolio')!r}} != {skfolio_pin!r}")
from equitytrace.portfolio.skfolio_adapter import mean_risk_minimum_variance_model
model = mean_risk_minimum_variance_model()
if model.solver != "CLARABEL":
    raise SystemExit(f"solver={{model.solver!r}}")
if model.fallback is not None:
    raise SystemExit(f"fallback={{model.fallback!r}}")
if model.raise_on_failure is not False:
    raise SystemExit(f"raise_on_failure={{model.raise_on_failure!r}}")
print("SKFOLIO", pkg_version("skfolio"))
"""
    with tempfile.TemporaryDirectory(prefix="et-pkg-smoke-") as tmp:
        # Isolated envs live under the temp dir, not the checkout.
        env = {"UV_CACHE_DIR": str(Path(tmp) / "uv-cache")}
        wheel_out = _run(
            [
                "uv",
                "run",
                "--isolated",
                "--no-project",
                "--with",
                str(wheel),
                "python",
                "-c",
                import_probe,
            ],
            env=env,
        )
        sdist_out = _run(
            [
                "uv",
                "run",
                "--isolated",
                "--no-project",
                "--with",
                str(sdist),
                "python",
                "-c",
                import_probe,
            ],
            env=env,
        )
        print(wheel_out, flush=True)
        print(sdist_out, flush=True)
        for artifact, extra in (
            (wheel, (("market", "--help"), ("research", "--help"))),
            (sdist, ()),
        ):
            version_out = _run(
                [
                    "uv",
                    "run",
                    "--isolated",
                    "--no-project",
                    "--with",
                    str(artifact),
                    "equitytrace",
                    "version",
                ],
                env=env,
            )
            help_out = _run(
                [
                    "uv",
                    "run",
                    "--isolated",
                    "--no-project",
                    "--with",
                    str(artifact),
                    "equitytrace",
                    "--help",
                ],
                env=env,
            )
            if version not in version_out:
                raise SystemExit(f"CLI version mismatch for {artifact.name}: {version_out!r}")
            if "Usage" not in help_out and "usage" not in help_out.lower():
                raise SystemExit(f"CLI help failed for {artifact.name}")
            for extra_args in extra:
                extra_out = _run(
                    [
                        "uv",
                        "run",
                        "--isolated",
                        "--no-project",
                        "--with",
                        str(artifact),
                        "equitytrace",
                        *extra_args,
                    ],
                    env=env,
                )
                if extra_args[0] == "market" and "analytics" not in extra_out.lower():
                    raise SystemExit(f"market help missing analytics:\n{extra_out}")
                if extra_args[0] == "research":
                    lowered = extra_out.lower()
                    for command in ("validate", "run", "show", "report", "export"):
                        if command not in lowered:
                            raise SystemExit(f"research help missing {command}:\n{extra_out}")

    print("package-smoke ok", flush=True)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.stderr.write(exc.stdout or "")
        sys.stderr.write(exc.stderr or "")
        raise SystemExit(exc.returncode) from exc
