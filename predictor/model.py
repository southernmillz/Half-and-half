"""The prediction model: a time-weighted Dixon-Coles model.

Every club gets an attack rating and a defence rating. Two ratings plus home
advantage give the goals each side should score, and those give a probability
for every scoreline.

Four things are added to the textbook version:
  * recent matches count for more than old ones (half_life_days)
  * ratings are pulled towards average until there is evidence (shrinkage), and
    clubs that were not in the league last season start below average
  * where expected goals (xG) are known, the model learns from a mix of goals
    scored and xG, because xG is less affected by luck (xg_weight)
  * a match's total goals are pulled towards the usual total, because the model
    is too sure of itself about high and low scores (goal_trust)

Each league has a model of its own. Clubs from different leagues rarely meet, so
the Champions League is predicted from all six competitions fitted together.
"""

from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np

from .leagues import CHAMPIONS_LEAGUE

MAX_GOALS = 10


@dataclass
class Settings:
    # Chosen on seasons up to 2024/25 only, so 2025/26 onwards is a fair test. The first
    # five were chosen on the Premier League and then worked as well in the other leagues.
    half_life_days: float = 240.0   # a match this old counts half as much
    shrinkage: float = 8.0          # higher keeps clubs closer to average
    newcomer_penalty: float = 0.3   # how far below average new clubs start
    xg_weight: float = 0.7          # 0 learns from goals only, 1 from xG only
    goal_trust: float = 0.75        # 1 believes the model's total goals, 0 ignores it
    # Only for the Champions League.
    european_half_life_days: float = 500.0  # there are few European matches, so they count for longer
    outsider_penalty: float = 0.2   # how far below average clubs from other leagues start
    window_days: float = 1100.0     # older matches are left out, which only saves time


@dataclass
class Model:
    base: float
    home_advantage: float
    rho: float
    attack: dict
    defence: dict
    matches_used: int
    params: np.ndarray = field(repr=False)
    usual_goals: float = 0.0
    goal_trust: float = 1.0

    def expected_goals(self, home, away):
        """Goals each side should score, on average, in this fixture."""
        h = np.exp(self.base + self.home_advantage + self.attack[home] - self.defence[away])
        a = np.exp(self.base + self.attack[away] - self.defence[home])
        # Move the total towards the usual total, keeping each side's share of it.
        total = h + a
        wanted = self.usual_goals + self.goal_trust * (total - self.usual_goals)
        return float(h * wanted / total), float(a * wanted / total)

    def score_grid(self, home, away):
        """Probability of every scoreline. grid[2, 1] is a 2-1 home win."""
        h, a = self.expected_goals(home, away)
        return score_grid(h, a, self.rho)


def score_grid(home_goals, away_goals, rho):
    goals = np.arange(MAX_GOALS + 1)
    log_factorial = np.concatenate([[0.0], np.cumsum(np.log(goals[1:]))])
    home = np.exp(goals * np.log(home_goals) - home_goals - log_factorial)
    away = np.exp(goals * np.log(away_goals) - away_goals - log_factorial)
    grid = np.outer(home, away)
    # Dixon and Coles: low scores are not quite independent of each other.
    grid[0, 0] *= 1 - home_goals * away_goals * rho
    grid[0, 1] *= 1 + home_goals * rho
    grid[1, 0] *= 1 + away_goals * rho
    grid[1, 1] *= 1 - rho
    grid = np.clip(grid, 0, None)
    return grid / grid.sum()


def outcome_probabilities(grid):
    """Home win, draw, away win."""
    return float(np.tril(grid, -1).sum()), float(np.trace(grid)), float(np.triu(grid, 1).sum())


def training_matches(league, everything):
    """What a league's model learns from: its own matches, or for the Champions League all of them."""
    if league == CHAMPIONS_LEAGUE:
        return [m for matches in everything.values() for m in matches]
    return everything[league]


