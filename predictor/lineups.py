"""A second set of tips, one for each match, made from the confirmed line-ups shortly before kick-off.

    python -m predictor.lineups          tip every match that is about to start and has its line-ups out
    python -m predictor.lineups --wait   sleep until the next match needs that. Stops with 1 if none comes soon
    python -m predictor.lineups --test   how much the line-ups improve the forecasts, on this season's matches

This is apart from the daily combinations in tips.py and changes neither them nor the forecasts.
.github/workflows/lineups.yml runs it. A tip is written to data/lineup_tips.csv once, always before
kick-off, and never changed.

A confirmed line-up is compared with the elevens the club has started lately, in two ways:
  attack  the chances its players usually make, per 90 minutes
  back    how often its keeper and defenders have started this season
Those move the goals that each side is expected to score, by the weights below.
"""

import csv
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from time import sleep

import numpy as np

from . import data, model, players, tips
from .leagues import LEAGUES

RECORD = data.ROOT / "data" / "lineup_tips.csv"
SITE_LINEUPS = data.ROOT / "site" / "data" / "lineups" / "tips.json"
COLUMNS = ["league", "home", "away", "kickoff", "made_at", "pick", "chance", "before",
           "home_win", "draw", "away_win", "home_win_before", "draw_before", "away_win_before", "home_without", "away_without"]
NUMBERS = COLUMNS[6:14]

OPENS = timedelta(minutes=30)    # when to look for the line-ups, before kick-off...
CLOSES = timedelta(minutes=10)   # ...and when to give up, because a later tip helps nobody
AGAIN = timedelta(minutes=4)     # how long to wait when they are not out yet
AHEAD = timedelta(hours=5)       # how far ahead one run waits. GitHub stops a job after six hours

ENOUGH = 5            # matches a club must have played before its line-ups can be compared
RECENT = 10           # the elevens a line-up is compared with
CAUTION = 360         # minutes at the usual rate for his position, added to what each player has done
KNOWN = 9             # starters that must be recognised, or the match gets no tip
REGULAR = 0.6         # someone who has started this share of the matches is missed when he doesn't
ATTACK, BACK = 0.5, 0.3  # chosen on the 521 matches of 2026/27 up to 21 December, see --test


# ---------------------------------------------------------------- the source

class NoSource(Exception):
    """Nobody has chosen a source for the line-ups yet."""


def fetch(matches):
    """Confirmed line-ups for `matches`, as {data.key(match): (home names, away names)}.

    A match is left out while its line-ups are not out. This is the only place that has to know
    the source. Its key belongs in GitHub's secrets, never in this repository.
    """
    raise NoSource("No source for confirmed line-ups has been set up, so there are no tips from them.")


# ---------------------------------------------------------------- comparing line-ups

def compare(eleven, past, squads):
    """How the players in `eleven` compare with the elevens the club has started, as (attack, back).

    0 means as usual. `past` is the club's matches before this one, oldest first, from players.club_histories.
    """
    chances, minutes, starts, usual = defaultdict(float), defaultdict(float), defaultdict(int), defaultdict(lambda: [0.0, 0.0])

    def position(p):
        return squads.get(p, {}).get("position", "")

    for h in past:
        for a in h["rows"]:
            p, made, played = a["player"], players._work(a, position(a["player"]))["chances"], a["minutes"] or 0
            chances[p] += made
            minutes[p] += played
            starts[p] += a["started"]
            usual[position(p)][0] += made
            usual[position(p)][1] += played
    everyone = sum(chances.values()) / max(1.0, sum(minutes.values()))

    def attack(some):
        def rate(p):
            made, played = usual[position(p)]
            return (chances.get(p, 0) + CAUTION * (made / played if played else everyone)) / (minutes.get(p, 0) + CAUTION)
        return sum(map(rate, some)) / len(some)

    def back(some):
        shares = [starts.get(p, 0) / len(past) for p in some if position(p) in ("Goalkeeper", "Defender")]
        return sum(shares) / len(shares) if shares else 0.0

    before = [e for e in (started(h) for h in past[-RECENT:]) if e]
    usually = sum(map(attack, before)) / len(before)
    return (math.log(attack(eleven) / usually) if usually > 0 else 0.0,
            back(eleven) - sum(map(back, before)) / len(before))


