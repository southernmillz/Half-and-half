"""Tips: several combinations for each match day, fixed in advance and marked afterwards.

A combination wins only if every pick in it is right. All of them are made from the
forecasts for every competition together, by the recipes below.

They are stored in data/combinations.csv, one row for each pick. Once a match
day has been written there it is never changed, so nothing can be tidied up
after the results. Whether each one won is worked out from the scores.

The three featured combinations are made and marked the same way, but are stored in a
file of their own, data/featured.csv. Each of their picks pairs the main forecast for a
match with a safer tip that follows from it, and the safer tip is what counts.

The singles are simpler: one prediction of each kind for every match of the day,
straight from the forecasts. They need no file of their own, because the forecasts
in data/ledger.csv freeze at kick-off, and because no match is ever left out.
"""

import csv
import json
import math
from collections import defaultdict
from datetime import timedelta
from itertools import combinations, product
from zoneinfo import ZoneInfo

import numpy as np

from . import data, model
from .leagues import LEAGUES

COMBINATIONS = data.ROOT / "data" / "combinations.csv"
FEATURED = data.ROOT / "data" / "featured.csv"
SITE_TIPS = data.ROOT / "site" / "data" / "tips.json"
COLUMNS = ["day", "kind", "chance", "made_at", "league", "home", "away", "kickoff", "pick", "pick_chance"]
FEATURED_COLUMNS = COLUMNS + ["main", "main_chance"]

UK = ZoneInfo("Europe/London")  # a match day is a date in England
DAYS_AHEAD = 3                  # how early a match day's combinations are fixed
MOVED = timedelta(hours=36)     # a match moved or late by more than this no longer counts

# Every pick: its group, and the scores that make it right. A combination never
# takes two picks from one group in the same match, because they would overlap.
HOME, AWAY = np.indices((model.MAX_GOALS + 1, model.MAX_GOALS + 1))
PICKS = {
    "home": ("result", HOME > AWAY),
    "away": ("result", AWAY > HOME),
    "home_or_draw": ("result", HOME >= AWAY),
    "away_or_draw": ("result", AWAY >= HOME),
    "over_1": ("goals", HOME + AWAY > 1),
    "over_2": ("goals", HOME + AWAY > 2),
    "under_2": ("goals", HOME + AWAY < 3),
    "under_3": ("goals", HOME + AWAY < 4),
    "both_score": ("scorers", (HOME > 0) & (AWAY > 0)),
    "not_both": ("scorers", (HOME == 0) | (AWAY == 0)),
    "home_scores": ("scorers", HOME > 0),
    "away_scores": ("scorers", AWAY > 0),
}
WINNERS = ("home", "away")
DOUBLE_CHANCE = ("home_or_draw", "away_or_draw")
OPPOSITES = [("home", "away"), ("over_2", "under_2"), ("both_score", "not_both")]
# The singles: for each kind, the picks to choose the likelier one from. The correct
# score is chosen from every score instead.
SINGLES = {
    "win": WINNERS,
    "over_1": ("over_1", "under_1"),
    "over_2": ("over_2", "under_2"),
    "both_score": ("both_score", "not_both"),
    "draw": ("draw",),
    "score": None,
}
SINGLE_PICKS = {name: scores for name, (_, scores) in PICKS.items()} | {"under_1": HOME + AWAY < 2, "draw": HOME == AWAY}
TOO_EASY = 0.85    # a cautious pick likelier than this says next to nothing
LONG_SHOT = 0.08   # a long shot takes more favourites until its chance is this low...
MOST_PICKS = 7     # ...or it has this many
FEATURED_KINDS = ("featured_1", "featured_2", "featured_3")
NO_LONG_SHOT = 0.2 # on a quiet day even that can be too likely, and then there is none


# ---------------------------------------------------------------- making them

