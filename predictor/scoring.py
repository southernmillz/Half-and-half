"""When each club scores: how its goals split over the two halves and over the minutes.

open-matchday has half-time scores for the leagues, and the minute of most goals. Each match is
kept as one row in data/goals/<competition>/<season>.csv. Outside Germany about one goal in five has
no minute, so the minutes are counted apart from the goals and the site says how many are missing.
"""

from collections import defaultdict

from . import data, open_matchday

GOAL_DIR = data.ROOT / "data" / "goals"
COLUMNS = ["kickoff", "home", "away", "half_home", "half_away", "home_minutes", "away_minutes"]
BANDS = 10  # nine of ten minutes, and one for everything after 90


def refresh(league, season, matches, get=None):
    """Download the half-time scores and goal minutes of the finished matches."""
    path = GOAL_DIR / league / (season + ".csv")
    rows, saved = open_matchday.fetch_goals(league, season, matches, get), data.read_rows(path)
    if len(rows) < len(saved):
        raise data.SourceUnavailable("The download has goals for %d matches but %d are already saved, so it looks incomplete." % (len(rows), len(saved)))
    if rows:
        data.write_rows(path, COLUMNS, [
            dict(row, kickoff=data.write_time(row), home_minutes=" ".join(map(str, row["home_minutes"])), away_minutes=" ".join(map(str, row["away_minutes"])))
            for row in rows])


def load(league, season):
    """data.key(match) -> its half-time score, or None, and the minutes of each side's goals."""
    found = {}
    for row in data.read_rows(GOAL_DIR / league / (season + ".csv")):
        half = [int(row["half_home"]), int(row["half_away"])] if row["half_home"] != "" else None
        minutes = [[int(n) for n in row[side].split()] for side in ("home_minutes", "away_minutes")]
        found[data.key({"league": league, "kickoff": data.parse_time(row["kickoff"]), "home": row["home"], "away": row["away"]})] = half, minutes
    return found


def band(minute):
    """0 for the minutes 1 to 10, up to 8 for 81 to 90, and 9 for later ones."""
    return min(max(minute - 1, 0) // 10, BANDS - 1)


def add_to_page(page, current, found):
    """Give every club on the page its goals this season, by half and by ten minutes."""
    clubs = defaultdict(lambda: {"goals": 0, "halves": [0, 0], "bands": [0] * BANDS})
    for m in current:
        if m["home_goals"] is None:
            continue
        half, minutes = found.get(data.key(m), (None, [[], []]))
        for side, club in enumerate((m["home"], m["away"])):
            about, goals = clubs[club], (m["home_goals"], m["away_goals"])[side]
            about["goals"] += goals
            # Without a half-time score, the goals with a known minute have to do.
            first = half[side] if half else sum(minute <= 45 for minute in minutes[side])
            about["halves"][0] += first
            about["halves"][1] += (goals if half else len(minutes[side])) - first
            for minute in minutes[side]:
                about["bands"][band(minute)] += 1
    if any(sum(about["halves"]) for about in clubs.values()):
        for club, about in clubs.items():
            page["clubs"][club]["scoring"] = about
