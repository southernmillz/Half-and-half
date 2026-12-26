"""An independent check of what the site shows.

It goes back to the saved files and to the source's own downloads, does the sums again and compares
the answers with the pages. It shares no code with the predictor on purpose: a mistake in there would
otherwise be made here too. Only the list of club names is the same.

    python tools/audit.py             everything
    python tools/audit.py --offline   without team news, which needs downloads

It prints what it checked and every problem it found, and fails if there is one.
"""

import csv
import io
import json
import math
import sys
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site" / "data"
SOURCE = "https://raw.githubusercontent.com/oladeeayo/open-matchday/master/data/%s/%s_%s.csv"
EUROPE, ENGLAND = "champions-league", "premier-league"
FOLDERS = {"la-liga": "ESP_1_la-liga", "bundesliga": "GER_1_bundesliga", "serie-a": "ITA_1_serie-a",
           "ligue-1": "FRA_1_ligue-1", EUROPE: "UEFA_1_champions-league"}
CUPS = ["UEFA_1_europa-league", "UEFA_1_conference-league", "ESP_CUP_copa-del-rey", "GER_CUP_dfb-pokal",
        "ITA_CUP_coppa-italia", "ITA_CUP_supercoppa", "FRA_CUP_coupe-de-france"]
PICKS = {  # what each kind of tip says about a score
    "home": lambda h, a: h > a, "away": lambda h, a: a > h,
    "home_or_draw": lambda h, a: h >= a, "away_or_draw": lambda h, a: a >= h,
    "over_1": lambda h, a: h + a > 1, "over_2": lambda h, a: h + a > 2,
    "under_2": lambda h, a: h + a < 3, "under_3": lambda h, a: h + a < 4,
    "both_score": lambda h, a: h > 0 and a > 0, "not_both": lambda h, a: h == 0 or a == 0,
    "home_scores": lambda h, a: h > 0, "away_scores": lambda h, a: a > 0,
}

SINGLES = {  # the picks that each kind of single prediction chooses from
    "win": {"home": PICKS["home"], "away": PICKS["away"]}, "draw": {"draw": lambda h, a: h == a},
    "over_1": {"over_1": PICKS["over_1"], "under_1": lambda h, a: h + a < 2}, "over_2": {"over_2": PICKS["over_2"], "under_2": PICKS["under_2"]},
    "both_score": {"both_score": PICKS["both_score"], "not_both": PICKS["not_both"]},
    "score": {"%d-%d" % (h, a): lambda x, y, h=h, a=a: (x, y) == (h, a) for h in range(8) for a in range(8)},
}

checked, problems = Counter(), []


