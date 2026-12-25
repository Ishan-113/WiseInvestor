#!/usr/bin/env python
"""Read-only, bounded signature scan of our own compiled web bundle.

Reports rule IDs and counts, never matching values. Not a proof of secret
absence, runtime authorization, or production deployment readiness.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re

from release_gate import private_path

ROOT = Path(__file__).resolve().parents[1]
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_TOTAL_BYTES = 256 * 1024 * 1024
PATTERNS = {
    "github-token-signature": re.compile(rb"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})"),
    "aws-access-key-signature": re.compile(rb"AKIA[A-Z0-9]{16}"),
    "private-key-header": re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----"),
    "openai-key-signature": re.compile(rb"sk-(?:proj-)?[A-Za-z0-9_-]{30,}"),
    "backend-only-research-marker": re.compile(rb"(?:v55-private|publish_hybrid_research|HybridResearchRun|weighted_risky/engine\.py|hybrid_v55/engine\.py)"),
}


def audit_bundle(directory: Path) -> dict:
    directory = directory.resolve(strict=True)
    if not directory.is_dir() or not all((directory / n).is_file() for n in ("index.html", "main.dart.js")):
        raise ValueError("Expected a compiled Flutter web bundle")
    findings = []
    count = size = 0
    for path in sorted(directory.rglob("*")):
        if path.is_symlink() or not path.resolve().is_relative_to(directory):
            raise ValueError("Bundle contains unsafe linked path")
        if not path.is_file():
            continue
        relative = path.relative_to(directory).as_posix()
        name = path.name.lower()
        file_size = path.stat().st_size
        if file_size > MAX_FILE_BYTES or size + file_size > MAX_TOTAL_BYTES:
            raise ValueError("Bundle exceeds bounded scan size; no pass claimed")
        count += 1
        size += file_size
        path_bytes = relative.encode("utf-8", errors="surrogateescape")
        path_matches = {rule: sum(1 for _ in pattern.finditer(path_bytes)) for rule, pattern in PATTERNS.items()}
        display = relative if not any(path_matches.values()) else (
            "<redacted-path:" + hashlib.sha256(path_bytes).hexdigest()[:12] + ">"
        )
        for rule, hits in path_matches.items():
            if hits:
                findings.append({"file": display, "rule": "path-" + rule, "matches": hits})
        if private_path(relative) or name.startswith(".env") or name.endswith((".py", ".pyc")):
            findings.append({"file": display, "rule": "private-or-backend-file", "matches": 1})
        data = path.read_bytes()
        if len(data) != file_size:
            raise ValueError("Bundle changed during scan")
        for rule, pattern in PATTERNS.items():
            hits = sum(1 for _ in pattern.finditer(data))
            if hits:
                findings.append({"file": display, "rule": rule, "matches": hits})
    return {"files_scanned": count, "bytes_scanned": size, "findings": findings,
            "verdict": "review-required" if findings else "no-matching-signatures"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    resolved = args.directory.resolve(strict=True)
    if not resolved.is_relative_to(ROOT.resolve()):
        raise ValueError("Only an own-repository bundle may be scanned")
    report = audit_bundle(resolved)
    print(json.dumps(report, indent=2))
    return 1 if report["findings"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
