"""Fixtures, results and players for every competition except the Premier League.

They come from open-matchday, which is rebuilt about once a day and needs no API key. It
is free for non-commercial sites that link back to it:
https://github.com/oladeeayo/open-matchday
"""

from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from itertools import permutations
from zoneinfo import ZoneInfo

from . import data
from .leagues import CHAMPIONS_LEAGUE, CUPS, LEAGUES, is_knockout, knockout_round

OPEN_MATCHDAY = "https://raw.githubusercontent.com/oladeeayo/open-matchday/master/data"

# The files use two clocks. Fixtures are always in UTC+1, but the results of league
# matches are in London time, which differs in winter.
FIXTURE_CLOCK = timezone(timedelta(hours=1))
RESULT_CLOCK = ZoneInfo("Europe/London")
UNDECIDED = {"", "23:00", "00:00", "01:00"}  # midnight stands for a kick-off that is not decided yet


def fetch_season(league, season, get=None):
    """Download every fixture and result of one competition for a season.

    Returns a dict with `matches` and `new_clubs`, which maps clubs that are missing
    from clubs.json to a short code, so that a promoted club never breaks the job.
    """
    names, new_clubs, matches = data.club_lookup(), {}, {}
    for kind in ("fixtures", "results"):  # results last, so that they replace the fixture
        for row in _read(league, season, kind, get):
            m = _match(row, league, season, kind, names)
            for club in (m["home"], m["away"]):
                if club not in names:
                    new_clubs[club] = "".join(c for c in club.upper() if "A" <= c <= "Z")[:3]
            matches[data.key(m)] = m
    if not matches:
        raise data.NotPublished("No %s fixtures for %s have been published yet." % (LEAGUES[league]["name"], season))

    saved = {data.key(m): m for m in data.load_matches(league) if m["season"] == season}
    for match_key, m in matches.items():
        old = saved.get(match_key)
        # If a result seems to move a kick-off by an hour, that is the clocks, not the match.
        if old and m["home_goals"] is not None and abs(m["kickoff"] - old["kickoff"]) <= timedelta(hours=1):
            m["kickoff"], m["undated"] = old["kickoff"], old["undated"]
    return {"matches": _once_a_day(list(matches.values()), new_clubs), "new_clubs": new_clubs}


def scores(league, season, get=None):
    """(home, away) -> the score, for checking another source."""
    names = data.club_lookup()
    return {(names.get(r["home"], r["home"]), names.get(r["away"], r["away"])): (int(r["ft_home"]), int(r["ft_away"]))
            for r in _read(league, season, "results", get)}


def fetch_appearances(league, season, matches, get=None):
    """Everyone who played in each finished match, one row for each player."""
    names = data.club_lookup()
    finished = {data.key(m): m for m in matches if m["home_goals"] is not None}
    sheets = {}
    for row in _read(league, season, "players", get):
        home, away = names.get(row["home"], row["home"]), names.get(row["away"], row["away"])
        m = finished.get(data.key({"league": league, "kickoff": _day(row), "home": home, "away": away}))
        if m is None or (_whole(row["minutes"]) or 0) < 1:
            continue
        club = home if row["side"] == "H" else away
        entry = {"gameweek": m["gameweek"], "home": home, "away": away, "club": club, "kickoff": m["kickoff"],
                 "player": int(row["player_id"]), "name": row["name"].strip(), "started": int(row["starter"] == "1"), "spot": row["position"], "about": 0}
        entry.update((ours, _whole(row[theirs])) for ours, theirs in STATS)
        sheets.setdefault((m["kickoff"], home, away, club), []).append(entry)

    for sheet in sheets.values():
        starters = [e for e in sheet if e["started"]]
        for e, spot in zip(starters, _spots([e["spot"] for e in starters])):
            e["spot"] = spot
        for e in sheet:
            if not e["started"]:
                e["spot"] = ""

    usual, rows = _usual_places(sheets.values()), []
    for (_, home, _, club), sheet in sorted(sheets.items(), key=lambda s: (s[0][:3], s[0][3] != s[0][1])):
        _mend_minutes(sheet, usual)
        rows += sorted(sheet, key=lambda e: (-e["started"], -e["minutes"], e["player"]))
    return rows


