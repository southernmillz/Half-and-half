"""After matches: download the results, mark the tips, check everything and make a new preview copy.

    python tools/refresh.py            the whole routine
    python tools/refresh.py --offline  without downloading results first

It stops at the first step that finds something wrong. The site itself doesn't need this, because
the daily job on GitHub downloads and marks by itself.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIPS = ROOT / "data" / "combinations.csv"
SIGNS = {"right": "+", "wrong": "x", "waiting": ".", "void": "o"}


def step(*command):
    done = subprocess.run([sys.executable, *command], cwd=ROOT)
    if done.returncode:
        sys.exit("Stopped, because this found something wrong: python %s" % " ".join(command))


def show_tips():
    tips = json.loads((ROOT / "site" / "data" / "tips.json").read_text(encoding="utf-8"))
    print("\nTips (+ right, x wrong, . waiting, o called off)")
    for day in reversed(tips["recorded"]):
        print("  %s  %s" % (day["day"], ", ".join(
            "%s %s %s" % (one["kind"], "".join(SIGNS[pick["status"]] for pick in one["picks"]), one["status"]) for one in day["combinations"])))
    total = tips["record"]["all"]
    if total["settled"]:
        print("  Won %d of %d (%.0f%%). Expected: %.0f%%." % (total["won"], total["settled"], 100 * total["won"] / total["settled"], 100 * total["expected"]))
    print("  %d combinations are still to come." % total["waiting"])


def main():
    fixed = TIPS.read_text(encoding="utf-8").splitlines() if TIPS.exists() else []
    step("-m", "predictor.update", *sys.argv[1:])
    kept = set(TIPS.read_text(encoding="utf-8").splitlines()) if TIPS.exists() else set()
    if not kept.issuperset(fixed):
        sys.exit("Stopped, because tips that were already fixed have changed. That must never happen.")
    step("-m", "unittest", "-q")
    step("tools/audit.py", *sys.argv[1:])
    show_tips()
    print()
    step("tools/preview.py")
    step("-m", "predictor.update", "--check")


if __name__ == "__main__":
    main()