def started(h):
    return [a["player"] for a in h["rows"] if a["started"]]


def adjust(entry, home, away):
    """The expected goals of a forecast once the line-ups are known. `home` and `away` come from compare."""
    return (entry["home_goals"] * math.exp(ATTACK * home[0] - BACK * away[1]),
            entry["away_goals"] * math.exp(ATTACK * away[0] - BACK * home[1]))


def without(eleven, past, squads, scores, club, count=3):
    """The names of the regulars who don't start, those the club relies on most first."""
    shares = defaultdict(float)
    for h in past:
        for p in started(h):
            shares[p] += 1 / len(past)
    gone = [p for p, share in shares.items() if share >= REGULAR and p not in eleven and squads.get(p, {}).get("club") == club]
    return [squads[p].get("short") or squads[p]["name"] for p in sorted(gone, key=lambda p: -scores.get((club, p), {"score": 0})["score"])[:count]]


# ---------------------------------------------------------------- making tips

def pick(grid):
    """The likeliest pick that still says something, as (name, chance). It follows the rules of tips.py."""
    chances = {name: float(grid[scores].sum()) for name, (_, scores) in tips.PICKS.items()}
    fair = {name: p for name, p in chances.items() if p <= tips.TOO_EASY}
    name = max(fair, key=fair.get)
    return name, fair[name]


def make(m, entry, elevens, info, now):
    """One match's tip, or None if the line-ups can't be compared. `elevens` holds player numbers."""
    sides = []
    for club, eleven in zip((m["home"], m["away"]), elevens):
        past = [h for h in info["histories"].get(club, []) if h["kickoff"] < m["kickoff"]]
        if len(past) < ENOUGH or len(eleven) < KNOWN:
            return None
        sides.append((eleven, past, club))
    changes = [compare(eleven, past, info["squads"]) for eleven, past, _ in sides]
    old = model.score_grid(entry["home_goals"], entry["away_goals"], entry["rho"])
    new = model.score_grid(*adjust(entry, *changes), entry["rho"])
    name, chance = pick(new)
    row = {k: m[k] for k in ("league", "home", "away", "kickoff")}
    row.update(made_at=now, pick=name, chance=chance, before=float(old[tips.PICKS[name][1]].sum()))
    for names, grid in ((NUMBERS[2:5], new), (NUMBERS[5:8], old)):
        row.update(zip(names, model.outcome_probabilities(grid)))
    scores = players.key_scores(info)
    for side, (eleven, past, club) in zip(("home", "away"), sides):
        row[side + "_without"] = without(eleven, past, info["squads"], scores, club)
    return row


def recognise(names, club, squads):
    """The player numbers for a line-up that another source has spelled its own way."""
    theirs = {i: {"club": club, "name": name} for i, name in enumerate(names) if name.strip()}
    ours = {p: s for p, s in squads.items() if s["club"] == club}
    return sorted(set(players._same_people(theirs, ours).values()))


def waiting(current, rows, now):
    """The matches whose line-ups are wanted now, or will be later, in order."""
    done = {data.key(r) for r in rows}
    return sorted((m for matches in current.values() for m in matches
                   if not m["undated"] and m["home_goals"] is None and now < m["kickoff"] - CLOSES and data.key(m) not in done),
                  key=lambda m: m["kickoff"])


def run(now=None, get=None):
    """Tip the matches that are about to start. Returns the new tips."""
    from . import update  # which also uses this file
    clock = (lambda: now) if now else (lambda: datetime.now(timezone.utc))
    current, rows = this_season(clock()), load()
    due = [m for m in waiting(current, rows, clock()) if m["kickoff"] - OPENS <= clock()]
    if not due:
        return []
    elevens = (get or fetch)(due)
    if not elevens:
        print("No line-ups yet for %s." % ", ".join("%(home)s v %(away)s" % m for m in due))
        return []
    ledger, news = update.load_ledger(), load_news(current)
    made = []
    for m in due:
        names, info, entry = elevens.get(data.key(m)), news.get(m["league"]), ledger.get(data.key(m))
        if not (names and info and entry):
            continue
        known = [recognise(some, club, info["squads"]) for some, club in zip(names, (m["home"], m["away"]))]
        row = make(m, entry, known, info, clock())
        if row is None:
            print("::warning::%s v %s gets no tip, because only %d and %d starters were recognised or a club has played too little."
                  % (m["home"], m["away"], *map(len, known)))
        elif clock() < m["kickoff"]:
            made.append(row)
    if made:
        save(rows + made)
        write_site(current, clock())
    return made


