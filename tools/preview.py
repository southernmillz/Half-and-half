"""Make a copy of the site to show around, in the folder `preview`.

The copy says on the page that it does not update by itself. Claude keeps one as an artifact. Which
version that is, is noted in preview_sent.json. That file stays on this computer.

    python tools/preview.py                 make it, and list what changed since the last one sent
    python tools/preview.py --sent VERSION  remember that this copy is now the one on show
"""

import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE, COPY = ROOT / "site", ROOT / "preview"
SENT = Path(__file__).resolve().with_name("preview_sent.json")  # the version on show, and a fingerprint of each file in it

ABOUT = ("Match forecasts for the Premier League, La Liga, the Bundesliga, Serie A, Ligue 1 and the Champions League, drawn as knitted "
         "half-and-half football scarves, 100 stitches long, one per percentage point. Pick a competition and a round, and open a match for the "
         "chance of each score. Every competition has likely line-ups on a pitch, key players, who may be missing or suspended and rest days, and "
         "each club has its squad and every player’s match statistics. A Tips page has daily combinations of picks (doubles, trebles, a long shot), "
         "each with its chance and fair odds, fixed before kick-off and marked won or lost after the matches, plus a table of every day. White page, "
         "club colours, green record section. Football prediction site, soccer predictor.")  # for finding the artifact again
CHANGES = {
    "index.html": [
        ("<title>Half and Half</title>\n", '<title>Half and Half</title>\n<meta name="claude:search" content="%s">\n' % ABOUT),
        ('<p id="updated"></p>', '<p><span id="updated"></span> This is a preview, so it does not update by itself.</p>'),
    ],
    "app.js": [
        ("'Forecasts refresh every two hours, then freeze when the match starts. '",
         "'On the live site, forecasts refresh every two hours, then freeze when the match starts. '"),
    ],
}


def make():
    shutil.rmtree(COPY, ignore_errors=True)
    shutil.copytree(SITE, COPY, ignore=shutil.ignore_patterns(".*"))
    for name, changes in CHANGES.items():
        text = (COPY / name).read_bytes().decode("utf-8")
        for old, new in changes:
            if text.count(old) != 1:
                sys.exit("This has changed in site/%s, so tools/preview.py needs the new wording: %s" % (name, old.strip()))
            text = text.replace(old, new)
        (COPY / name).write_bytes(text.encode("utf-8"))


def fingerprints():
    return {file.relative_to(COPY).as_posix(): hashlib.sha256(file.read_bytes()).hexdigest()[:16]
            for file in sorted(COPY.rglob("*")) if file.is_file()}


def report():
    """What has to be sent to bring the preview on show up to date."""
    now = fingerprints()
    if not SENT.exists():
        return print("The preview has %d files. None are known to be on show yet, so send them all." % len(now))
    sent = json.loads(SENT.read_text(encoding="utf-8"))
    changed = [name for name in now if sent["files"].get(name) != now[name]]
    gone = [name for name in sent["files"] if name not in now]
    print("Compared with version %s, %d files changed and %d are gone.%s" % (sent["version"], len(changed), len(gone), "" if changed or gone else " It is up to date."))
    for title, names in (("Changed:", changed), ("Gone:", gone)):
        if names:
            print("\n  ".join([title] + names))


if __name__ == "__main__":
    if "--sent" in sys.argv:
        version = sys.argv[-1]
        if version == "--sent" or not COPY.exists():
            sys.exit(__doc__)
        SENT.write_text(json.dumps({"version": version, "files": fingerprints()}, indent=0) + "\n", encoding="utf-8")
        print("Version %s is now the one on show." % version)
    else:
        make()
        report()
