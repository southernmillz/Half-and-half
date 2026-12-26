"""Test the model on past matches without letting it see the future.

For each day with matches, the model is fitted only on results from before that
day, then asked to predict that day's matches. Run it with:

    python -m predictor.backtest
"""

import math
from itertools import groupby

from . import data, model
from .leagues import LEAGUES


def replay(matches, seasons, settings=None, league=None):
    """Predict every finished match of a league in `seasons` as if it had not happened yet.

    `matches` is everything the model may learn from, which can include other leagues.
    Yields (match, (home win, draw, away win), fitted model).
    """
    todo = [m for m in matches if m["season"] in seasons and m["home_goals"] is not None
            and league in (None, m["league"])]
    fitted = None
    for day, group in groupby(todo, key=lambda m: m["kickoff"].date()):
        group = list(group)
        # Midnight on the day itself, so results from the same day stay hidden.
        cutoff = group[0]["kickoff"].replace(hour=0, minute=0)
        fitted = model.fit(matches, cutoff, settings, start=fitted, league=league)
        for m in group:
            grid = fitted.score_grid(m["home"], m["away"])
            yield m, model.outcome_probabilities(grid), fitted


def result_of(match):
    """0 for a home win, 1 for a draw, 2 for an away win."""
    difference = match["home_goals"] - match["away_goals"]
    return 0 if difference > 0 else 1 if difference == 0 else 2


def base_rates(matches, cutoff):
    """How often home wins, draws and away wins happened before `cutoff`."""
    counts = [0, 0, 0]
    for m in matches:
        if m["home_goals"] is not None and m["kickoff"] < cutoff:
            counts[result_of(m)] += 1
    total = sum(counts)
    return tuple(c / total for c in counts)


def score(predictions):
    """Score a list of ((home, draw, away), result). Lower is better for the errors."""
    n = len(predictions)
    log_loss = rps = hits = 0.0
    for p, result in predictions:
        log_loss -= math.log(max(p[result], 1e-12))
        # Ranked probability score: the usual measure for football forecasts.
        happened = [1.0 if i == result else 0.0 for i in range(3)]
        rps += ((p[0] - happened[0]) ** 2 + (p[0] + p[1] - happened[0] - happened[1]) ** 2) / 2
        hits += p.index(max(p)) == result
    return {"matches": n, "favourite_won": hits / n, "log_loss": log_loss / n, "rps": rps / n}


def reliability(predictions, edges=(0, .1, .2, .3, .4, .5, .6, .7, 1.01)):
    """When the model said 60-70%, how often did it happen?"""
    pairs = [(p[i], i == result) for p, result in predictions for i in range(3)]
    bands = []
    for low, high in zip(edges, edges[1:]):
        inside = [(p, hit) for p, hit in pairs if low <= p < high]
        if inside:
            bands.append({
                "from": low, "to": min(high, 1.0), "count": len(inside),
                "said": sum(p for p, _ in inside) / len(inside),
                "happened": sum(hit for _, hit in inside) / len(inside),
            })
    return bands


def main():
    everything, every = data.load_everything(), []
    print("%-18s %8s %15s %10s %8s    %s" % ("", "Matches", "Favourite won", "Log loss", "RPS", "with the league's averages instead"))
    for league, about in LEAGUES.items():
        matches = everything[league]
        seasons = sorted({m["season"] for m in matches})[-2:]
        ours, always_average = [], []
        for m, p, _ in replay(model.training_matches(league, everything), seasons, league=league):
            ours.append((p, result_of(m)))
            always_average.append((base_rates(matches, m["kickoff"].replace(hour=0, minute=0)), result_of(m)))
        a, b = score(ours), score(always_average)
        print("%-18s %8d %14.1f%% %10.4f %8.4f    %.1f%%, %.4f, %.4f" % (
            about["name"], len(ours), 100 * a["favourite_won"], a["log_loss"], a["rps"],
            100 * b["favourite_won"], b["log_loss"], b["rps"]))
        every += ours
    print("\nWhen the model said...   it happened")
    for band in reliability(every):
        print("  %3.0f%% (%4d forecasts)    %3.0f%%" % (100 * band["said"], band["count"], 100 * band["happened"]))


if __name__ == "__main__":
    main()
