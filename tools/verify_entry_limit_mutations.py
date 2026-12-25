#!/usr/bin/env python
"""Offline mutation pilot using a real fixture test and in-memory function copies.

Never patches an import used by a live server, edits production source, submits
orders, or uses a developer database. A mutant is detected only with the exact
expected assertion/exception, not an unrelated test environment failure.
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from release_gate import isolated_environments

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "Backend/apps/executions/entry_limits.py"
TEST = "apps.executions.test_entry_limits.EntryLimitTests.test_bounded_reservation_model"
MUTANTS = {
    "permit_over_cap": ("threshold=CAP-other-amount", "threshold=CAP-other", "AssertionError: ValidationError not raised"),
    "reject_exact_cap": ("committed__lte=threshold", "committed__lt=threshold", "This entry exceeds the INR 100,000 daily turnover allowance"),
}
PREFIX = "MUTATION_RESULT="


def run_child(case: str) -> int:
    if os.environ.get("DJANGO_SETTINGS_MODULE") != "config.settings.test" or os.environ.get("WISEINVESTOR_MUTATION_CHILD") != "1":
        raise RuntimeError("Launch through the isolated parent runner")
    sys.path.insert(0, str(ROOT / "Backend"))
    import django
    from django.conf import settings
    from django.test.runner import DiscoverRunner

    django.setup()
    db = settings.DATABASES["default"]
    if (db["ENGINE"] != "django.db.backends.sqlite3" or db["NAME"] != ":memory:"
            or settings.FEATURE_FLAGS["AUTOMATED_EXECUTION_ENABLED"]
            or not settings.FEATURE_FLAGS["MOCK_BROKER_ENABLED"]
            or settings.V55_AUTO_SCAN_ENABLED or settings.PAYMENT_CHECKOUT_MODE != "DEMO"):
        raise RuntimeError("Mutation pilot requires local in-memory fixtures only")

    from apps.executions import entry_limits, test_entry_limits

    actual = entry_limits.reserve
    if case == "baseline":
        receiver = actual
        expected = None
    else:
        old, new, expected = MUTANTS[case]
        source = inspect.getsource(actual)
        if source.count(old) != 1:
            raise RuntimeError("Mutation source changed: explicitly re-review pilot")
        namespace = dict(vars(entry_limits))
        exec(compile(source.replace(old, new, 1), "<fixture-only mutation>", "exec"), namespace)
        receiver = namespace["reserve"]

    class RecordingRunner(DiscoverRunner):
        def suite_result(self, suite, result, **kwargs):
            self.recorded_result = result
            return super().suite_result(suite, result, **kwargs)

    runner = RecordingRunner(verbosity=0, failfast=True, interactive=False)
    # Only the imported reference in the fixture module is replaced. The actual
    # entry_limits.reserve function and file are untouched, even in this process.
    with patch.object(test_entry_limits, "reserve", receiver):
        runner.run_tests([TEST])
    result = runner.recorded_result
    failures = list(result.failures) + list(result.errors)
    exact = (len(failures) == 1 and TEST in failures[0][0].id() and expected is not None
             and expected in failures[0][1])
    passed = (result.testsRun == 1 and not failures and not result.skipped) if case == "baseline" else (
        result.testsRun == 1 and exact and not result.skipped)
    if entry_limits.reserve is not actual or test_entry_limits.reserve is not actual:
        raise RuntimeError("Fixture patch not restored")
    report = {"case": case, "tests_run": result.testsRun, "failures": len(result.failures),
              "errors": len(result.errors), "expected_detected": bool(exact), "verified": bool(passed)}
    print(PREFIX + json.dumps(report), flush=True)
    return 0 if passed else 1


def run_parent() -> int:
    before = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    reports = []
    with TemporaryDirectory(prefix="wise-entry-mutation-") as folder:
        env, _ = isolated_environments(Path(folder))
        env["WISEINVESTOR_MUTATION_CHILD"] = "1"
        for case in ("baseline", *MUTANTS):
            proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--child", case],
                                  cwd=ROOT / "Backend", env=env, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=180)
            lines = [line for line in proc.stdout.splitlines() if line.startswith(PREFIX)]
            if proc.returncode or len(lines) != 1:
                # Never report a setup/unknown error as a killed mutant.
                print(f"{case}: verification failed (exit {proc.returncode})", file=sys.stderr)
                return 1
            report = json.loads(lines[0][len(PREFIX):])
            if report.get("case") != case or report.get("verified") is not True:
                raise RuntimeError("Missing expected fixture evidence")
            reports.append(report)
            print(json.dumps(report), flush=True)
    unchanged = hashlib.sha256(SOURCE.read_bytes()).hexdigest() == before
    killed = sum(item["expected_detected"] for item in reports if item["case"] != "baseline")
    print(json.dumps({"baseline_passed": reports[0]["verified"], "mutants_detected": killed,
                      "mutants_tested": len(MUTANTS), "source_unchanged": unchanged}), flush=True)
    return 0 if unchanged and killed == len(MUTANTS) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", choices=("baseline", *MUTANTS), help=argparse.SUPPRESS)
    arguments = parser.parse_args()
    raise SystemExit(run_child(arguments.child) if arguments.child else run_parent())