def fit(matches, as_of, settings=None, start=None, league=None):
    """Fit the model on every finished match that kicked off before `as_of`.

    `matches` is a list of dicts as produced by predictor.data. They may come from
    several competitions. A club then has the same ratings in all of them, while each
    competition keeps its own usual number of goals and home advantage. `league` says
    which one is being predicted. `start` can be a model fitted a few days earlier,
    which only makes fitting faster.
    """
    settings = settings or Settings()
    competitions = sorted({m["league"] for m in matches})
    league = league or competitions[0]
    known = [m for m in matches if m["home_goals"] is not None and m["kickoff"] < as_of]
    if len(competitions) > 1:
        oldest = as_of - timedelta(days=settings.window_days)
        known = [m for m in known if m["kickoff"] > oldest]
    if not any(m["league"] == league for m in known):
        raise ValueError("No finished matches before %s, so there is nothing to learn from." % as_of)

    # Every club gets a rating, including ones that have not played yet.
    clubs = sorted({c for m in (known + [m for m in matches if m["league"] == league]) for c in (m["home"], m["away"])})
    index = {c: i for i, c in enumerate(clubs)}
    n, k = len(clubs), len(competitions)

    where = np.array([competitions.index(m["league"]) for m in known])
    here = where == competitions.index(league)
    home = np.array([index[m["home"]] for m in known])
    away = np.array([index[m["away"]] for m in known])
    goals_h = np.array([m["home_goals"] for m in known], float)
    goals_a = np.array([m["away_goals"] for m in known], float)
    age = np.array([(as_of - m["kickoff"]).total_seconds() / 86400 for m in known])
    half_life = np.array([settings.half_life_days if competitions[i] != CHAMPIONS_LEAGUE
                          else settings.european_half_life_days for i in where])
    weight = 0.5 ** (age / half_life)

    # What the ratings learn from: goals, mixed with xG where it is known.
    has_xg = np.array([m["home_xg"] is not None and m["away_xg"] is not None for m in known])
    xg_h = np.array([m["home_xg"] if ok else 0.0 for m, ok in zip(known, has_xg)], float)
    xg_a = np.array([m["away_xg"] if ok else 0.0 for m, ok in zip(known, has_xg)], float)
    mix = settings.xg_weight * has_xg
    y = np.concatenate([(1 - mix) * goals_h + mix * xg_h, (1 - mix) * goals_a + mix * xg_a])
    w = np.concatenate([weight, weight])

    # Parameters: a base rate and a home advantage for each competition, then an attack
    # and a defence for each club. Every match gives two rows, one for each side's goals,
    # and a row only involves four parameters: `column` says which, `sign` how.
    size = 2 * k + 2 * n
    one = np.ones(len(known))
    column = np.concatenate([np.stack([where, k + where, 2 * k + home, 2 * k + n + away], axis=1),
                             np.stack([where, k + where, 2 * k + away, 2 * k + n + home], axis=1)])
    sign = np.concatenate([np.stack([one, one, one, -one], axis=1), np.stack([one, 0 * one, one, -one], axis=1)])

    prior = np.zeros(size)
    prior[:k], prior[k:2 * k] = np.log(1.3), 0.2
    for club, below in _below_average(matches, as_of, settings).items():
        if club in index:
            prior[2 * k + index[club]] = prior[2 * k + n + index[club]] = -below
    penalty = np.full(size, float(settings.shrinkage))
    penalty[:2 * k] = 0.01

    params = prior.copy()
    if start is not None and list(start.attack) == clubs and len(start.params) == size:
        params = start.params.copy()

    # Newton's method. The problem is convex, so this settles in a few steps.
    for _ in range(50):
        rate = np.exp((params[column] * sign).sum(axis=1))
        gradient = np.bincount(column.ravel(), ((w * (rate - y))[:, None] * sign).ravel(), size) + penalty * (params - prior)
        hessian = sum(np.bincount(column[:, i] * size + column[:, j], w * rate * sign[:, i] * sign[:, j], size * size)
                      for i in range(4) for j in range(4)).reshape(size, size)
        hessian[np.diag_indices(size)] += penalty
        step = np.linalg.solve(hessian, gradient)
        largest = np.abs(step).max()
        params -= step * min(1.0, 1.0 / largest) if largest > 0 else step
        if largest < 1e-8:
            break
    else:
        raise RuntimeError("The model did not settle. Check the match data for mistakes.")

    base, advantage = params[competitions.index(league)], params[k + competitions.index(league)]
    attack, defence = params[2 * k:2 * k + n], params[2 * k + n:]
    rate_h = np.exp(base + advantage + attack[home] - defence[away])[here]
    rate_a = np.exp(base + attack[away] - defence[home])[here]
    weight = weight[here]

    return Model(
        base=float(base),
        home_advantage=float(advantage),
        rho=_fit_rho(goals_h[here], goals_a[here], rate_h, rate_a, weight),
        attack={c: float(attack[i]) for c, i in index.items()},
        defence={c: float(defence[i]) for c, i in index.items()},
        matches_used=len(known),
        params=params,
        usual_goals=float((weight * (rate_h + rate_a)).sum() / weight.sum()),
        goal_trust=settings.goal_trust,
    )


def _below_average(matches, as_of, settings):
    """Clubs that start below average, and by how much: those that have just come up
    into their league, and those from countries whose league is not in the data."""
    by_league = {}
    for m in matches:
        by_league.setdefault(m["league"], []).append(m)
    european = by_league.pop(CHAMPIONS_LEAGUE, [])
    if not by_league:
        return {}
    at_home = {c for some in by_league.values() for m in some for c in (m["home"], m["away"])}
    below = {c: settings.outsider_penalty for m in european for c in (m["home"], m["away"]) if c not in at_home}
    for some in by_league.values():
        # The season being predicted: the next one with a match still to come.
        season = min((m["season"] for m in some if m["kickoff"] >= as_of), default=max(m["season"] for m in some))
        below.update({c: settings.newcomer_penalty for c in _newcomers(some, season)})
    return below


def _newcomers(matches, season):
    """Clubs in this season's league that were not in it last season."""
    earlier = sorted({m["season"] for m in matches if m["season"] < season})
    if not earlier:
        return set()
    now = {c for m in matches if m["season"] == season for c in (m["home"], m["away"])}
    before = {c for m in matches if m["season"] == earlier[-1] for c in (m["home"], m["away"])}
    return now - before


def _fit_rho(goals_h, goals_a, rate_h, rate_a, weight):
    """Find the low-score correction that best explains 0-0, 1-0, 0-1 and 1-1."""
    nil_nil = (goals_h == 0) & (goals_a == 0)
    nil_one = (goals_h == 0) & (goals_a == 1)
    one_nil = (goals_h == 1) & (goals_a == 0)
    one_one = (goals_h == 1) & (goals_a == 1)

    def score(rho):
        tau = np.ones_like(rate_h)
        tau[nil_nil] = 1 - rate_h[nil_nil] * rate_a[nil_nil] * rho
        tau[nil_one] = 1 + rate_h[nil_one] * rho
        tau[one_nil] = 1 + rate_a[one_nil] * rho
        tau[one_one] = 1 - rho
        if (tau <= 0).any():
            return -np.inf
        return float((weight * np.log(tau)).sum())

    options = np.linspace(-0.2, 0.2, 401)
    return float(options[int(np.argmax([score(r) for r in options]))])