def fetch_goals(league, season, matches, get=None):
    """The half-time score and the minutes of the goals, one row for each finished match.

    The file of goals is not complete, but never has too many. Its running score only counts the goals
    that it lists, and shows which side scored, also for own goals and where the side is left blank.
    """
    names = data.club_lookup()
    def find(row):
        home, away = names.get(row["home"], row["home"]), names.get(row["away"], row["away"])
        return data.key({"league": league, "kickoff": _day(row), "home": home, "away": away})

    minutes, reached, odd = defaultdict(lambda: ([], [])), defaultdict(lambda: (0, 0)), set()
    try:
        for row in _read(league, season, "goals", get):
            match, score = find(row), (int(row["score_home"]), int(row["score_away"]))
            before, reached[match] = reached[match], score
            if score not in ((before[0] + 1, before[1]), (before[0], before[1] + 1)):
                odd.add(match)  # out of order or listed twice, so nobody can say who scored
            minutes[match][score[0] == before[0]].append(int(row["minute"]))
    except data.NotPublished:
        pass  # nobody has scored yet

    finished, rows = {data.key(m): m for m in matches if m["home_goals"] is not None}, {}
    for row in _read(league, season, "results", get):
        match, score = find(row), (int(row["ft_home"]), int(row["ft_away"]))
        m, half = finished.get(match), (_whole(row.get("ht_home")), _whole(row.get("ht_away")))
        if m is None or score != (m["home_goals"], m["away_goals"]):
            continue  # one of the two sources is wrong or behind
        if None in half or half[0] > score[0] or half[1] > score[1]:
            half = None, None
        if half[0] is None and match in rows:
            continue  # the same match under another spelling
        listed = minutes[match]
        if match in odd or len(listed[0]) > score[0] or len(listed[1]) > score[1]:
            listed = [], []
        rows[match] = {"kickoff": m["kickoff"], "home": m["home"], "away": m["away"], "half_home": half[0], "half_away": half[1],
                       "home_minutes": sorted(listed[0]), "away_minutes": sorted(listed[1])}
    return sorted(rows.values(), key=lambda row: (row["kickoff"], row["home"]))


def fetch_cup(cup, season, clubs, get=None):
    """The matches that `clubs` play in a competition without forecasts, one row for each club in it."""
    names, rows, get = data.club_lookup(), {}, get or data.download
    def read(kind):
        return data.read_table(get("%s/%s/%s_%s.csv" % (OPEN_MATCHDAY, CUPS[cup], kind, season[2:4] + season[5:])))

    for kind in ("fixtures", "results"):
        for row in read(kind):
            time_of_day = "12:00" if row["time"] in UNDECIDED else row["time"]
            kickoff = datetime.combine(_day(row), time.fromisoformat(time_of_day), FIXTURE_CLOCK).astimezone(timezone.utc)
            for side in ("home", "away"):
                club = names.get(row[side])
                if club in clubs:
                    rows[club, _day(row)] = {"kickoff": kickoff, "competition": cup, "club": club, "played": []}
    try:
        for row in read("players"):
            club = names.get(row["home" if row["side"] == "H" else "away"])
            if (club, _day(row)) in rows and (_whole(row["minutes"]) or 0) > 0:
                rows[club, _day(row)]["played"].append(int(row["player_id"]))
    except data.NotPublished:
        pass  # some cups have no team sheets, such as France's
    return list(rows.values())


# Our name for each number, and the source's.
STATS = [("minutes", "minutes"), ("goals", "goals"), ("assists", "assists"), ("shots", "shots"), ("on_target", "sot"),
         ("fouls", "fouls_committed"), ("fouled", "fouls_suffered"), ("yellow", "yellow"), ("red", "red"),
         ("own_goals", "own_goals"), ("saves", "saves"), ("conceded", "goals_conceded")]
BACK_LINE = {"LB", "CD-L", "CD", "CD-R", "RB"}
DEPTH = {"G": 0, "DM": 2, "F": 5}  # how far forward a place is. The others go by their first letters.


def _spots(codes):
    """Where each of the eleven starters played.

    The source fills in the places of a formation, and some codes mean different things in
    different ones. LM and RM are the wing-backs beside a back three, the two central
    midfielders in a 4-2-3-1, and wide midfielders in a 4-4-2.
    """
    there, change = set(codes), {"SW": "DM", "RCF": "CF-R"}
    if "RCF" in there:
        change["F"] = "CF-L"
    if len(there & BACK_LINE) <= 3:
        change.update({"LM": "LWB", "RM": "RWB"})
        if "CM-L" in there and len(there & {"CF-L", "CF-R", "F", "RCF"}) == 2:
            change["AM"] = "CM"  # the third midfielder of a 3-5-2
    elif "CM-L" not in there:
        change.update({"LM": "CM-L", "RM": "CM-R"})
    return [change.get(code, code) for code in codes]


