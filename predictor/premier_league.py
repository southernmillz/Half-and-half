"""The Premier League: fixtures, results, expected goals, players and injuries from FPL Core Insights.

It is updated about three times a day and needs no API key. Scores are checked against
open-matchday and openfootball, wherever they have the match too.
"""

import json
from collections import Counter, defaultdict
from datetime import timedelta

from . import data, open_matchday
from .leagues import PREMIER_LEAGUE

FPL_CORE = "https://raw.githubusercontent.com/olbauday/FPL-Core-Insights/main/data"
OPENFOOTBALL = "https://raw.githubusercontent.com/openfootball/football.json/master"
GAMEWEEKS = 38

# The statistics kept for each appearance: our name, the source's name, decimals.
STATS = [
    ("minutes", "minutes_played", 0), ("goals", "goals", 0), ("assists", "assists", 0),
    ("xg", "xg", 2), ("xa", "xa", 2), ("shots", "total_shots", 0), ("on_target", "shots_on_target", 0),
    ("chances", "chances_created", 0), ("touches", "touches", 0), ("passes", "accurate_passes", 0), ("tackles", "tackles_won", 0),
    ("interceptions", "interceptions", 0), ("blocks", "blocks", 0), ("clearances", "clearances", 0),
    ("recoveries", "recoveries", 0), ("duels", "duels_won", 0), ("fouls", "fouls_committed", 0),
    ("saves", "saves", 0), ("conceded", "goals_conceded", 0), ("prevented", "goals_prevented", 2), ("sprints", "number_of_sprints", 0), ("distance", "distance_covered", 0),
    ("top_speed", "top_speed", 1),
]
STAT_NAMES = [name for name, _, _ in STATS]
# For an outfield player, the source leaves these blank when he had none.
BLANK_IS_NONE = {"xg", "xa", "shots", "on_target", "chances", "duels", "sprints"}
APPEARANCE_COLUMNS = ["gameweek", "home", "away", "club", "player", "started"] + STAT_NAMES
SQUAD_COLUMNS = ["player", "name", "full_name", "club", "position", "status", "chance", "note",
                 "yellow_cards", "red_cards", "price"]


def fetch_season(season, get=None):
    """Download every fixture and result for a season.

    Returns a dict with `matches`, `cups`, `new_clubs` and `club_codes`.
    `new_clubs` maps clubs that are missing from clubs.json to their short code,
    so a promoted club never breaks the job.
    """
    get = get or data.download
    folder = season_folder(season)
    names, new_clubs, by_code = data.club_lookup(), {}, {}

    for row in data.read_table(get("%s/teams.csv" % folder)):
        name = names.get(row["name"])
        if name is None:
            name = row["name"]
            new_clubs[name] = row["short_name"]
        by_code[whole(row["code"])] = name

    matches, cups = {}, {}
    for week in range(1, GAMEWEEKS + 1):
        try:
            rows = data.read_table(get("%s/By%%20Gameweek/GW%d/matches.csv" % (folder, week)))
        except data.NotPublished:
            continue  # a gameweek may have no file until its dates are set
        for row in rows:
            if not row["kickoff_time"].strip():
                continue  # postponed, with no new date yet
            if row["tournament"] != "prem":
                for code in (row["home_team"], row["away_team"]):
                    club = by_code.get(whole(code))
                    if club:
                        cups[row["match_id"], club] = {"kickoff": data.parse_time(row["kickoff_time"]),
                                                       "competition": row["tournament"], "club": club}
                continue
            m = _from_fpl_core(row, season, week, by_code)
            # A postponed match can be listed twice. Keep the one that was
            # played, or failing that the later date.
            other = matches.get((m["home"], m["away"]))
            if other is None or _rank(m) > _rank(other):
                matches[m["home"], m["away"]] = m

    if not matches:
        raise data.NotPublished("No %s fixtures have been published yet." % season)

    matches = list(matches.values())
    corrections = check_scores(matches, season, get)
    for line in corrections:
        print("Corrected:", line)
    return {"matches": matches, "cups": list(cups.values()), "new_clubs": new_clubs, "club_codes": by_code}


def season_folder(season):
    return "%s/%s-%d" % (FPL_CORE, season[:4], int(season[:4]) + 1)