def need(true, what, *details):
    checked[what] += 1
    if not true:
        problems.append("%s: %s" % (what, " ".join(map(str, details))))


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def page(name):
    return json.loads((SITE / name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- forecasts

def match_key(league, row):
    """Two clubs can meet twice at the same ground in the Champions League, before and after New Year."""
    return league, row["home"], row["away"], league == EUROPE and "02" <= row["kickoff"][5:7] <= "06"


def score_grid(forecast, most=25):
    """The chance of every score, from the stored expected goals."""
    home, away, rho = (float(forecast[name]) for name in ("home_goals", "away_goals", "rho"))
    low_scores = {(0, 0): 1 - home * away * rho, (0, 1): 1 + home * rho, (1, 0): 1 + away * rho, (1, 1): 1 - rho}
    poisson = lambda goals, mean: math.exp(-mean) * mean ** goals / math.factorial(goals)
    grid = {(h, a): poisson(h, home) * poisson(a, away) * low_scores.get((h, a), 1) for h in range(most) for a in range(most)}
    total = sum(grid.values())
    return {score: chance / total for score, chance in grid.items()}


def chance_of(grid, *tests):
    return sum(chance for score, chance in grid.items() if all(test(*score) for test in tests))


def load_season(pages):
    matches, forecasts = {}, {}
    for league, shown in pages.items():
        for row in read(ROOT / "data" / "matches" / league / (shown["season"] + ".csv")):
            matches[match_key(league, row)] = row
    for row in read(ROOT / "data" / "ledger.csv"):
        if row["league"] in pages and row["season"] == pages[row["league"]]["season"]:
            forecasts[match_key(row["league"], row)] = row
    return matches, forecasts


def check_forecasts(pages, matches, forecasts):
    for key, row in matches.items():
        need(key in forecasts, "every match has a forecast", *key)
    for key, f in forecasts.items():
        grid = score_grid(f)
        for pick, column in (("home", "home_win"), ("away", "away_win")):
            need(abs(chance_of(grid, PICKS[pick]) - float(f[column])) < 0.002, "win chances fit the expected goals", *key)
    for league, shown in pages.items():
        won = played = 0
        for m in shown["matches"]:
            f = forecasts[match_key(league, m)]
            chances = [float(f[name]) for name in ("home_win", "draw", "away_win")]
            need(m["p"] == chances, "the page shows the stored forecast", league, m["home"], m["away"])
            score = matches[match_key(league, m)]
            need(m["score"] == ([int(score["home_goals"]), int(score["away_goals"])] if score["home_goals"] else None), "the page shows the stored score", league, m["home"], m["away"])
            if m["score"]:
                home, away = m["score"]
                played += 1
                won += chances.index(max(chances)) == (0 if home > away else 1 if home == away else 2)
        record = shown["record"]["season"]
        need((won, played) == (record["favourite_won"], record["matches"]), "the record of favourites", league, won, played)


def check_meetings(pages):
    """Every earlier result between two clubs is there, with the right score, and nothing else."""
    true = defaultdict(set)
    for path in (ROOT / "data" / "matches").glob("*/*.csv"):
        for row in read(path):
            if row["home_goals"]:
                true[frozenset((row["home"], row["away"]))].add((row["kickoff"][:10], row["home"], int(row["home_goals"]), int(row["away_goals"]), path.parent.name))
    names = {shown["name"]: league for league, shown in pages.items()}
    for league, shown in pages.items():
        need(shown.get("meetings"), "past meetings are there", league)
        listed = {frozenset(names.split("|")): (names.split("|"), rows) for names, rows in (shown.get("meetings") or {"pairs": {}})["pairs"].items()}
        for pair in {frozenset((m["home"], m["away"])) for m in shown["matches"]}:
            clubs, rows = listed.get(pair, ([], []))
            found = [(day, clubs[at], home, away, names[other[0]] if other else league) for day, at, home, away, *other in rows]
            need(len(found) == len(set(found)) and set(found) == true[pair], "past meetings", league, *pair)
            need(found == sorted(found, key=lambda one: one[0], reverse=True), "past meetings are newest first", league, *pair)


# ---------------------------------------------------------------- tips

KINDS_OF_PICK = {"home": 0, "away": 0, "over_1": 1, "under_3": 1, "over_2": 2, "under_2": 2, "both_score": 2, "not_both": 2,
                 "home_or_draw": 3, "away_or_draw": 3, "home_scores": 4, "away_scores": 4}


def check_featured(tips):
    """The three featured combinations: three a day, different matches, mixed picks and more than one competition."""
    for part in ("recorded", "practice"):
        for day in tips[part]:
            n, playing = len(day["matches"]), {m["league"] for m in day["matches"]}
            if part == "practice":
                need(len(day["featured"]) == (3 if n > 1 else 0), "three featured combinations a day", day["day"])
                size = n if n < 5 else min(10, max(5, n // 2))
                need(all(len(one["picks"]) == size for one in day["featured"]), "featured combinations grow with the day", day["day"], n)
            every = [(match_key(p["league"], p), p["pick"]) for one in day["featured"] for p in one["picks"]]
            need(len(every) == len(set(every)), "no pick is in two featured combinations", day["day"])
            for one in day["featured"]:
                picks = one["picks"]
                need(len({match_key(p["league"], p) for p in picks}) == len(picks) >= 2, "featured picks are from different matches", day["day"])
                need(len({KINDS_OF_PICK[p["pick"]] for p in picks}) >= min(4, len(picks)) - (len(picks) < 5), "featured picks are mixed", day["day"], one["kind"])
                need(part == "recorded" or len(playing) == 1 or len({p["league"] for p in picks}) > 1, "featured picks are from several competitions", day["day"], one["kind"])


def check_tips(tips, matches, forecasts, listed="combinations"):
    path = ROOT / "data" / (listed + ".csv")
    saved = read(path) if path.exists() else []
    moved = []
    for part in ("recorded", "practice"):
        for day in tips[part]:
            for combination in day[listed]:
                name, by_match, states = "%s %s" % (day["day"], combination["kind"]), defaultdict(list), []
                for pick in combination["picks"]:
                    key, test = match_key(pick["league"], pick), PICKS[pick["pick"]]
                    m = matches.get(key)
                    if m is None or abs(moment(m["kickoff"]) - moment(pick["kickoff"])) > timedelta(hours=36):
                        true = "void"
                    elif m["home_goals"]:
                        true = "right" if test(int(m["home_goals"]), int(m["away_goals"])) else "wrong"
                    else:
                        true = "waiting"
                    late = true == "waiting" and pick["status"] == "void"  # no score long after the match
                    need(pick["status"] == true or late, "picks are marked correctly", name, pick["home"], pick["away"], pick["pick"], pick["status"], true)
                    states.append(pick["status"])
                    if key in forecasts:
                        by_match[key].append(test)
                        gap = abs(chance_of(score_grid(forecasts[key]), test) - pick["chance"])
                        if part == "practice":
                            need(gap < 0.002, "chances of picks", name, pick["home"], pick["pick"])
                        elif gap > 0.002:
                            moved.append("%s %s" % (pick["home"], pick["pick"]))
                true = "lost" if "wrong" in states else "waiting" if "waiting" in states else "won" if "right" in states else "void"
                need(combination["status"] == true, "combinations are marked correctly", name, combination["status"], true)
                if part == "practice":
                    chance = math.prod(chance_of(score_grid(forecasts[key]), *tests) for key, tests in by_match.items())
                    need(abs(chance - combination["chance"]) < 0.002, "chances of combinations", name)
    shown = {(day["day"], c["kind"]): c for day in tips["recorded"] for c in day[listed]}
    need(set(shown) == {(row["day"], row["kind"]) for row in saved}, "the page shows every recorded combination")
    for row in saved:
        first = min(pick["kickoff"] for (day, _), c in shown.items() if day == row["day"] for pick in c["picks"])
        need(row["made_at"] < first, "tips were fixed before the first kick-off", row["day"], row["kind"])
    if moved:
        print("Forecasts that moved after the tips were fixed. That is normal, and the tips keep the old figure: %s." % ", ".join(sorted(set(moved))))


def check_singles(tips, matches, forecasts):
    """Every match of the day has one prediction of each kind: the likeliest, with the stored forecast's chance."""
    for part in ("recorded", "practice"):
        right, settled = Counter(), Counter()
        for day in tips[part]:
            for m in day["matches"]:
                key = match_key(m["league"], m)
                row, grid = matches[key], score_grid(forecasts[key])
                score = [int(row["home_goals"]), int(row["away_goals"])] if row["home_goals"] else None
                need(m["score"] == score, "scores beside single predictions", day["day"], m["home"])
                need(set(m["singles"]) == set(SINGLES), "one single prediction of each kind", day["day"], m["home"])
                for kind, (pick, said, status) in m["singles"].items():
                    chances = {name: chance_of(grid, test) for name, test in SINGLES[kind].items()}
                    need(chances[pick] > max(chances.values()) - 0.002, "single predictions pick the likeliest", day["day"], m["home"], kind, pick)
                    need(abs(chances[pick] - said) < 0.002, "chances of single predictions", day["day"], m["home"], kind)
                    if score:
                        need(status == ("right" if SINGLES[kind][pick](*score) else "wrong"), "single predictions are marked correctly", day["day"], m["home"], kind)
                        settled[kind] += 1
                        right[kind] += status == "right"
                    else:
                        need(status in ("waiting", "void"), "single predictions are marked correctly", day["day"], m["home"], kind)
        for kind, record in tips["singles_record"].items() if part == "recorded" else ():
            need((record["right"], record["settled"]) == (right[kind], settled[kind]), "the record of single predictions", kind)
    shown = [match_key(m["league"], m) for part in ("recorded", "practice") for day in tips[part] for m in day["matches"]]
    need(len(shown) == len(set(shown)), "no match is shown twice")
    days = {day["day"] for part in ("recorded", "practice") for day in tips[part]}  # a day the job missed has nothing
    on_show = lambda m: "T" in m["kickoff"] and moment(m["kickoff"]).astimezone(ZoneInfo("Europe/London")).date().isoformat() in days
    missing = [key for key, m in matches.items() if m["home_goals"] and on_show(m) and key not in set(shown) and forecasts[key]["kind"] == "live"]
    need(not missing, "every match played has single predictions", missing[:3])


def moment(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00") if "T" in text else text + "T12:00+00:00")


# ---------------------------------------------------------------- when clubs score

def check_scoring(pages, matches):
    """Every club's goals by half and by ten minutes, from the source's own lists."""
    names = {spelling: club for clubs in json.loads((ROOT / "predictor" / "clubs.json").read_text(encoding="utf-8")).values()
             for club, about in clubs.items() for spelling in [club, *about["aliases"]]}
    folders = dict(FOLDERS, **{ENGLAND: "ENG_1_premier-league"})
    wanted = [(league, kind) for league in pages for kind in ("results", "goals")]
    with ThreadPoolExecutor(8) as pool:
        raw = dict(zip(wanted, pool.map(lambda w: download(folders[w[0]], w[1], pages[w[0]]["season"]), wanted)))
    for league, shown in pages.items():
        halftime, minutes, before = {}, defaultdict(list), {}
        for row in raw[league, "results"]:
            if row["ht_home"]:
                halftime[names[row["home"]], names[row["away"]], row["date"]] = int(row["ht_home"]), int(row["ht_away"])
        for row in raw[league, "goals"]:
            home, away = names[row["home"]], names[row["away"]]
            old = before.get((home, away, row["date"]), 0)
            before[home, away, row["date"]] = int(row["score_home"])
            minutes[home, away, row["date"], home if int(row["score_home"]) > old else away].append(int(row["minute"]))
        true = {club: [0, [0, 0], [0] * 10] for club in shown["clubs"]}
        for (competition, home, away, _), row in matches.items():
            if competition != league or not row["home_goals"]:
                continue
            for club, goals, side in ((home, int(row["home_goals"]), 0), (away, int(row["away_goals"]), 1)):
                known, half = minutes[home, away, row["kickoff"][:10], club], halftime.get((home, away, row["kickoff"][:10]))
                first = half[side] if half else len([n for n in known if n < 46])
                true[club][0] += goals
                true[club][1][0] += first
                true[club][1][1] += (goals if half else len(known)) - first
                for n in known:
                    true[club][2][next((i for i in range(9) if n <= 10 * (i + 1)), 9)] += 1
        for club, about in shown["clubs"].items():
            found = about.get("scoring")
            need(found is None and not true[club][0] or found and [found["goals"], found["halves"], found["bands"]] == true[club], "when a club scores", league, club, found, true[club])
            need(not found or sum(found["bands"]) <= found["goals"], "no more minutes than goals", league, club)


# ---------------------------------------------------------------- team news

def download(folder, kind, season):
    try:
        with urllib.request.urlopen(SOURCE % (folder, kind, season[2:4] + season[5:]), timeout=60) as answer:
            return list(csv.DictReader(io.StringIO(answer.read().decode("utf-8-sig"))))
    except urllib.error.HTTPError:
        return []  # France's cup has no team sheets, and some files only appear once a competition starts


def check_team_news(pages):
    names = {spelling: club for clubs in json.loads((ROOT / "predictor" / "clubs.json").read_text(encoding="utf-8")).values()
             for club, about in clubs.items() for spelling in [club, *about["aliases"]]}
    wanted = [(folder, kind, pages[league]["season"]) for league, folder in FOLDERS.items() for kind in ("results", "fixtures", "players")]
    wanted += [(folder, kind, max(p["season"] for p in pages.values())) for folder in CUPS for kind in ("results", "fixtures", "players")]
    with ThreadPoolExecutor(8) as pool:
        raw = dict(zip(((folder, kind) for folder, kind, _ in wanted), pool.map(lambda w: download(*w), wanted)))

    sheets, days, home = defaultdict(lambda: defaultdict(dict)), defaultdict(set), {}
    for folder in [*FOLDERS.values(), *CUPS]:
        for row in raw[folder, "players"]:
            club = row["home"] if row["side"] == "H" else row["away"]
            if row["minutes"] and int(float(row["minutes"])) > 0:
                sheets[names.get(club, club)][date.fromisoformat(row["date"]), folder][int(row["player_id"])] = row
        for row in raw[folder, "results"] + raw[folder, "fixtures"]:
            for club in (row["home"], row["away"]):
                days[names.get(club, club)].add(date.fromisoformat(row["date"]))
                if folder in FOLDERS.values() and folder != FOLDERS[EUROPE]:
                    home[names.get(club, club)] = folder

    for league, folder in FOLDERS.items():
        shown = pages[league]
        if not raw[folder, "players"]:
            continue
        need("team_news" in shown, "team news is there", league)
        for club, about in shown["clubs"].items():
            check_club(league, folder, shown, club, about, sheets[club], days[club], home.get(club, folder))
        for m in shown["matches"]:
            day = date.fromisoformat(m["kickoff"][:10])
            for club, rest in zip((m["home"], m["away"]), m["rest"]):
                if rest is not None and club in home and (m["score"] or day < date.today() + timedelta(days=14)):
                    before = max(d for d in days[club] if d < day)
                    need((day - before).days == rest, "days of rest", league, club, m["kickoff"], rest, before)


def check_club(league, folder, shown, club, about, sheets, days, home):
    file = page("clubs/%s/%s.json" % (league, about["page"]))
    people = {p["id"]: p for p in file["players"]}
    own = sorted(day for day, competition in sheets if competition == folder)
    counted = sorted(day for day, competition in sheets if competition == home)

    # Every number in the match log.
    need(len(file["matches"]) == len(own), "matches in the log", league, club)
    same = {"goals": "goals", "assists": "assists", "shots": "shots", "on_target": "sot", "fouls": "fouls_committed", "yellow": "yellow", "red": "red", "saves": "saves", "started": "starter"}
    for player, rows in file["log"].items():
        true = [sheets[day, folder][int(player)] for day in own if int(player) in sheets[day, folder]]
        need(len(rows) == len(true), "appearances of a player", league, club, player)
        for row, source in zip(rows, true):
            did = dict(zip(file["stats"], row))
            need(all((did[ours] or 0) == int(source[theirs] or 0) for ours, theirs in same.items()), "a player's numbers in a match", league, club, source["name"], source["date"])
    for i in range(len(file["matches"])):
        need(sum(row[1] for rows in file["log"].values() for row in rows if row[0] == i) == 11, "eleven starters", league, club, file["matches"][i])

    upcoming = [m for m in shown["matches"] if about["next"] == [m["home"], m["away"]] and not m["score"]]
    today = datetime.now(timezone.utc).date()
    day = date.fromisoformat(upcoming[0]["kickoff"][:10]) if upcoming else today + timedelta(days=1)
    if not about["injuries"]:
        for p in people.values():
            if p["status"] != "left":
                check_absence(league, folder, club, p, sheets, days, own, counted, home, day)

    eleven = [people[player] for player in file["lineup"]]
    if upcoming and len(own) >= 3:
        need(len(set(file["lineup"])) == 11 and sum(p["position"] == "Goalkeeper" for p in eleven) == 1
             and all(p["status"] in "ad" for p in eleven), "a sound likely eleven", league, club)


def check_absence(league, folder, club, p, sheets, days, own, counted, home, day):
    """The reason given for one player, or the lack of one."""
    player, note = p["id"], p["note"]
    seen = [d for (d, _), sheet in sheets.items() if player in sheet and d < day]
    last = max(seen, default=None)
    card = lambda colour, competition: sum(sheet[player][colour] == "1" for (_, c), sheet in sheets.items() if c == competition and player in sheet)
    if note.startswith("Missed the last"):
        words = note.split()
        number = int(words[3]) if words[3].isdigit() else 1
        need(sum(last < d < day for d in counted) == number, "matches missed", league, club, p["name"], note, last)
    elif note.startswith("Banned after a red card"):
        final = max(d for d in own if d < day)
        need(sheets[final, folder].get(player, {}).get("red") == "1", "a red card in the last match", league, club, p["name"])
        if league == "ligue-1":
            need(not any(final < d < day for d in days), "no cup match since the red card", club, p["name"])
    elif note.startswith("Due a ban"):
        yellows = sum(sheet[player]["yellow"] == "1" != sheet[player]["red"] for (_, c), sheet in sheets.items() if c == folder and player in sheet)
        need(yellows in ((4, 6, 8) if league == EUROPE else (5, 10, 14, 15, 17, 19)), "yellow cards behind a ban", league, club, p["name"], yellows)
    elif note.startswith("Sent off"):
        need(any(d == last and sheet.get(player, {}).get("red") == "1" for (d, _), sheet in sheets.items()), "sent off in his last match", league, club, p["name"])
    elif p["status"] != "a":
        need(False, "a reason nobody knows", league, club, p["name"], note)
    else:
        # Nobody may be forgotten: someone who started six in a row and then vanished should be listed.
        mine = [d for d in own if d < day and player in sheets[d, folder]]
        if len(mine) >= 6 and own.index(mine[-1]) - own.index(mine[-6]) == 5 and all(sheets[d, folder][player]["starter"] == "1" for d in mine[-6:]):
            gone = [d for d in counted if last < d < day]
            served = len(gone) == 1 and (sheets.get((mine[-1], home), {}).get(player, {}).get("red") == "1" or card("yellow", home) % 5 == 0)
            need(not gone or served, "nobody is forgotten", league, club, p["name"], len(gone))


def main():
    pages = {path.stem: page(path.name) for path in SITE.glob("*.json") if path.stem != "tips"}
    matches, forecasts = load_season(pages)
    check_forecasts(pages, matches, forecasts)
    check_meetings(pages)
    check_tips(page("tips.json"), matches, forecasts)
    check_tips(page("tips.json"), matches, forecasts, "featured")
    check_featured(page("tips.json"))
    check_singles(page("tips.json"), matches, forecasts)
    if "--offline" not in sys.argv:
        check_scoring(pages, matches)
        check_team_news(pages)
    for what, count in checked.items():
        print("%6d  %s" % (count, what))
    print("%d problems%s" % (len(problems), ":" if problems else ". Everything agrees."))
    for problem in problems[:40]:
        print("  " + problem)
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