def make_day(forecasts):
    """The combinations for one match day.

    `forecasts` is a list of dicts with league, home, away, kickoff and grid, where
    grid holds the chance of every score. Returns a list of {kind, chance, picks}.
    """
    forecasts = sorted(forecasts, key=lambda f: (f["kickoff"], f["home"]))
    n, options, made, used = len(forecasts), [], [], set()
    for i, f in enumerate(forecasts):
        chance = {name: float(f["grid"][scores].sum()) for name, (_, scores) in PICKS.items()}
        # Never tip the less likely side. Picks other than winners must be more likely than not.
        unlikely = {min(pair, key=lambda name: chance[name]) for pair in OPPOSITES}
        options += [(i, name, p) for name, p in chance.items()
                    if name not in unlikely and (p > 0.5 or name in WINNERS)]

    def add(kind, chosen):
        if chosen:
            made.append({"kind": kind, "chance": _chance(forecasts, chosen), "picks": [
                dict({k: forecasts[i][k] for k in ("league", "home", "away", "kickoff")}, pick=name, chance=p)
                for i, name, p in sorted(chosen)]})
            used.update((i, name) for i, name, _ in chosen)

    def of(*names, easy=1.0):
        return [o for o in options if o[1] in names and o[2] <= easy]

    # One pick from each list, each from its own match while there are enough matches.
    safe = of(*DOUBLE_CHANCE, "over_1", "under_3", "home_scores", "away_scores", easy=TOO_EASY)
    winners, goals = of(*WINNERS), of("over_2", "under_2", "both_score", "not_both")
    lines = of("over_1", "over_2", "under_2", "under_3", easy=TOO_EASY)
    scorers = of("both_score", "home_scores", "away_scores", easy=TOO_EASY)

    add("steady", _best(forecasts, [safe] * 2, used))
    if n >= 2:
        add("winners", _best(forecasts, [winners] * 2, used))
    add("goals", _best(forecasts, [goals] * (3 if n >= 3 else 2), used))
    add("mixed", _best(forecasts, [winners, lines, scorers, of(*DOUBLE_CHANCE, easy=TOO_EASY)][:min(4, max(2, n))], used))
    if n >= 3:
        favourites = _likeliest(forecasts, [winners] * min(MOST_PICKS, n))
        chances = np.cumprod([p for _, _, p in favourites])
        enough = min(n, max(3, int((chances > LONG_SHOT).sum()) + 1), MOST_PICKS)
        if chances[enough - 1] <= NO_LONG_SHOT:
            add("long", favourites[:enough])
    return made


def _chance(forecasts, chosen):
    """The chance that every pick is right. Picks from one match are not independent,
    so those are counted together from the scores that satisfy all of them."""
    by_match = defaultdict(lambda: np.ones_like(HOME, dtype=bool))
    for i, name, _ in chosen:
        by_match[i] = by_match[i] & PICKS[name][1]
    return float(np.prod([forecasts[i]["grid"][mask].sum() for i, mask in by_match.items()]))


def _best(forecasts, lists, used):
    """The likeliest combination with one pick from each list.

    Picks already used that day are left out, unless there is no other way.
    """
    fresh = [[o for o in some if (o[0], o[1]) not in used] for some in lists]
    return _likeliest(forecasts, fresh) or _likeliest(forecasts, lists)


def _likeliest(forecasts, lists):
    apart = len(forecasts) >= len(lists)
    if lists.count(lists[0]) == len(lists) and apart:
        # The same list every time: simply the best pick from each of the best matches.
        best = {}
        for o in sorted(lists[0], key=lambda o: o[2]):
            best[o[0]] = o
        chosen = sorted(best.values(), key=lambda o: -o[2])[:len(lists)]
        return chosen if len(chosen) == len(lists) else None
    # The best few of each list are enough, since each pick needs a different match.
    lists = [sorted(some, key=lambda o: -o[2])[:8] for some in lists]
    if apart:
        candidates = [c for c in product(*lists) if len({o[0] for o in c}) == len(c)]
        return max(candidates, key=lambda c: math.prod(p for _, _, p in c), default=None)
    return max(filter(_sensible, product(*lists)), key=lambda c: _chance(forecasts, c), default=None)