def pause(now, current, rows):
    """How long to sleep before the next look, or None if nothing comes up in this run's time."""
    coming = waiting(current, rows, now)
    if not coming or coming[0]["kickoff"] - OPENS > now + AHEAD:
        return None
    opens = min(m["kickoff"] for m in coming) - OPENS
    if opens > now:
        return opens - now
    later = [m["kickoff"] - OPENS for m in coming if m["kickoff"] - OPENS > now]
    return min([AGAIN] + [t - now for t in later])


# ---------------------------------------------------------------- files

def this_season(now):
    current = {}
    for league, matches in data.load_everything().items():
        seasons = sorted({m["season"] for m in matches})
        season = data.season_for(now) if data.season_for(now) in seasons else seasons[-1]
        current[league] = [m for m in matches if m["season"] == season]
    return current


def load_news(current):
    cups = [c for season in {matches[0]["season"] for matches in current.values()} for c in data.load_cups(season)]
    return players.load_all(current, cups)


def load():
    if not RECORD.exists():
        return []
    with open(RECORD, newline="", encoding="utf-8") as f:
        return [dict(row, kickoff=data.parse_time(row["kickoff"]), made_at=data.parse_time(row["made_at"]),
                     home_without=_split(row["home_without"]), away_without=_split(row["away_without"]),
                     **{name: float(row[name]) for name in NUMBERS}) for row in csv.DictReader(f)]


def _split(text):
    return text.split("; ") if text else []


def save(rows):
    stamp = "%Y-%m-%dT%H:%MZ"
    data.write_rows(RECORD, COLUMNS, [
        dict(r, kickoff=r["kickoff"].strftime(stamp), made_at=r["made_at"].strftime(stamp),
             home_without="; ".join(r["home_without"]), away_without="; ".join(r["away_without"]),
             **{name: round(r[name], 4) for name in NUMBERS})
        for r in sorted(rows, key=lambda r: (r["kickoff"], r["league"], r["home"]))])