def whole(text):
    """Read a whole number that may be written as '14.0', or None if it is blank."""
    text = (text or "").strip()
    return int(float(text)) if text and text.lower() != "nan" else None


def _rank(m):
    return m["home_goals"] is not None, m["kickoff"]


def _from_fpl_core(row, season, week, by_code):
    finished = row["finished"].strip().lower() == "true"

    def number(key):
        value = (row.get(key) or "").strip()
        return float(value) if finished and value not in ("", "nan") else None

    home_goals, away_goals = number("home_score"), number("away_score")
    return {
        "source_id": row["match_id"],  # links to the player data, not saved
        "league": PREMIER_LEAGUE,
        "season": season,
        "gameweek": week,
        "kickoff": data.parse_time(row["kickoff_time"]),
        "undated": False,
        "home": by_code[whole(row["home_team"])],
        "away": by_code[whole(row["away_team"])],
        "home_goals": None if home_goals is None else int(home_goals),
        "away_goals": None if away_goals is None else int(away_goals),
        "home_xg": number("home_expected_goals_xg"),
        "away_xg": number("away_expected_goals_xg"),
    }


def check_scores(matches, season, get=None):
    """Compare scores with two other sources and correct one that nobody else agrees with.

    Over the six seasons before 2026/27, openfootball agreed with a third source on all
    2,280 results, while FPL Core Insights had one wrong in 2025/26.
    """
    opinions = []
    for read in (open_matchday_scores, openfootball_scores):
        try:
            opinions.append(read(season, get))
        except (data.SourceUnavailable, ValueError, KeyError):
            pass  # only a second opinion, so carry on without it

    corrections = []
    for m in matches:
        ours = m["home_goals"], m["away_goals"]
        theirs = [scores[m["home"], m["away"]] for scores in opinions if (m["home"], m["away"]) in scores]
        if theirs and ours[0] is not None and ours not in theirs:
            right = Counter(theirs).most_common(1)[0][0]
            corrections.append("%s v %s was %d-%d, now %d-%d" % (m["home"], m["away"], *ours, *right))
            m["home_goals"], m["away_goals"] = right
    return corrections


def open_matchday_scores(season, get=None):
    return open_matchday.scores(PREMIER_LEAGUE, season, get)


def openfootball_scores(season, get=None):
    names, scores = data.club_lookup(), {}
    for m in json.loads((get or data.download)("%s/%s/en.1.json" % (OPENFOOTBALL, season)))["matches"]:
        score = m.get("score")
        if score:
            score = score["ft"] if isinstance(score, dict) else score
            scores[names.get(m["team1"], m["team1"]), names.get(m["team2"], m["team2"])] = tuple(score)
    return scores


# ---------------------------------------------------------------- players

def refresh_players(where, season, download, now, get=None):
    """Bring the season's player files in the folder `where` up to date."""
    source, codes, get = season_folder(season), download["club_codes"], get or data.download
    _refresh_missing(where, source, get)
    _refresh_appearances(where, source, codes, download["matches"], now, get)
    _refresh_squads(where, source, codes, get)


def _snapshot(source, week, name, get):
    """A gameweek's copy of a file, or [] if the gameweek has not begun."""
    try:
        return data.read_table(get("%s/By%%20Gameweek/GW%d/%s.csv" % (source, week, name)))
    except data.NotPublished:
        return []


def _refresh_missing(where, source, get):
    """Note who was ruled out as each gameweek ended. Only the newest one still changes."""
    saved = defaultdict(set)
    for row in data.read_rows(where / "missing.csv"):
        saved[int(row["gameweek"])].add(int(row["player"]))
    week = max(saved, default=1)
    while week <= GAMEWEEKS:
        rows = _snapshot(source, week, "playerstats", get)
        if not rows:
            break
        saved[week] = {whole(r["id"]) for r in rows if ruled_out(r["status"], whole(r["chance_of_playing_next_round"]))
                       and r["status"] != "u"}
        week += 1
    data.write_rows(where / "missing.csv", ["gameweek", "player"],
                    [{"gameweek": w, "player": p} for w in sorted(saved) for p in sorted(saved[w])])