def _mend_minutes(sheet, usual):
    """Correct the minutes of starters who were replaced.

    If such a player had a goal, an assist or a card, the source gives the minute of the first
    one instead of the minute he went off. The substitutes' minutes are right, so they show when
    someone left. On the 1,264 team sheets without a red card in the first half of 2026/27, a
    team's minutes added up to 990 in 25% before this and in 99% after it.

    When several players need it, each gets the substitute who plays most like him. Where that
    could be tested it was right two times out of three, so those minutes are marked as `about`.
    """
    off = [e for e in sheet if e["started"] and e["minutes"] < 90 and not e["red"]]
    on = [e for e in sheet if not e["started"]]
    for e in sorted(off, key=lambda e: bool(e["goals"] or e["assists"] or e["yellow"])):
        same = [sub for sub in on if abs(90 - sub["minutes"] - e["minutes"]) <= 1]
        if same:  # his minutes fit a substitution, so they are right
            on.remove(min(same, key=lambda sub: abs(90 - sub["minutes"] - e["minutes"])))
            off.remove(e)
    # A few substitutes come on so late that the player who left is listed with 90 minutes.
    on.sort(key=lambda sub: -sub["minutes"])
    while len(on) > len(off) and on[-1]["minutes"] <= 2:
        on.pop()
    if not off or len(on) != len(off):
        return

    def unlike(order):
        """How badly the players fit the substitutes. Nobody leaves before his own goal or card."""
        total = 0
        for e, sub in zip(off, order):
            place, his = _place(e["spot"]), usual.get(sub["player"])
            total += 1.2 if his is None else abs(place[0] - his[0]) + 0.3 * abs(place[1] - his[1])
            total += 100 * (90 - sub["minutes"] < e["minutes"])
        return total
    for e, sub in zip(off, min(permutations(on), key=unlike)):
        e["minutes"] = 90 - sub["minutes"]
        e["about"] = int(len({other["minutes"] for other in on}) > 1)


def _place(spot):
    """A place in the team as two numbers: how far forward, and how far to the left or right."""
    depth = DEPTH.get(spot, 1 if spot in BACK_LINE else 4 if spot.startswith("AM") else 5 if "F" in spot else 3)
    return depth, -1 if spot.startswith("L") or spot.endswith("-L") else 1 if spot.startswith("R") or spot.endswith("-R") else 0


def _usual_places(sheets):
    """player -> the average of the places where he has started."""
    places = defaultdict(list)
    for sheet in sheets:
        for e in sheet:
            if e["started"]:
                places[e["player"]].append(_place(e["spot"]))
    return {player: tuple(sum(numbers) / len(numbers) for numbers in zip(*his)) for player, his in places.items()}


def _day(row):
    return datetime.fromisoformat(row["date"]).date()


def _whole(text):
    return int(float(text)) if text and text.strip() else None


def _read(league, season, kind, get):
    url = "%s/%s/%s_%s.csv" % (OPEN_MATCHDAY, LEAGUES[league]["folder"], kind, season[2:4] + season[5:])
    return data.read_table((get or data.download)(url))


def _match(row, league, season, kind, names):
    day = datetime.fromisoformat(row["date"]).date()
    undated = kind == "fixtures" and row["time"] in UNDECIDED
    if undated:
        kickoff = datetime.combine(day, time(12), timezone.utc)
    else:
        clock = RESULT_CLOCK if kind == "results" and league != CHAMPIONS_LEAGUE else FIXTURE_CLOCK
        kickoff = datetime.combine(day, time.fromisoformat(row["time"] or "15:00"), clock).astimezone(timezone.utc)
    played = kind == "results"
    return {
        "league": league,
        "season": season,
        "gameweek": knockout_round(kickoff) if is_knockout(league, kickoff) else int(row["gw"]),
        "kickoff": kickoff,
        "undated": undated,
        "home": names.get(row["home"], row["home"]),
        "away": names.get(row["away"], row["away"]),
        "home_goals": int(row["ft_home"]) if played else None,
        "away_goals": int(row["ft_away"]) if played else None,
        "home_xg": None,
        "away_xg": None,
    }


def _once_a_day(matches, new_clubs):
    """Leave out a match if one of its clubs already plays that day. It is the same match
    listed twice, with a club spelled in a way that clubs.json does not know."""
    kept, busy = [], set()
    for m in sorted(matches, key=lambda m: (m["home"] in new_clubs or m["away"] in new_clubs, m["kickoff"])):
        today = {(club, m["kickoff"].date()) for club in (m["home"], m["away"])}
        if not m["undated"]:
            if today & busy:
                print("::warning::Left out %s v %s on %s, because one of them already plays that day. If a club "
                      "is spelled two ways, add the spelling to its aliases in predictor/clubs.json."
                      % (m["home"], m["away"], m["kickoff"].date()))
                continue
            busy |= today
        kept.append(m)
    return kept
