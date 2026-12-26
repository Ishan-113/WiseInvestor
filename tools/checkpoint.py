"""Print a compact checkpoint or check saved source identity before resuming."""
import argparse
import json
from pathlib import Path

from release_gate import ROOT, git, snapshot


def identity(root):
    candidate = snapshot(root)
    return {
        "head": candidate["head"],
        "fingerprint": candidate["fingerprint"],
        "tree": git(root, "write-tree").decode().strip(),
        "diff": len(candidate["changed_files"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", type=Path, help="Compare with a previous JSON checkpoint")
    for key in ("tests", "evidence", "failures", "next"):
        parser.add_argument("--" + key)
    args = parser.parse_args()
    current = identity(ROOT)
    if args.check:
        saved = json.loads(args.check.read_text(encoding="utf-8-sig"))
        changed = [k for k in current if current[k] != saved.get(k)]
        if changed:
            raise SystemExit("Reconcile changes before reusing evidence: " + ", ".join(changed))
        print("Source matches. Verify settings and evidence separately.")
        return
    notes = {k: v for k, v in vars(args).items() if k != "check"}
    if not all(v and v.strip() for v in notes.values()):
        parser.error("Supply --tests --evidence --failures --next, or use --check FILE")
    print(json.dumps({**current, **notes}, indent=2))


if __name__ == "__main__":
    main()
