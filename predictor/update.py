"""The daily job: download results, refit the models, write the website's data.

    python -m predictor.update            download, predict and save
    python -m predictor.update --offline  the same, using the saved match files
    python -m predictor.update --check    stop with an error if results are not arriving

Every prediction is stored in data/ledger.csv. Until kick-off it is refreshed on
each run. From kick-off on it is never touched again, so the record on the site
cannot be improved with hindsight. The daily combinations work the same way, but
are fixed a few days ahead. See tips.py.
"""

import csv
import json
import sys
from datetime import datetime, timedelta, timezone

import numpy as np

from . import backtest, data, model, open_matchday, players, premier_league, scoring, tips
from .leagues import CHAMPIONS_LEAGUE, CUPS, LEAGUES, PREMIER_LEAGUE, round_name

LEDGER = data.ROOT / "data" / "ledger.csv"
SITE_DATA = data.ROOT / "site" / "data"  # one file for each competition, such as la-liga.json
LEDGER_COLUMNS = ["league", "season", "home", "away", "kickoff", "home_win", "draw", "away_win",
                  "home_goals", "away_goals", "rho", "made_at", "kind"]
GRID_SIZE = 6  # 0, 1, 2, 3, 4 and "5 or more" goals


def run(now=None, offline=False, get=None):
    now = now or datetime.now(timezone.utc)
    clubs = data.load_clubs()
    if not offline:
        for name, code in refresh_all(now, get).items():
            clubs[name] = dict(data.PLAIN_COLOURS, code=code)
            print("New club: %s. Add its colours to predictor/clubs.json." % name)
        print("Downloaded: %s." % (", ".join("%d files from %s" % (n, server) for server, n in data.downloads.items()) or "nothing"))

    everything = data.load_everything()
    ledger, current, last_season, fitted = load_ledger(), {}, {}, {}
    for league, matches in everything.items():
        seasons = sorted({m["season"] for m in matches})
        season = data.season_for(now) if data.season_for(now) in seasons else seasons[-1]
        current[league] = [m for m in matches if m["season"] == season]

        lessons = model.training_matches(league, everything)
        fitted[league] = model.fit(lessons, now, league=league)
        update_ledger(ledger, lessons, current[league], fitted[league], now)
        # Last season is replayed too, because one part-season is too little to judge by.
        last_season[league] = list(backtest.replay(lessons, [s for s in seasons if s < season][-1:], league=league))
    save_ledger(ledger)

    combinations = tips.fix_coming_days(tips.load(), current, ledger, now)
    tips.save(combinations)
    featured = extra("The featured combinations", tips.update_featured, current, ledger, last_season, min(combinations, default="9999"), now)
    tips.write_site(combinations, current, ledger, last_season, clubs, now, featured)

    SITE_DATA.mkdir(parents=True, exist_ok=True)
    cups = [c for season in {matches[0]["season"] for matches in current.values()} for c in data.load_cups(season)]
    news, schedule = extra("Team news", players.load_all, current, cups) or {}, players.club_schedule(current, cups)
    for league, matches in current.items():
        page = build_page(league, matches, clubs, fitted[league], ledger, last_season[league], now)
        if not extra("%s team news" % page["name"], players.add_to_page, page, news.get(league), matches, schedule, now, england=news.get(PREMIER_LEAGUE)):
            page.pop("team_news", None)  # the site then leaves it out
        extra("%s scoring times" % page["name"], lambda: scoring.add_to_page(page, matches, scoring.load(league, page["season"])))
        page["meetings"] = extra("%s past meetings" % page["name"], past_meetings, league, matches, everything)
        (SITE_DATA / (league + ".json")).write_text(
            json.dumps(page, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        played = sum(m["home_goals"] is not None for m in matches)
        print("%-17s %s: %d results, %d matches to come. Learned from %d matches."
              % (LEAGUES[league]["name"], page["season"], played, len(matches) - played, fitted[league].matches_used))


def extra(what, work, *arguments, **options):
    """Do something the forecasts can do without. If it breaks, say so and carry on."""
    try:
        return work(*arguments, **options)
    except Exception as problem:
        print("::warning::%s could not be worked out and is left out. %r" % (what, problem))


# ---------------------------------------------------------------- downloading

def refresh_all(now, get=None):
    """Download every competition. One that fails keeps its saved matches and does not stop the others."""
    new_clubs, problems = {}, []
    for league in LEAGUES:
        try:
            new_clubs.update(refresh(league, now, get))
        except data.SourceUnavailable as problem:
            problems.append(str(problem))
            print("::warning::%s was not updated and stays as it was. %s" % (LEAGUES[league]["name"], problem))
    if len(problems) == len(LEAGUES):
        raise data.SourceUnavailable("Nothing could be downloaded. %s" % problems[0])
    refresh_cups(data.season_for(now), get)
    return new_clubs


def refresh_cups(season, get=None):
    """Download the cups. The Premier League's come with its other matches."""
    clubs = {club for league in LEAGUES if league not in (PREMIER_LEAGUE, CHAMPIONS_LEAGUE)
             for m in data.load_matches(league) if m["season"] == season for club in (m["home"], m["away"])}
    for cup in CUPS:
        try:
            data.save_cups(season, cup, open_matchday.fetch_cup(cup, season, clubs, get))
        except data.NotPublished:
            pass  # it has not started yet
        except (data.SourceUnavailable, KeyError, ValueError) as problem:
            print("::warning::%s was not updated and stays as it was. %r" % (cup, problem))


def refresh(league, now, get=None):
    """Download the season. In the summer, before fixtures are out, keep the last one."""
    season = data.season_for(now)
    try:
        if league == PREMIER_LEAGUE:
            download = premier_league.fetch_season(season, get)
        else:
            download = open_matchday.fetch_season(league, season, get)
    except data.NotPublished as reason:
        if (data.MATCH_DIR / league / (season + ".csv")).exists():
            # We had this season before, so this is not the summer break.
            raise data.SourceUnavailable("The source has moved or removed its files. %s" % reason)
        print(reason, "Keeping the previous season.")
        return {}
    matches = download["matches"]
    results = sum(m["home_goals"] is not None for m in matches)
    saved = sum(m["home_goals"] is not None for m in data.load_matches(league) if m["season"] == season)
    if results < saved:
        raise data.SourceUnavailable("The download has %d results but %d are already saved, so it looks incomplete."
                                     % (results, saved))
    data.save_season(league, season, matches)
    if "cups" in download:
        data.save_cups(season, league, download["cups"])
    try:
        players.refresh(league, season, download, now, get)
    except (data.SourceUnavailable, KeyError, ValueError) as problem:
        # The forecasts do not need player data, so a problem there never stops them. Before
        # a season's first match there are no player files yet, which is no problem at all.
        if not isinstance(problem, data.NotPublished) or players.folder(league, season).exists():
            print("::warning::%s team news was not updated and stays as it was. %r" % (LEAGUES[league]["name"], problem))
    try:
        scoring.refresh(league, season, matches, get)
    except (data.SourceUnavailable, KeyError, ValueError) as problem:
        if results and not isinstance(problem, data.NotPublished):
            print("::warning::%s goal minutes were not updated and stay as they were. %r" % (LEAGUES[league]["name"], problem))
    return download["new_clubs"]


# ---------------------------------------------------------------- the ledger

def load_ledger():
    """data.key(match) -> its forecast."""
    if not LEDGER.exists():
        return {}
    ledger = {}
    with open(LEDGER, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            for name in ("home_win", "draw", "away_win", "home_goals", "away_goals", "rho"):
                row[name] = float(row[name])
            row["kickoff"] = data.parse_time(row["kickoff"])
            row["made_at"] = data.parse_time(row["made_at"])
            ledger[data.key(row)] = row
    return ledger


def save_ledger(ledger):
    order, stamp = list(LEAGUES), "%Y-%m-%dT%H:%MZ"
    data.write_rows(LEDGER, LEDGER_COLUMNS, [
        dict(row, kickoff=row["kickoff"].strftime(stamp), made_at=row["made_at"].strftime(stamp))
        for row in sorted(ledger.values(), key=lambda r: (order.index(r["league"]), r["kickoff"], r["home"]))])


def update_ledger(ledger, lessons, current, fitted, now):
    """Refresh a league's predictions for matches still to come and leave the rest alone.

    Matches that kicked off before this project was running get a replayed
    prediction, made only from results before that day and marked as such.
    """
    missing = []
    for m in current:
        if m["home_goals"] is None and now < m["kickoff"]:
            ledger[data.key(m)] = _entry(m, fitted, now, "live")
        elif data.key(m) not in ledger:
            missing.append(m)

    earlier_model = None
    for m in sorted(missing, key=lambda m: m["kickoff"]):
        cutoff = m["kickoff"].replace(hour=0, minute=0)
        if earlier_model is None or cutoff != last_cutoff:
            earlier_model, last_cutoff = model.fit(lessons, cutoff, start=earlier_model, league=m["league"]), cutoff
        ledger[data.key(m)] = _entry(m, earlier_model, cutoff, "replay")


def _entry(m, fitted, made_at, kind):
    home_goals, away_goals = (round(g, 4) for g in fitted.expected_goals(m["home"], m["away"]))
    rho = round(fitted.rho, 4)
    p = model.outcome_probabilities(model.score_grid(home_goals, away_goals, rho))
    return {
        "league": m["league"], "season": m["season"], "home": m["home"], "away": m["away"], "kickoff": m["kickoff"],
        "home_win": round(p[0], 4), "draw": round(p[1], 4), "away_win": round(p[2], 4),
        "home_goals": home_goals, "away_goals": away_goals, "rho": rho,
        "made_at": made_at, "kind": kind,
    }


# ---------------------------------------------------------------- website data

def build_page(league, current, clubs, fitted, ledger, last_season, now):
    playing = sorted({m["home"] for m in current} | {m["away"] for m in current})
    to_come = [m for m in current if m["home_goals"] is None and m["kickoff"] > now]
    results = [m["kickoff"] for m in current if m["home_goals"] is not None]
    return {
        "league": league,
        "name": LEAGUES[league]["name"],
        "updated": now.strftime("%Y-%m-%dT%H:%MZ"),
        "season": current[0]["season"],
        "rounds": [[n, round_name(league, n)] for n in sorted({m["gameweek"] for m in current})],
        "gameweek": min(to_come, key=lambda m: m["kickoff"])["gameweek"] if to_come else current[-1]["gameweek"],
        "results_to": max(results).strftime("%Y-%m-%dT%H:%MZ") if results else None,
        "clubs": {c: _club(c, clubs, playing, fitted) for c in playing},
        "matches": [_fixture(m, ledger[data.key(m)]) for m in current],
        "record": build_record(current, ledger, last_season),
    }


def _club(name, clubs, playing, fitted):
    attack = sorted(playing, key=lambda c: -fitted.attack[c]).index(name) + 1
    defence = sorted(playing, key=lambda c: -fitted.defence[c]).index(name) + 1
    return dict(data.club_colours(name, clubs), attack=attack, defence=defence)


def _fixture(m, entry):
    grid = model.score_grid(entry["home_goals"], entry["away_goals"], entry["rho"])
    total = np.add.outer(np.arange(len(grid)), np.arange(len(grid)))
    return {
        "gw": m["gameweek"],
        "kickoff": data.write_time(m),  # only a date if the time is not decided yet
        "home": m["home"], "away": m["away"],
        "p": [entry["home_win"], entry["draw"], entry["away_win"]],
        "goals": [round(entry["home_goals"], 2), round(entry["away_goals"], 2)],
        "over": round(float(grid[total > 2].sum()), 4),
        "both": round(float(grid[1:, 1:].sum()), 4),
        "grid": _small_grid(grid),
        "score": None if m["home_goals"] is None else [m["home_goals"], m["away_goals"]],
        "kind": entry["kind"],
    }


def past_meetings(league, current, everything):
    """The results between clubs that meet this season, in every competition and season we have, newest first.

    Each one is the date, which of the pair was at home (0 or 1), the home and away goals, and the
    competition if it was another one. This season's are included, so the site has to leave out those
    that came after the match it shows.
    """
    pairs = {_pair(m): [] for m in current}
    for where, matches in everything.items():
        for m in matches:
            if m["home_goals"] is not None and _pair(m) in pairs:
                pairs[_pair(m)].append([m["kickoff"].strftime("%Y-%m-%d"), _pair(m).index(m["home"]), m["home_goals"], m["away_goals"]]
                                       + ([LEAGUES[where]["name"]] if where != league else []))
    return {"since": min(m["season"] for matches in everything.values() for m in matches)[:4],
            "pairs": {"|".join(pair): sorted(found, reverse=True) for pair, found in pairs.items() if found}}


def _pair(m):
    return tuple(sorted((m["home"], m["away"])))


def _small_grid(grid):
    """The score grid in tenths of a percent, with 5 or more goals added together."""
    last = GRID_SIZE - 1
    small = grid[:GRID_SIZE, :GRID_SIZE].copy()
    small[last, :] = grid[last:, :GRID_SIZE].sum(axis=0)
    small[:, last] = grid[:GRID_SIZE, last:].sum(axis=1)
    small[last, last] = grid[last:, last:].sum()
    return [[round(1000 * float(v)) for v in row] for row in small]


def build_record(current, ledger, last_season):
    """How the predictions have done so far this season, and over a longer test."""
    def predictions(kind=None):
        rows = []
        for m in current:
            entry = ledger[data.key(m)]
            if m["home_goals"] is not None and kind in (None, entry["kind"]):
                rows.append(((entry["home_win"], entry["draw"], entry["away_win"]), backtest.result_of(m)))
        return rows

    def summary(rows):
        return {
            "matches": len(rows),
            "favourite_won": sum(p.index(max(p)) == result for p, result in rows),
            "home_won": sum(result == 0 for _, result in rows),
            "drawn": sum(result == 1 for _, result in rows),
        }

    this_season = predictions()
    longer = [(p, backtest.result_of(m)) for m, p, _ in last_season] + this_season
    return {
        "season": summary(this_season),
        "live": summary(predictions("live")),
        "tested": {
            "seasons": sorted({m["season"] for m, _, _ in last_season} | {current[0]["season"]}), "matches": len(longer),
            "bands": [
                {"from": b["from"], "to": b["to"], "count": b["count"],
                 "said": round(b["said"], 3), "happened": round(b["happened"], 3)}
                for b in backtest.reliability(longer, (0, .2, .3, .4, .5, .6, 1.01))
            ],
        },
    }


# ---------------------------------------------------------------- checking

def overdue(now=None):
    """League -> its matches that kicked off more than three days ago and still have no result."""
    now = now or datetime.now(timezone.utc)
    late = {league: [m for m in matches if m["home_goals"] is None and m["kickoff"] < now - timedelta(days=3)]
            for league, matches in data.load_everything().items()}
    return {league: matches for league, matches in late.items() if matches}


if __name__ == "__main__":
    if "--check" in sys.argv:
        # A postponed match or two is normal. A whole round means the source has stopped.
        stopped = ["%s: %d matches are missing results, the first from %s."
                   % (LEAGUES[league]["name"], len(late), late[0]["kickoff"].date())
                   for league, late in overdue().items() if len(late) >= 5]
        sys.exit("\n".join(stopped + ["The source may have stopped updating."]) if stopped else 0)
    try:
        run(offline="--offline" in sys.argv)
    except data.SourceUnavailable as problem:
        sys.exit("Update stopped, and the site keeps its last predictions. %s" % problem)
