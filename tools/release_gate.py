#!/usr/bin/env python
"""Local release evidence gate. It never commits, pushes, deploys or approves."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
DOMAINS = ("backend", "frontend", "strategy", "general")


def git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=root, stderr=subprocess.PIPE)


def paths(raw: bytes) -> set[str]:
    return {p.decode("utf-8", errors="surrogateescape") for p in raw.split(b"\0") if p}


def private_path(name: str) -> bool:
    parts = PurePosixPath(name).parts
    filename = parts[-1].lower() if parts else ""
    database_suffixes = tuple(
        extension + sidecar
        for extension in (".sqlite3", ".sqlite", ".db")
        for sidecar in ("", "-wal", "-shm", "-journal")
    )
    return (
        filename.endswith(database_suffixes + (".pem", ".p12", ".pfx", ".key"))
        or (filename.startswith(".env") and filename not in {".env.example", ".env.sample", ".env.template"})
        or any(p.lower() in {"v55-private", "credentials", "broker-sessions", "journals"} for p in parts)
    )


def required_domains(changed: set[str]) -> list[str]:
    required = set()
    for name in changed:
        if name.startswith("Backend/"):
            required.add("backend")
            if name.startswith(("Backend/apps/recommendations/", "Backend/apps/executions/", "Backend/apps/marketdata/")):
                required.add("strategy")
        elif name.startswith("Frontend/"):
            required.add("frontend")
        elif name.startswith(("tools/", ".agents/", ".github/")) or name in {"AGENTS.md", ".gitignore", "README.md", "docs/RELEASE_WORKFLOW.md"}:
            required.add("general")
    return sorted(required or {"general"})


def snapshot(root: Path = ROOT) -> dict:
    root = root.resolve()
    head = git(root, "rev-parse", "HEAD").decode().strip()
    changed = paths(git(root, "diff", "--name-only", "--no-renames", "-z", "HEAD", "--"))
    changed |= paths(git(root, "diff", "--cached", "--name-only", "--no-renames", "-z", "HEAD", "--"))
    untracked = paths(git(root, "ls-files", "--others", "--exclude-standard", "-z"))
    changed |= untracked
    blocked = sorted(
        name for name in changed
        if private_path(name)
        or any(part.lower() in {".tmp", ".venv"} for part in PurePosixPath(name).parts)
    )
    if blocked:
        raise ValueError("Sensitive path(s) in candidate; exclude from handoff: " + ", ".join(blocked))
    digest = hashlib.sha256()

    def add(value: bytes) -> None:
        digest.update(len(value).to_bytes(8, "big"))
        digest.update(value)

    add(head.encode())
    # Both staged and working tree diffs: partial staging cannot hide changes.
    add(git(root, "diff", "--binary", "--no-ext-diff", "HEAD", "--"))
    add(git(root, "diff", "--cached", "--binary", "--no-ext-diff", "HEAD", "--"))
    # Untracked files are not included by git diff. Hash content without logging it.
    for name in sorted(untracked):
        file = root / name
        if file.is_symlink() or not file.resolve().is_relative_to(root) or not file.is_file():
            raise ValueError(f"Unsafe untracked path: {name}")
        add(name.encode("utf-8", errors="surrogateescape"))
        add(file.read_bytes())
    return {"head": head, "fingerprint": digest.hexdigest(), "changed_files": sorted(changed),
            "required_reviews": required_domains(changed)}


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def evidence_dir(root: Path, fingerprint: str) -> Path:
    return root / ".tmp" / "release-gate" / fingerprint


@contextmanager
def evidence_lock(root: Path, fingerprint: str, purpose: str):
    """OS advisory lock is released on process exit, including an interrupted run."""
    folder = evidence_dir(root, fingerprint)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f"{purpose}.lock").open("a+b") as file:
        file.seek(0, os.SEEK_END)
        if file.tell() == 0:
            file.write(b"0")
            file.flush()
        file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError(f"Concurrent {purpose} operation; wait for the current one") from exc
        try:
            yield
        finally:
            file.seek(0)
            if os.name == "nt":
                msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(file.fileno(), fcntl.LOCK_UN)


def read_state(root: Path, candidate: dict) -> dict:
    path = evidence_dir(root, candidate["fingerprint"]) / "evidence.json"
    if not path.exists():
        return {"candidate": candidate, "reviews": {}, "benchmark": None, "regression": None}
    state = json.loads(path.read_text(encoding="utf-8"))
    if state.get("candidate", {}).get("fingerprint") != candidate["fingerprint"]:
        raise ValueError("Evidence fingerprint mismatch")
    return state


def save_state(root: Path, state: dict) -> None:
    folder = evidence_dir(root, state["candidate"]["fingerprint"])
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / "evidence.json"
    temp = folder / "evidence.json.tmp"
    temp.write_text(json.dumps(state, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    temp.replace(file)


def current(root: Path, expected: str) -> dict:
    candidate = snapshot(root)
    if candidate["fingerprint"] != expected:
        raise ValueError("Candidate changed. Re-review the new snapshot; old evidence is not valid.")
    return candidate


def record_review(root: Path, fingerprint: str, scope: str, reviewer: str, verdict: str, note: str) -> None:
    candidate = current(root, fingerprint)
    if not reviewer.strip() or not note.strip():
        raise ValueError("Reviewer identity and evidence/finding notes are required")
    with evidence_lock(root, fingerprint, "state"):
        state = read_state(root, candidate)
        state["reviews"][scope] = {"reviewer": reviewer, "verdict": verdict, "note": note, "at": timestamp()}
        save_state(root, state)


def record_benchmark(root: Path, fingerprint: str, verdict: str, note: str, artifact: str | None) -> None:
    candidate = current(root, fingerprint)
    if not note.strip():
        raise ValueError("Benchmark outcome and evidence/reason are required")
    if verdict == "not-applicable" and "strategy" in candidate["required_reviews"]:
        raise ValueError("Strategy-domain changes require offline replay/benchmark evidence")
    info = None
    if verdict == "pass":
        if not artifact:
            raise ValueError("A passing benchmark requires a local report artifact")
        path = (root / artifact).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file() or private_path(path.relative_to(root.resolve()).as_posix()):
            raise ValueError("Benchmark artifact must be a non-sensitive local repo file")
        info = {"path": path.relative_to(root.resolve()).as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    with evidence_lock(root, fingerprint, "state"):
        state = read_state(root, candidate)
        state["benchmark"] = {"verdict": verdict, "note": note, "artifact": info, "at": timestamp()}
        save_state(root, state)


def evidence_file(root: Path, info: dict) -> bool:
    path = (root / info.get("path", "")).resolve()
    return (path.is_relative_to(root.resolve()) and path.is_file()
            and hashlib.sha256(path.read_bytes()).hexdigest() == info.get("sha256"))


def file_record(root: Path, path: Path) -> dict:
    return {"path": path.relative_to(root).as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def regression_valid(root: Path, entry: dict) -> bool:
    checks = entry.get("checks", [])
    artifacts = entry.get("build_artifacts", [])
    expected_names = {"gate-unit", "django", "flutter", "web-build"}
    if (entry.get("verdict") != "pass" or entry.get("snapshot_stable") is not True
            or len(checks) != len(expected_names) or {c.get("name") for c in checks} != expected_names
            or len(artifacts) != 2):
        return False
    if len({c.get("log", {}).get("path") for c in checks}) != len(checks):
        return False
    if {PurePosixPath(i.get("path", "")).name for i in artifacts} != {"index.html", "main.dart.js"}:
        return False
    return (all(c.get("exit_code") == 0 and evidence_file(root, c.get("log", {})) for c in checks)
            and all(evidence_file(root, i) for i in artifacts))


def status(root: Path, candidate: dict) -> dict:
    state = read_state(root, candidate)
    missing = [f"review:{scope}" for scope in candidate["required_reviews"]
               if state["reviews"].get(scope, {}).get("verdict") != "pass"]
    # Any explicit failure requires correction even if that scope was optional.
    missing.extend(f"review:{scope}" for scope, review in state["reviews"].items()
                   if review.get("verdict") == "fail" and f"review:{scope}" not in missing)
    bench = state.get("benchmark") or {}
    if (bench.get("verdict") not in {"pass", "not-applicable"}
            or ("strategy" in candidate["required_reviews"] and bench.get("verdict") != "pass")):
        missing.append("benchmark")
    elif bench.get("verdict") == "pass":
        info = bench.get("artifact") or {}
        if not evidence_file(root, info):
            missing.append("benchmark:artifact_changed")
    regression = state.get("regression") or {}
    if not regression_valid(root, regression):
        missing.append("regression")
    return {"candidate": candidate, "state": "BLOCKED" if missing else "READY_FOR_HUMAN_REVIEW",
            "outstanding": missing, "reviews": state["reviews"], "benchmark": bench,
            "regression": regression, "release_approval": "NOT_GRANTED_BY_TOOL"}


# Keep only OS/toolchain variables, not arbitrary inherited broker/payment keys.
_TOOL_ENV = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "OS", "TEMP", "TMP",
             "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "HOME", "APPDATA", "LOCALAPPDATA",
             "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "PROGRAMDATA", "SYSTEMDRIVE",
             "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "PROCESSOR_IDENTIFIER", "LANG", "TZ",
             "FLUTTER_ROOT", "PUB_CACHE", "ANDROID_HOME", "ANDROID_SDK_ROOT", "JAVA_HOME", "CHROME_EXECUTABLE"}


def isolated_environments(folder: Path, inherited=None) -> tuple[dict, dict]:
    inherited = os.environ if inherited is None else inherited
    tool_env = {k: v for k, v in inherited.items() if k.upper() in _TOOL_ENV}
    backend_env = dict(tool_env, DJANGO_SETTINGS_MODULE="config.settings.test", FEATURE_AUTOMATED_EXECUTION_ENABLED="false",
                       V55_AUTO_SCAN_ENABLED="false", PAYMENT_CHECKOUT_MODE="DEMO", MOCK_BROKER_ENABLED="true")
    # Report and scanner paths that default to LOCALAPPDATA must not use the real journal.
    local = folder / "fixture-localappdata"
    local.mkdir(parents=True, exist_ok=True)
    backend_env["LOCALAPPDATA"] = str(local)
    return backend_env, tool_env


def run_checks(root: Path, expected: str, flutter: str | None, *,
               serial: bool = False, flutter_concurrency: int | None = None) -> bool:
    if flutter_concurrency is not None and (type(flutter_concurrency) is not int or flutter_concurrency < 1):
        raise ValueError("Flutter test concurrency must be a positive integer")
    execution = {"serial": serial, "flutter_concurrency": flutter_concurrency}
    candidate = current(root, expected)
    with evidence_lock(root, expected, "checks"):
        candidate = current(root, expected)
        # Invalidate an earlier success before launching anything; if killed, the
        # state remains running/blocked and OS releases the attempt lock.
        attempt = uuid.uuid4().hex
        folder = evidence_dir(root, expected) / "attempts" / attempt
        folder.mkdir(parents=True)
        with evidence_lock(root, expected, "state"):
            state = read_state(root, candidate)
            state["regression"] = {"verdict": "running", "attempt": attempt,
                                   "execution": execution, "at": timestamp()}
            save_state(root, state)
        checks = []
        artifacts = []
        passed = False
        stable = False
        try:
            backend = root / "Backend"
            front = root / "Frontend"
            python = backend / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
            if not python.is_file():
                raise ValueError("Backend virtual environment missing; see README")
            flutter_cmd = flutter or shutil.which("flutter")
            if not flutter_cmd:
                raise ValueError("Flutter executable missing; supply --flutter PATH")
            backend_env, tool_env = isolated_environments(folder)

            def run(name: str, cmd: list[str], cwd: Path) -> dict:
                logfile = folder / f"{name}.log"
                with logfile.open("w", encoding="utf-8") as log:
                    env = backend_env if name in {"django", "gate-unit"} else tool_env
                    completed = subprocess.run(cmd, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, check=False)
                return {"name": name, "exit_code": completed.returncode, "log": file_record(root, logfile)}

            checks.append(run("gate-unit", [str(python), "-m", "unittest", "discover", "-s", "tools", "-p", "test_*.py"], root))
            django_test = [str(python), "check_all.py", "--offline"]
            flutter_test = [flutter_cmd, "test", "--no-pub", "--reporter", "expanded"]
            if flutter_concurrency is not None:
                flutter_test.extend(("--concurrency", str(flutter_concurrency)))
            if serial:
                checks.append(run("django", django_test, backend))
                checks.append(run("flutter", flutter_test, front))
            else:
                with ThreadPoolExecutor(max_workers=2) as executor:
                    back_task = executor.submit(run, "django", django_test, backend)
                    front_task = executor.submit(run, "flutter", flutter_test, front)
                    checks.extend((back_task.result(), front_task.result()))
            if all(c["exit_code"] == 0 for c in checks):
                checks.append(run("web-build", [flutter_cmd, "build", "web", "--release", "--no-pub", "--no-web-resources-cdn",
                                               "--no-wasm-dry-run", "-t", "lib/user_main.dart", "--output", str(folder / "web-build")], front))
            stable = snapshot(root)["fingerprint"] == expected
            build_paths = [folder / "web-build" / f for f in ("index.html", "main.dart.js")]
            artifacts = [file_record(root, p) for p in build_paths if p.is_file()]
            passed = stable and len(checks) == 4 and len(artifacts) == 2 and all(c["exit_code"] == 0 for c in checks)
            return passed
        finally:
            # Preserve concurrently recorded reviews/benchmarks. New attempts use
            # separate logs/build outputs, never stale artifacts from past runs.
            with evidence_lock(root, expected, "state"):
                state = read_state(root, candidate)
                state["regression"] = {"verdict": "pass" if passed else "fail", "attempt": attempt,
                                       "snapshot_stable": stable, "checks": checks,
                                       "build_artifacts": artifacts, "execution": execution, "at": timestamp()}
                save_state(root, state)


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a positive integer") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("snapshot", help="Fingerprint staged, unstaged and untracked source changes")
    sub.add_parser("status", help="Report missing evidence; never grant release approval")
    review = sub.add_parser("review", help="Record an independent review attestation against the exact snapshot")
    review.add_argument("--snapshot", required=True)
    review.add_argument("--scope", choices=DOMAINS, required=True)
    review.add_argument("--reviewer", required=True)
    review.add_argument("--verdict", choices=("pass", "fail"), required=True)
    review.add_argument("--note", required=True)
    benchmark = sub.add_parser("benchmark", help="Record measured performance evidence or explain why not applicable")
    benchmark.add_argument("--snapshot", required=True)
    benchmark.add_argument("--verdict", choices=("pass", "fail", "not-applicable"), required=True)
    benchmark.add_argument("--note", required=True)
    benchmark.add_argument("--artifact")
    checks = sub.add_parser("checks", help="Run isolated Django + Flutter tests and build; no deployment")
    checks.add_argument("--snapshot", required=True)
    checks.add_argument("--flutter")
    checks.add_argument("--serial", action="store_true",
                        help="Run full Django and Flutter suites sequentially (lower peak memory)")
    checks.add_argument("--flutter-concurrency", type=positive_int,
                        help="Set the number of concurrent Flutter test suites; no tests are skipped")
    args = parser.parse_args()
    try:
        if args.command == "snapshot":
            print(json.dumps(snapshot(), indent=2))
        elif args.command == "status":
            result = status(ROOT, snapshot())
            print(json.dumps(result, indent=2))
            return 0 if result["state"] != "BLOCKED" else 2
        elif args.command == "review":
            record_review(ROOT, args.snapshot, args.scope, args.reviewer, args.verdict, args.note)
        elif args.command == "benchmark":
            record_benchmark(ROOT, args.snapshot, args.verdict, args.note, args.artifact)
        elif args.command == "checks":
            return 0 if run_checks(ROOT, args.snapshot, args.flutter, serial=args.serial,
                                   flutter_concurrency=args.flutter_concurrency) else 2
        return 0
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Release gate blocked: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
