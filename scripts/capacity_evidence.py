"""Evidence identity for the SEC capacity adapter: pin and verify the PRIVATE review package
and snapshot.

The corpus is private. This module only reads it from a path the operator names, refuses any
path inside this Git
checkout (so it cannot be committed by accident), and records identity (hashes) separately from
the candidate code SHA.
Public Git carries the hashes below, never corpus bytes.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

# Identity of the recovered October 29 snapshot, as independently inventoried (PR #36, E1) and
# re-hashed here.
SNAPSHOT_FINAL_MANIFEST_SHA256 = "87231b458d5fd5bd445365e7a77ac5983c029988f7d5bbfac63bdcc115c3bcdf"
DESIGN_PIN = "92902bb5c04c34fe023da5c854f88bfe30a21e5b"
PACKAGE_ID = "review-snapshot-20261029T053350Z-v1"
PACKAGE_SHA256 = {
    "REVIEW.md": "4b0cb364a6672dc5d59a23ac0a47d6b299e15a1f36cd2fe613d25af7c7743523",
    "capacity-matrix.json": "c0de1241da6718c1540d803ea83824a2bc3acff2678e3da1b64a9ebe56387ce7",
    "manifest.json": "d2ade112c742d305608f70a036e07c446f6763b7695e2f7c5d40ee4007996c7b",
    "coverage.json": "6bbe772fd16b48a30548e67189f782375c87be8f91fc006d15176db11f1dd30e",
    "deterministic-seeds.json": "e643fcd5527cda04561a0a442b31ad6d56cb7dbf2b2b5c1ce4c5b441a974f3b8",
    "finalize_review.py": "18cd84ac440e2f71ca95e21aad12d72a778bdfb7668a385cdbd7a0f85132d493",
    "integrity-verification.json": (
        "92f12c3ffe8e9759fe113ba4dcafbc9b7e8307cad8c85d60e858994cde186c2d"
    ),
    "normalization-rules.json": (
        "f033da0843fa0d606b33d2f75785a3569678ba55b121cf92341f9cb5a43cf2e6"
    ),
    "prepare_review.py": "5d272ab550c1feb352155e44a30aa161ae39afd35143d65162e40fc1e3e9e312",
    "review-flow.html": "be151d3a9a940c7a1e8b041573f9e0fa110a8828dd89a6de0c5444685478e93e",
    "snapshot-lock.json": "c84675cf0db446e97cedede581b0e8a1ecdb423ebca40bd57f8b846d50fcd6d0",
}
CASE_COUNT = 9
TARGET_OPERATIONS = 55
SETUP_PUBLICATIONS = 56


class EvidenceError(RuntimeError):
    """The evidence is missing, altered, or placed somewhere it must not be."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_outside_repository(path: Path, repository: Path) -> Path:
    """Private corpus and review material must never live inside a Git checkout that could publish
    it."""
    resolved = path.resolve()
    root = repository.resolve()
    if resolved == root or root in resolved.parents:
        raise EvidenceError(f"Refusing evidence path inside the repository checkout: {resolved}")
    return resolved


def verify_review_package(review: Path) -> dict[str, str]:
    """Every pinned file must exist with exactly the pinned SHA-256; the outer SHA256SUMS must
    agree."""
    seen: dict[str, str] = {}
    for name, expected in PACKAGE_SHA256.items():
        path = review / name
        if not path.is_file():
            raise EvidenceError(f"Missing review package file: {name}")
        actual = sha256_file(path)
        if actual != expected:
            raise EvidenceError(f"Review package hash mismatch: {name}")
        seen[name] = actual
    sums = review / "SHA256SUMS"
    if not sums.is_file():
        raise EvidenceError("Missing review package SHA256SUMS")
    listed: dict[str, str] = {}
    for line in sums.read_text(encoding="utf-8").splitlines():
        digest, _, name = line.partition("  ")
        if name in listed:
            raise EvidenceError(f"Duplicate SHA256SUMS entry: {name}")
        listed[name] = digest
    missing, extra = set(PACKAGE_SHA256) - set(listed), set(listed) - set(PACKAGE_SHA256)
    if missing or extra:
        raise EvidenceError(
            f"SHA256SUMS entries differ: missing {sorted(missing)}, extra {sorted(extra)}"
        )
    for name, digest in listed.items():
        if seen[name] != digest:
            raise EvidenceError(f"SHA256SUMS disagrees with the pinned hash: {name}")
    return seen


def verify_snapshot(snapshot: Path) -> dict:
    """The final checksum manifest must hash to the pinned identity and every file it lists must
    still match."""
    manifest_path = snapshot / "FINAL-SHA256SUMS.json"
    if not manifest_path.is_file():
        raise EvidenceError("Missing FINAL-SHA256SUMS.json")
    if sha256_file(manifest_path) != SNAPSHOT_FINAL_MANIFEST_SHA256:
        raise EvidenceError("Snapshot final manifest does not match the pinned identity")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for relative, expected in manifest.items():
        target = (snapshot / relative).resolve()
        if snapshot.resolve() not in target.parents:
            raise EvidenceError(f"Manifest path escapes the snapshot: {relative}")
        if not target.is_file() or sha256_file(target) != expected:
            raise EvidenceError(f"Snapshot file missing or altered: {relative}")
    acquisition = json.loads((snapshot / "acquisition.json").read_text(encoding="utf-8"))
    responses = acquisition["responses"]
    if len(responses) != 24:
        raise EvidenceError(f"Expected 24 recorded responses, found {len(responses)}")
    for url, item in responses.items():
        if sha256_file(snapshot / item["decoded_path"]) != item["decoded_sha256"]:
            raise EvidenceError(f"Decoded response hash mismatch for {url}")
    return {"manifest_entries": len(manifest), "responses": len(responses)}


def verify_evidence(review: Path, snapshot: Path, repository: Path) -> dict:
    review = ensure_outside_repository(review, repository)
    snapshot = ensure_outside_repository(snapshot, repository)
    package = verify_review_package(review)
    verified = verify_snapshot(snapshot)
    return {
        "evidence_identity": {
            "package_id": PACKAGE_ID,
            "snapshot_final_manifest_sha256": SNAPSHOT_FINAL_MANIFEST_SHA256,
            "design_pin": DESIGN_PIN,
            "package_sha256": package,
        },
        "verified": verified,
        "note": "Evidence identity is separate from the candidate code SHA recorded by the run.",
    }


def load_matrix(review: Path) -> dict:
    """The frozen matrix, only after its hash has been verified by `verify_review_package`."""
    matrix = json.loads((review / "capacity-matrix.json").read_text(encoding="utf-8"))
    cases = matrix["cases"]
    operations = sum(len(c["operations"]) for c in cases)
    if (len(cases), operations, matrix["background_seed_total_operations"]) != (
        CASE_COUNT,
        TARGET_OPERATIONS,
        SETUP_PUBLICATIONS,
    ):
        raise EvidenceError("Matrix totals no longer match the frozen design")
    return matrix