def write_site(current, now, rows=None):
    """Write what the Tips page shows: this season's tips, newest match first, and how they did."""
    results = {data.key(m): m for matches in current.values() for m in matches}
    stamp, clubs, shown = "%Y-%m-%dT%H:%MZ", data.load_clubs(), []
    for r in load() if rows is None else rows:
        if data.season_for(r["kickoff"]) != data.season_for(now):
            continue
        marked = tips.mark({"chance": r["chance"], "picks": [dict(r)]}, results, now)
        shown.append((r, marked["status"], marked["picks"][0]))
    settled = [(r, status) for r, status, _ in shown if status in ("won", "lost")]
    coming = [m["kickoff"] for m in waiting(current, [r for r, _, _ in shown], now)]
    page = {
        "updated": now.strftime(stamp), "next": min(coming).strftime(stamp) if coming else None,
        "leagues": {league: about["name"] for league, about in LEAGUES.items()},
        "clubs": {name: data.club_colours(name, clubs) for name in sorted({r[side] for r, _, _ in shown for side in ("home", "away")})},
        "record": {"won": sum(status == "won" for _, status in settled), "settled": len(settled),
                   "waiting": sum(status == "waiting" for _, status, _ in shown),
                   "expected": round(sum(r["chance"] for r, _ in settled) / len(settled), 4) if settled else None},
        "tips": [{"league": r["league"], "home": r["home"], "away": r["away"], "kickoff": r["kickoff"].strftime(stamp),
                  "made": r["made_at"].strftime(stamp), "pick": r["pick"], "chance": round(r["chance"], 3), "before": round(r["before"], 3),
                  "result": [round(r[k], 3) for k in NUMBERS[2:5]], "result_before": [round(r[k], 3) for k in NUMBERS[5:8]],
                  "without": [r["home_without"], r["away_without"]], "status": p["status"], "score": p["score"]}
                 for r, _, p in sorted(shown, key=lambda s: (s[0]["kickoff"], s[0]["home"]), reverse=True)],
    }
    SITE_LINEUPS.parent.mkdir(parents=True, exist_ok=True)
    SITE_LINEUPS.write_text(json.dumps(page, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return page


# ---------------------------------------------------------------- testing

def test():
    """Would the line-ups have improved this season's forecasts? Each league's weights are learned from the others."""
    from . import update
    current = this_season(datetime.now(timezone.utc))
    news, ledger, cases = load_news(current), update.load_ledger(), []
    changes = {}
    for info in filter(None, news.values()):
        for club, history in info["histories"].items():
            for i in range(ENOUGH, len(history)):
                if len(started(history[i])) >= 10:
                    changes[data.key(history[i]["match"]), club] = compare(started(history[i]), history[:i], info["squads"])
    for league, matches in current.items():
        for m in matches:
            sides = [changes.get((data.key(m), club)) for club in (m["home"], m["away"])]
            if m["home_goals"] is not None and all(sides):
                cases.append((league, m, ledger[data.key(m)], *sides))
    n = len(cases)
    leagues = np.array([c[0] for c in cases] * 2)
    usual = np.log([c[2]["home_goals"] for c in cases] + [c[2]["away_goals"] for c in cases])
    goals = np.array([c[1]["home_goals"] for c in cases] + [c[1]["away_goals"] for c in cases], float)
    x = np.array([(c[3][0], -c[4][1]) for c in cases] + [(c[4][0], -c[3][1]) for c in cases])

    def learn(rows):
        weights = np.zeros(2)
        for _ in range(30):
            rate = np.exp(usual[rows] + x[rows] @ weights)
            weights -= np.linalg.solve((x[rows] * rate[:, None]).T @ x[rows] + 5 * np.eye(2), x[rows].T @ (rate - goals[rows]) + 5 * weights)
        return weights

    moved = usual.copy()
    for league in set(leagues):
        moved[leagues == league] += x[leagues == league] @ learn(leagues != league)
    results = [0 if c[1]["home_goals"] > c[1]["away_goals"] else 1 if c[1]["home_goals"] == c[1]["away_goals"] else 2 for c in cases]

    def judge(logs):
        chances = np.array([model.outcome_probabilities(model.score_grid(np.exp(logs[i]), np.exp(logs[n + i]), cases[i][2]["rho"])) for i in range(n)])
        return chances, -np.log(chances[np.arange(n), results])

    (old, loss), (new, better) = judge(usual), judge(moved)
    gain, chance = loss - better, np.random.default_rng(1)
    low, high = np.percentile([gain[chance.integers(0, n, n)].mean() for _ in range(2000)], [2.5, 97.5])
    print("%d matches. Weights learned from all of them: attack %.2f, back %.2f." % (n, *learn(np.ones(2 * n, bool))))
    print("Log loss %.4f without line-ups and %.4f with them. The gain is %.4f, but the real one could be anywhere from %.4f to %.4f."
          % (loss.mean(), better.mean(), gain.mean(), low, high))
    print("A forecast usually moves by %.1f points, and the favourite changes in %.1f%% of matches."
          % (100 * np.median(np.abs(new - old).max(axis=1)), 100 * (new.argmax(axis=1) != old.argmax(axis=1)).mean()))


def main():
    if "--test" in sys.argv:
        return test()
    if "--wait" in sys.argv:
        now = datetime.now(timezone.utc)
        rest = pause(now, this_season(now), load())
        if rest is None:
            print("No match needs its line-ups in the next %d hours." % (AHEAD.total_seconds() / 3600))
            sys.exit(1)
        print("Next look at %s UTC." % (now + rest).strftime("%H:%M"), flush=True)
        return sleep(rest.total_seconds())
    try:
        made = run()
    except (NoSource, data.SourceUnavailable) as problem:
        print("::warning::%s" % problem)
        made = []
    for r in made:
        print("%s v %s: %s, %.0f%% (%.0f%% before the line-ups)." % (r["home"], r["away"], r["pick"], 100 * r["chance"], 100 * r["before"]))


if __name__ == "__main__":
    main()