def _sensible(chosen):
    """No two picks from the same group in the same match."""
    groups = [(i, PICKS[name][0]) for i, name, _ in chosen]
    return len(set(groups)) == len(groups)


def make_featured(forecasts):
    """The three featured combinations for one match day, the safest first.

    Each has two to four picks from different matches and of different kinds. No match is
    in two of them on a day with six or more, so one surprise can't spoil them all. None is
    the same as one of the other combinations. A day with a single match has none.
    """
    forecasts = sorted(forecasts, key=lambda f: (f["kickoff"], f["home"]))
    n, pairs = len(forecasts), []
    for i, f in enumerate(forecasts):
        chance = {name: float(f["grid"][scores].sum()) for name, (_, scores) in PICKS.items()}
        pairs += [(i, tip, chance[tip], main, chance[main]) for main, tip in _safer(chance)]
    if n < 2:
        return []
    size = min(4, max(2, n // 3))
    made, matches, picks = [], set(), set()
    place = {(f["league"], f["home"], f["away"], f["kickoff"]): i for i, f in enumerate(forecasts)}
    taken = [{(place[p["league"], p["home"], p["away"], p["kickoff"]], p["pick"]) for p in one["picks"]} for one in make_day(forecasts)]
    for kind in FEATURED_KINDS:
        # The first way that works. Matches not used yet come before everything else.
        for some in ([o for o in pairs if o[0] not in matches], [o for o in pairs if (o[0], o[1]) not in picks], pairs):
            sensible = [o for o in some if o[2] <= TOO_EASY]
            chosen = (_varied(sensible, size, taken) or _varied(some, size, taken)
                      or _varied(sensible, size, taken, alike=size) or _varied(some, size, taken, alike=size))
            if chosen:
                break
        if not chosen:
            break
        taken.append({(o[0], o[1]) for o in chosen})
        matches.update(o[0] for o in chosen)
        picks.update((o[0], o[1]) for o in chosen)
        made.append({"kind": kind, "chance": math.prod(o[2] for o in chosen), "picks": [
            dict({k: forecasts[i][k] for k in ("league", "home", "away", "kickoff")}, pick=tip, chance=p, main=main, main_chance=q)
            for i, tip, p, main, q in sorted(chosen)]})
    return _safest_first(made)


def _safer(chance):
    """The main forecasts for a match, each with the safer tip that must be right whenever it is."""
    yield ("home", "home_or_draw") if chance["home"] >= chance["away"] else ("away", "away_or_draw")
    yield ("over_2", "over_1") if chance["over_2"] >= chance["under_2"] else ("under_2", "under_3")
    if chance["both_score"] > 0.5:
        yield "both_score", max(("home_scores", "away_scores"), key=chance.get)


def _varied(pairs, size, taken, alike=None):
    """The likeliest choice of `size` picks from different matches, with no more than `alike` of a kind."""
    alike, groups = alike or math.ceil(size / 3), defaultdict(list)
    for o in sorted(pairs, key=lambda o: -o[2]):
        groups[PICKS[o[1]][0]].append(o)
    # The best few of each kind are enough, since every pick needs a different match.
    few = [o for some in groups.values() for o in some[:6]]
    choices = [c for c in combinations(few, size) if len({o[0] for o in c}) == size and {(o[0], o[1]) for o in c} not in taken
               and max(sum(PICKS[o[1]][0] == PICKS[p[1]][0] for p in c) for o in c) <= alike]
    return max(choices, key=lambda c: math.prod(o[2] for o in c), default=None)


def _safest_first(made):
    """The same combinations, renamed so that the first is the likeliest."""
    ordered = sorted(made, key=lambda one: -one["chance"])
    return [dict(one, kind=kind) for kind, one in zip(FEATURED_KINDS, ordered)]


def singles(grid):
    """One prediction of each kind for a match: kind -> (pick, chance). A score is written like "2-1"."""
    made = {}
    for kind, names in SINGLES.items():
        if names:
            chance = {name: float(grid[SINGLE_PICKS[name]].sum()) for name in names}
            pick = max(names, key=chance.get)
            made[kind] = pick, chance[pick]
        else:
            home, away = np.unravel_index(int(np.argmax(grid)), grid.shape)
            made[kind] = "%d-%d" % (home, away), float(grid[home, away])
    return made


# ---------------------------------------------------------------- the permanent record

def load(path=None):
    """day -> its combinations, exactly as they were fixed."""
    path, days = path or COMBINATIONS, defaultdict(dict)
    if path.exists():
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                one = days[row["day"]].setdefault(row["kind"], {
                    "kind": row["kind"], "chance": float(row["chance"]), "made_at": data.parse_time(row["made_at"]), "picks": []})
                main = {"main": row["main"], "main_chance": float(row["main_chance"])} if "main" in row else {}
                one["picks"].append({"league": row["league"], "home": row["home"], "away": row["away"],
                                     "kickoff": data.parse_time(row["kickoff"]), "pick": row["pick"],
                                     "chance": float(row["pick_chance"]), **main})
    return {day: list(kinds.values()) for day, kinds in days.items()}


def save(days, path=None):
    stamp = "%Y-%m-%dT%H:%MZ"
    data.write_rows(path or COMBINATIONS, FEATURED_COLUMNS if path == FEATURED else COLUMNS, [
        {"day": day, "kind": one["kind"], "chance": round(one["chance"], 4), "made_at": one["made_at"].strftime(stamp),
         "league": p["league"], "home": p["home"], "away": p["away"], "kickoff": p["kickoff"].strftime(stamp),
         "pick": p["pick"], "pick_chance": round(p["chance"], 4),
         **({"main": p["main"], "main_chance": round(p["main_chance"], 4)} if "main" in p else {})}
        for day in sorted(days) for one in days[day] for p in one["picks"]])


def fix_coming_days(days, current, ledger, now, make=make_day):
    """Add combinations for match days starting soon. Days already fixed are left alone,
    and a day whose first match has kicked off is never added late. `current` has every
    competition's matches this season."""
    for day, matches in _by_day(_together(current)).items():
        first = min(m["kickoff"] for m in matches)
        if day not in days and now < first <= now + timedelta(days=DAYS_AHEAD):
            made = [dict(one, made_at=now) for one in make([_forecast(m, ledger) for m in matches])]
            if made:
                days[day] = made
    return days


def _together(current):
    """The matches of every competition in one list, without those that have no time yet."""
    return [m for matches in current.values() for m in matches if not m["undated"]]


def _by_day(matches):
    days = defaultdict(list)
    for m in matches:
        days[m["kickoff"].astimezone(UK).date().isoformat()].append(m)
    return dict(sorted(days.items()))


def _forecast(m, ledger):
    entry = ledger[data.key(m)]
    return dict(m, grid=model.score_grid(entry["home_goals"], entry["away_goals"], entry["rho"]))


# ---------------------------------------------------------------- marking them

def mark(one, results, now=None):
    """Say whether each pick was right, and so whether the combination came in.

    Picks are right, wrong, waiting, or void if the match was moved or called off.
    A void pick is ignored. One wrong pick is enough to lose the combination.
    """
    picks = []
    for p in one["picks"]:
        m = results.get(data.key(p))
        score = None
        if m is None or abs(m["kickoff"] - p["kickoff"]) > MOVED:
            status = "void"
        elif m["home_goals"] is None:
            status = "void" if now and now - m["kickoff"] > MOVED else "waiting"
        else:
            score = [m["home_goals"], m["away_goals"]]
            status = "right" if PICKS[p["pick"]][1][tuple(min(g, model.MAX_GOALS) for g in score)] else "wrong"
        picks.append(dict(p, status=status, score=score))
    states = [p["status"] for p in picks]
    status = ("lost" if "wrong" in states else "waiting" if "waiting" in states else "won" if "right" in states else "void")
    return dict(one, picks=picks, status=status)


def mark_singles(m, grid, now=None):
    """A match with its singles, each right, wrong, waiting, or void if it was called off."""
    score = None if m["home_goals"] is None else [m["home_goals"], m["away_goals"]]
    made = {}
    for kind, (pick, chance) in singles(grid).items():
        if score is None:
            status = "void" if now and now - m["kickoff"] > MOVED else "waiting"
        elif kind == "score":
            status = "right" if pick == "%d-%d" % tuple(score) else "wrong"
        else:
            status = "right" if SINGLE_PICKS[pick][tuple(min(g, model.MAX_GOALS) for g in score)] else "wrong"
        made[kind] = {"pick": pick, "chance": chance, "status": status}
    return dict({k: m[k] for k in ("league", "home", "away", "kickoff")}, score=score, singles=made)


def update_featured(current, ledger, last_season, recorded_since, now):
    """Fix the featured combinations of the days starting soon, and return what the page shows of them.

    The days before `recorded_since` are practice, as for the other combinations.
    """
    days = fix_coming_days(load(FEATURED), current, ledger, now, make_featured)
    save(days, FEATURED)
    matches, start = _together(current), _season_start(current)
    results = {data.key(m): m for m in matches}
    recorded = {day: [mark(one, results, now) for one in kinds] for day, kinds in days.items() if day >= start}
    earlier = practice(_between(matches, start, recorded_since), lambda m: _forecast(m, ledger), make_featured)
    replayed = [one for some in last_season.values() for one in some]
    grids = {data.key(m): fitted.score_grid(m["home"], m["away"]) for m, _, fitted in replayed}
    before = practice([m for m, _, _ in replayed], lambda m: dict(m, grid=grids[data.key(m)]), make_featured)
    tested = [day for some in (before, earlier) for day in some.values() if day]
    return {"days": {**earlier, **recorded}, "since": min(recorded, default=None),
            "record": _tally([one for day in recorded.values() for one in day]),
            "tested": dict(_tally([one for day in tested for one in day]), days=len(tested))}


def _season_start(current):
    return max(m["season"] for m in _together(current))[:4] + "-07-01"


def _between(matches, start, end):
    return [m for m in matches if start <= m["kickoff"].astimezone(UK).date().isoformat() < end]


def practice(matches, forecast, make=make_day):
    """What the same recipes would have picked on days already played.

    `forecast` turns a match into the forecast made before that day. These are for
    judging the method. They are always shown apart from the real record.
    """
    played = [m for m in matches if m["home_goals"] is not None]
    results = {data.key(m): m for m in played}
    return {day: [mark(one, results) for one in make([forecast(m) for m in ms])]
            for day, ms in _by_day(played).items()}


# ---------------------------------------------------------------- website data

def write_site(days, current, ledger, last_season, clubs, now, featured=None):
    """Write everything the Tips page shows.

    `current` and `last_season` hold every competition's matches. For last season those
    are lists of (match, chances, fitted model) from backtest.replay. `featured` is what
    update_featured returned, or nothing if that went wrong.
    """
    matches, season_start = _together(current), _season_start(current)
    results = {data.key(m): m for m in matches}
    featured = featured or {"days": {}, "since": None, "record": _tally([]), "tested": dict(_tally([]), days=0)}
    recorded = {day: [mark(one, results, now) for one in kinds] for day, kinds in days.items() if day >= season_start}
    first = min(days, default="9999")
    earlier = practice(_between(matches, season_start, first), lambda m: _forecast(m, ledger))
    replayed = [one for some in last_season.values() for one in some]
    grids = {data.key(m): fitted.score_grid(m["home"], m["away"]) for m, _, fitted in replayed}
    before = practice([m for m, _, _ in replayed], lambda m: dict(m, grid=grids[data.key(m)]))

    # The singles of every match on the days shown. On a recorded day, a match the job only
    # learned about after its kick-off is left out, because its forecast was not made in time.
    by_day = _by_day(matches)
    alone = {day: [mark_singles(m, _forecast(m, ledger)["grid"], now) for m in by_day.get(day, [])
                   if day in earlier or ledger[data.key(m)]["kind"] == "live"] for day in [*recorded, *earlier]}
    replayed_alone = [mark_singles(m, grids[data.key(m)]) for m, _, _ in replayed if m["home_goals"] is not None]

    coming = [day for day, ms in _by_day(matches).items() if min(m["kickoff"] for m in ms) > now and day not in days]
    shown = [p for some in (recorded, earlier, featured["days"]) for kinds in some.values() for one in kinds for p in one["picks"]]
    shown += [m for ms in alone.values() for m in ms]
    page = {
        "updated": now.strftime("%Y-%m-%dT%H:%MZ"),
        "days_ahead": DAYS_AHEAD,
        "leagues": {league: about["name"] for league, about in LEAGUES.items()},
        "clubs": {name: data.club_colours(name, clubs) for name in sorted({p[side] for p in shown for side in ("home", "away")})},
        "next": coming[0] if coming else None,
        "recorded": [_day(day, recorded[day], alone[day], featured["days"].get(day, [])) for day in sorted(recorded, reverse=True)],
        "practice": [_day(day, earlier[day], alone[day], featured["days"].get(day, [])) for day in sorted(earlier, reverse=True)],
        "record": _tally([one for day in recorded.values() for one in day]),
        "tested": dict(_tally([one for some in (before, earlier) for day in some.values() for one in day]),
                       days=len(before) + len(earlier), since=min([*before, *earlier], default=None)),
        "featured_since": featured["since"],
        "featured_record": featured["record"],
        "featured_tested": featured["tested"],
        "singles_record": _tally_singles([m for day in recorded for m in alone[day]]),
        "singles_tested": _tally_singles(replayed_alone + [m for day in earlier for m in alone[day]]),
    }
    SITE_TIPS.parent.mkdir(parents=True, exist_ok=True)
    SITE_TIPS.write_text(json.dumps(page, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return page


def _day(day, kinds, alone, featured):
    stamp = "%Y-%m-%dT%H:%MZ"

    def made(some):
        times = [one["made_at"] for one in some if "made_at" in one]
        return min(times).strftime(stamp) if times else None

    def written(one):
        return {"kind": one["kind"], "chance": round(one["chance"], 4), "status": one["status"], "picks": [
            {"league": p["league"], "home": p["home"], "away": p["away"], "kickoff": p["kickoff"].strftime(stamp),
             "pick": p["pick"], "chance": round(p["chance"], 3), "status": p["status"], "score": p["score"],
             **({"main": p["main"], "main_chance": round(p["main_chance"], 3)} if "main" in p else {})}
            for p in one["picks"]]}

    return {"day": day, "made": made(kinds), "combinations": [written(one) for one in kinds],
            "featured_made": made(featured), "featured": [written(one) for one in featured], "matches": [
        {"league": m["league"], "home": m["home"], "away": m["away"], "kickoff": m["kickoff"].strftime(stamp), "score": m["score"],
         "singles": {kind: [p["pick"], round(p["chance"], 3), p["status"]] for kind, p in m["singles"].items()}}
        for m in alone]}


def _tally(every):
    """For each kind and overall: how many won, lost or are waiting, and how many should have won."""
    def count(some):
        settled = [one for one in some if one["status"] in ("won", "lost")]
        return {"won": sum(one["status"] == "won" for one in settled), "settled": len(settled),
                "waiting": sum(one["status"] == "waiting" for one in some),
                "expected": round(sum(one["chance"] for one in settled) / len(settled), 4) if settled else None}
    kinds = {}
    for one in every:
        kinds.setdefault(one["kind"], []).append(one)
    return {"all": count(every), "kinds": {kind: count(some) for kind, some in kinds.items()}}


def _tally_singles(matches):
    """For each kind: how many singles were right, and how many should have been."""
    kinds = {}
    for kind in SINGLES:
        settled = [m["singles"][kind] for m in matches if m["singles"][kind]["status"] in ("right", "wrong")]
        kinds[kind] = {"right": sum(p["status"] == "right" for p in settled), "settled": len(settled),
                       "expected": round(sum(p["chance"] for p in settled) / len(settled), 4) if settled else None}
    return kinds
