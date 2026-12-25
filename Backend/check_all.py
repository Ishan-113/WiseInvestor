#!/usr/bin/env python
"""Run the documented backend checks in one isolated Django process."""
import argparse
from contextlib import nullcontext
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", nargs="*", help="Optional Django test labels; default: full suite")
    parser.add_argument("-v", "--verbosity", type=int, choices=(0, 1, 2, 3), default=1)
    parser.add_argument("--offline", action="store_true", help="Deny Python socket/DNS operations in fixture-only QA")
    args = parser.parse_args()
    # Force isolated test settings regardless of the local runserver environment.
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.test"
    os.environ["FEATURE_AUTOMATED_EXECUTION_ENABLED"] = "false"
    os.environ["V55_AUTO_SCAN_ENABLED"] = "false"
    os.chdir(Path(__file__).resolve().parent)

    from offline_test_guard import block_test_network

    with block_test_network() if args.offline else nullcontext():
        import django
        from django.core.management import call_command

        django.setup()
        call_command("check", verbosity=args.verbosity)
        call_command("makemigrations", check_changes=True, dry_run=True, interactive=False,
                     skip_checks=False, verbosity=args.verbosity)
        call_command("test", *args.labels, interactive=False, verbosity=args.verbosity)


if __name__ == "__main__":
    main()
