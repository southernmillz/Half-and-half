"""Check the newest version of the site and see how the tips did.

    git pull
    python tools/refresh.py            tests, audit, the tips so far, and a new preview copy
    python tools/refresh.py --update   download the results first

The daily job on GitHub downloads the results, fixes the tips and marks them, so get its version with
`git pull`. Use --update only for a copy that no job looks after. Two copies that both fix tips can
end up with different ones for the same day.

It stops at the first step that finds something wrong.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIPS = ["data/combinations.csv", "data/featured.csv"]
SIGNS = {"right": "+", "wrong": "x", "waiting": ".", "void": "o"}


def step(*command):
    done = subprocess.run([sys.executable, *command], cwd=ROOT)
    if done.returncode:
        sys.exit("Stopped, because this found something wrong: python %s" % " ".join(command))


def changed_tips():
    """Rows of fixed tips that a later version changed or removed. There must never be any."""
    history = subprocess.run(["git", "log", "-p", "--format=", "--", *TIPS], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    now = subprocess.run(["git", "diff", "HEAD", "--", *TIPS], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if history.returncode:
        return None  # not a git repository
    return [line[1:] for line in (history.stdout + now.stdout).splitlines() if line.startswith("-") and not line.startswith("---")]


def show_tips():
    tips = json.loads((ROOT / "site" / "data" / "tips.json").read_text(encoding="utf-8"))
    print("\nTips (+ right, x wrong, . waiting, o called off)")
    for day in reversed(tips["recorded"]):
        print("  %s  %s" % (day["day"], ", ".join(
            "%s %s %s" % (one["kind"], "".join(SIGNS[pick["status"]] for pick in one["picks"]), one["status"]) for one in day["combinations"] + day["featured"])))
    total = tips["record"]["all"]
    if total["settled"]:
        print("  Won %d of %d (%.0f%%). Expected: %.0f%%." % (total["won"], total["settled"], 100 * total["won"] / total["settled"], 100 * total["expected"]))
    print("  %d combinations are still to come." % total["waiting"])
    total = tips["featured_record"]["all"]
    print("  Featured: won %d of %d, and %d still to come.\n" % (total["won"], total["settled"], total["waiting"]))


def main():
    if "--update" in sys.argv:
        step("-m", "predictor.update")
    changed = changed_tips()
    if changed:
        sys.exit("Stopped, because fixed tips have changed, and that must never happen:\n  " + "\n  ".join(changed[:10]))
    print("No git history here, so nobody can tell whether fixed tips have changed." if changed is None else "Tips that were fixed have never changed.")
    step("-m", "unittest", "-q")
    step("tools/audit.py")
    show_tips()
    step("tools/preview.py")
    step("-m", "predictor.update", "--check")


if __name__ == "__main__":
    main()