def ruled_out(status, chance):
    """True if a player is out or unlikely. a: available, d: doubtful, i: injured,
    s: suspended, n: not eligible, u: has left the club."""
    if status == "a":
        return False
    return chance < 50 if chance is not None else status != "d"


def _refresh_appearances(where, source, codes, matches, now, get):
    """Add new matches. Recent ones are read again because statistics get corrected."""
    saved = defaultdict(list)
    for row in data.read_rows(where / "appearances.csv"):
        if list(row) != APPEARANCE_COLUMNS:
            break  # the columns have changed, so read every match again
        saved[row["home"], row["away"]].append(row)

    by_week = defaultdict(list)
    for m in matches:
        if m["home_goals"] is not None:
            by_week[m["gameweek"]].append(m)
    for week, played in sorted(by_week.items()):
        wanted = [m for m in played
                  if (m["home"], m["away"]) not in saved or m["kickoff"] > now - timedelta(days=10)]
        if not wanted:
            continue
        ids = {m["source_id"]: m for m in wanted}
        # Squads as they were that week, so a later transfer does not rewrite history.
        squad = {whole(r["player_id"]): (codes.get(whole(r["team_code"])), r["position"])
                 for r in _snapshot(source, week, "players", get)}
        fresh = defaultdict(list)
        for row in _snapshot(source, week, "playermatchstats", get):
            m = ids.get(row["match_id"])
            if m is None or not whole(row["minutes_played"]):
                continue
            player = whole(row["player_id"])
            club, position = squad.get(player, (None, None))
            if club not in (m["home"], m["away"]):
                continue
            entry = {"gameweek": week, "home": m["home"], "away": m["away"], "club": club, "player": player,
                     "started": int(whole(row["start_min"]) == 0)}
            for name, theirs, decimals in STATS:
                entry[name] = _tidy(row.get(theirs), decimals)
                if position == "Goalkeeper" and name == "passes":
                    entry[name] = _tidy(row.get("gk_accurate_passes"), decimals)
                elif position != "Goalkeeper" and name in BLANK_IS_NONE and entry[name] == "":
                    entry[name] = 0
            fresh[m["home"], m["away"]].append(entry)
        saved.update(fresh)

    order = {(m["home"], m["away"]): m["kickoff"] for m in matches}
    rows = [r for key in sorted(saved, key=lambda k: (order.get(k) or now, k)) for r in
            sorted(saved[key], key=lambda r: (r["club"] != key[0], -int(r["started"]), -float(r["minutes"]), int(r["player"])))]
    data.write_rows(where / "appearances.csv", APPEARANCE_COLUMNS, rows)


def _tidy(text, decimals):
    text = (text or "").strip()
    if not text or text.lower() == "nan":
        return ""
    value = round(float(text), decimals)
    return int(value) if value == int(value) else value


def _refresh_squads(where, source, codes, get):
    """The current squads. Injury notes come from the newest gameweek that has begun."""
    newest = max((int(r["gameweek"]) for r in data.read_rows(where / "missing.csv")), default=1)
    notes = {whole(r["id"]): r for r in _snapshot(source, newest, "playerstats", get)}
    rows = []
    for r in data.read_table(get(source + "/players.csv")):
        player = whole(r["player_id"])
        note, club = notes.get(player), codes.get(whole(r["team_code"]))
        if note is None or club is None:
            continue
        chance = whole(note["chance_of_playing_next_round"])
        rows.append({
            "player": player, "name": r["web_name"], "full_name": ("%s %s" % (r["first_name"], r["second_name"])).strip(),
            "club": club, "position": r["position"], "status": note["status"], "chance": chance,
            "note": (note["news"] or "").strip(),
            "yellow_cards": whole(note["yellow_cards"]) or 0, "red_cards": whole(note["red_cards"]) or 0,
            "price": note.get("now_cost") or 0,  # in the fantasy game, a rough guide to which reserve comes first
        })
    if len(rows) < 200:
        raise data.SourceUnavailable("The squad list looks incomplete, with %d players." % len(rows))
    data.write_rows(where / "squads.csv", SQUAD_COLUMNS, sorted(rows, key=lambda r: (r["club"], r["player"])))
