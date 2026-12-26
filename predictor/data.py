"""What the other files share: clubs, seasons, stored matches and downloading.

Every competition has a folder in data/matches with one CSV file for each season.
Finished seasons never change. The current one is refreshed by the daily job, from
premier_league.py or open_matchday.py.

Cup and European matches are kept in data/cups, to work out how much rest a club
has had and who has been playing. Player data is in data/players. See players.py.
"""

import csv
import http.client
import io
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, time, timezone
from pathlib import Path
from time import monotonic, sleep

from .leagues import LEAGUES, is_knockout

ROOT = Path(__file__).resolve().parent.parent
MATCH_DIR = ROOT / "data" / "matches"
CUP_DIR = ROOT / "data" / "cups"
CLUBS_FILE = Path(__file__).resolve().parent / "clubs.json"
PLAIN_COLOURS = {"base": "#0f6b66", "stripe": "#ffffff"}  # until a new club has its own

COLUMNS = ["season", "gameweek", "kickoff", "home", "away",
           "home_goals", "away_goals", "home_xg", "away_xg"]
CUP_COLUMNS = ["kickoff", "competition", "club", "played"]  # `played` is a list of player numbers, if known

FILE_SERVER = "https://raw.githubusercontent.com/"
API = "https://api.github.com/repos/%s/%s/contents/%s?ref=%s"
WAITS = (0, 2, 8, 20)  # seconds to wait before each try
PATIENCE = 240         # a run that is this old, in seconds, doesn't wait any more, because the job's time is limited
STARTED = monotonic()
downloads = Counter()  # which server the files came from, for the run's log


class SourceUnavailable(Exception):
    """A data source could not be read."""


class NotPublished(SourceUnavailable):
    """The source works, but does not have this file yet."""


# ---------------------------------------------------------------- clubs

def load_clubs():
    """Every club's code and colours. The file groups them by country, which only helps the reader."""
    countries = json.loads(CLUBS_FILE.read_text(encoding="utf-8"))
    return {name: club for clubs in countries.values() for name, club in clubs.items()}


def club_colours(name, clubs):
    club = clubs.get(name) or dict(PLAIN_COLOURS, code=name[:3].upper())
    return {k: club[k] for k in ("code", "short", "base", "stripe", "ink") if k in club}


def club_lookup(clubs=None):
    """Map every spelling of a club's name to the one this project uses."""
    names = {}
    for name, club in (clubs or load_clubs()).items():
        names[name] = name
        for alias in club["aliases"]:
            names[alias] = name
    return names


# ---------------------------------------------------------------- seasons and matches

def season_for(day):
    """The season a date belongs to. A new season starts on 1 July."""
    start = day.year if day.month >= 7 else day.year - 1
    return "%d-%02d" % (start, (start + 1) % 100)


def key(m):
    """What makes a match unique. The last part is for the Champions League, where two
    clubs can meet twice at the same ground: once in the league phase and once after it."""
    return m["league"], season_for(m["kickoff"]), m["home"], m["away"], is_knockout(m["league"], m["kickoff"])


# ---------------------------------------------------------------- CSV files

def load_matches(league):
    matches = []
    for path in sorted((MATCH_DIR / league).glob("*.csv")):
        matches += [_from_row(row, league) for row in read_rows(path)]
    return sorted(matches, key=_order)


def load_everything():
    return {league: load_matches(league) for league in LEAGUES}


def save_season(league, season, matches):
    write_rows(MATCH_DIR / league / (season + ".csv"), COLUMNS, [
        dict(m, kickoff=write_time(m)) for m in sorted(matches, key=_order)])


def load_cups(season):
    """Every cup match in a season, one row for each club in it."""
    rows = []
    for path in sorted((CUP_DIR / season).glob("*.csv")):
        for row in read_rows(path):
            rows.append(dict(row, kickoff=parse_time(row["kickoff"]), played=[int(p) for p in row["played"].split()]))
    return rows


def save_cups(season, name, cups):
    write_rows(CUP_DIR / season / (name + ".csv"), CUP_COLUMNS, [
        dict(c, kickoff=write_time(c), played=" ".join(map(str, c.get("played", ()))))
        for c in sorted(cups, key=lambda c: (c["kickoff"], c["club"]))])


def read_rows(path):
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_table(text):
    return list(csv.DictReader(io.StringIO(text)))


def write_rows(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, columns, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _order(m):
    return m["kickoff"], m["home"]


def _from_row(row, league):
    def number(name, kind):
        return kind(row[name]) if row[name] != "" else None
    return {
        "league": league,
        "season": row["season"],
        "gameweek": int(row["gameweek"]),
        "kickoff": parse_time(row["kickoff"]),
        "undated": len(row["kickoff"]) == 10,
        "home": row["home"],
        "away": row["away"],
        "home_goals": number("home_goals", int),
        "away_goals": number("away_goals", int),
        "home_xg": number("home_xg", float),
        "away_xg": number("away_xg", float),
    }


def parse_time(text):
    """Read a kick-off time. Our own files use UTC. A date without a time, which means
    the kick-off has not been decided yet, is read as noon on that day."""
    text = text.strip().replace(" ", "T").replace("Z", "+00:00")
    moment = datetime.fromisoformat(text)
    if len(text) == 10:
        moment = datetime.combine(moment, time(12))
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def write_time(m):
    return m["kickoff"].strftime("%Y-%m-%d" if m.get("undated") else "%Y-%m-%dT%H:%MZ")


# ---------------------------------------------------------------- downloading

def download(url):
    """Read a file from the web, with a few tries.

    All sources are on GitHub, whose file server is too busy now and then. The daily job asks GitHub's API
    first, with the key that GitHub gives to every job (READ_KEY). Without a key only the file server is left.
    """
    routes = [urllib.request.Request(url, headers={"User-Agent": "half-and-half-predictor"})]
    key = os.environ.get("READ_KEY")
    if key and url.startswith(FILE_SERVER):
        owner, repository, branch, path = url[len(FILE_SERVER):].split("/", 3)
        routes.insert(0, urllib.request.Request(API % (owner, repository, path, branch), headers={
            "User-Agent": "half-and-half-predictor", "Accept": "application/vnd.github.raw+json", "Authorization": "Bearer " + key}))
    for wait in WAITS:
        if wait and monotonic() > STARTED + PATIENCE:
            break
        sleep(wait)
        for request in routes:
            try:
                with urllib.request.urlopen(request, timeout=20) as response:
                    text = response.read().decode("utf-8-sig")
                downloads[urllib.parse.urlsplit(request.full_url).hostname] += 1
                return text
            except urllib.error.HTTPError as error:
                if error.code == 404 and request is routes[-1]:  # the API also says this when it won't answer
                    raise NotPublished("Not found: " + url)
                problem = error
            except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError) as error:
                problem = error
    raise SourceUnavailable("Could not download %s (%s)" % (url, problem))
