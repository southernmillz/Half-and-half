"""Run with: python -m unittest. GitHub also runs them whenever the code changes."""

import io
import json
import re
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import numpy as np

from predictor import absences, backtest, data, model, open_matchday, players, premier_league, scoring, tips, update
from predictor.leagues import CHAMPIONS_LEAGUE, LEAGUES, PREMIER_LEAGUE, round_name

UTC = timezone.utc


def when(text):
    return data.parse_time(text)


# A team sheet in open-matchday's format, in a 4-2-3-1 with players 1 to 11 of a club and substitutes from 12 on.
SHEET_HEAD = ("gw,date,home,away,team,side,player_id,name,position,starter,minutes,goals,assists,shots,sot,"
              "fouls_committed,fouls_suffered,yellow,red,own_goals,saves,goals_conceded,shots_faced\n")
PLACES = ["G", "LB", "CD-L", "CD-R", "RB", "LM", "RM", "AM-L", "AM", "AM-R", "F"]


def sheet(day, home, away, side, club, out=(), subs=(), week=1, **special):
    """`club` is a number that starts its players' numbers. Everyone in `out` is replaced by the next substitute
    on the bench. `special` maps players such as p11 to their statistics."""
    bench, rows = iter(range(12, 20)), []
    for number, place in enumerate(PLACES, 1):
        rows.append((next(bench) if number in out else number, place, 1, 90))
    rows += [(number, "SUB", 0, minutes) for number, minutes in subs]
    lines = []
    for number, place, starter, minutes in rows:
        numbers = dict(dict(minutes=minutes, goals=0, assists=0, shots=1 if place == "F" else 0, sot=0, fouls_committed=0, fouls_suffered=0,
                            yellow=0, red=0, own_goals=0, saves=2 if place == "G" else 0, goals_conceded=0, shots_faced=0), **special.get("p%d" % number, {}))
        lines.append(",".join(map(str, [week, day, home, away, home if side == "H" else away, side, club * 100 + number,
                                        "First Last%d" % number, place, starter, *numbers.values()])))
    return lines


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matches = data.load_matches(PREMIER_LEAGUE)
        cls.now = when("2025-12-01T00:00Z")
        cls.fitted = model.fit(cls.matches, cls.now)

    def test_probabilities_add_up(self):
        grid = self.fitted.score_grid("Arsenal", "Liverpool")
        self.assertAlmostEqual(grid.sum(), 1)
        self.assertAlmostEqual(sum(model.outcome_probabilities(grid)), 1)
        self.assertTrue((grid >= 0).all())

    def test_first_number_is_the_home_side(self):
        # 3 expected goals against 0.5 must come out as a likely home win.
        home, _, away = model.outcome_probabilities(model.score_grid(3.0, 0.5, 0.0))
        self.assertGreater(home, 0.8)
        self.assertLess(away, 0.1)

    def test_home_advantage_is_sensible(self):
        self.assertTrue(1.05 < np.exp(self.fitted.home_advantage) < 1.5)

    def test_future_results_are_never_used(self):
        changed = [dict(m) for m in self.matches]
        for m in changed:
            if m["kickoff"] >= self.now and m["home_goals"] is not None:
                m["home_goals"], m["away_goals"] = 9, 0
                m["home_xg"], m["away_xg"] = 9.0, 0.0
        again = model.fit(changed, self.now)
        self.assertEqual(self.fitted.attack, again.attack)
        self.assertEqual(self.fitted.rho, again.rho)

    def test_replay_hides_results_from_the_same_day(self):
        day = when("2025-11-29T00:00Z").date()
        def predictions(matches):
            return [p for m, p, _ in backtest.replay(matches, ["2025-26"]) if m["kickoff"].date() == day]
        short = [m for m in self.matches if m["kickoff"].date() <= day]
        changed = [dict(m) for m in short]
        for m in changed:
            if m["kickoff"].date() == day:
                m["home_goals"], m["away_goals"] = 0, 7
        self.assertTrue(predictions(short))
        self.assertEqual(predictions(short), predictions(changed))

    def test_promoted_clubs_start_below_average(self):
        # The day before the 2026/27 season, when none of them had played.
        fitted = model.fit(self.matches, when("2026-08-20T00:00Z"))
        self.assertLess(fitted.attack["Hull City"], -0.2)
        self.assertLess(fitted.defence["Hull City"], -0.2)

    def test_the_champions_league_learns_from_every_league(self):
        everything = data.load_everything()
        lessons = model.training_matches(CHAMPIONS_LEAGUE, everything)
        # The day before the 2026/27 league phase began.
        day = when("2026-09-08T00:00Z")
        fitted = model.fit(lessons, day, league=CHAMPIONS_LEAGUE)
        self.assertGreater(fitted.matches_used, 5000)
        # Sabah had never played in it, and their own league is not in the data.
        self.assertAlmostEqual(fitted.attack["Sabah"], -0.2)
        home, _, away = model.outcome_probabilities(fitted.score_grid("Real Madrid", "Sabah"))
        self.assertGreater(home, 5 * away)
        # Later results in any league must not matter.
        changed = [dict(m, home_goals=9, away_goals=0) if m["kickoff"] >= day and m["home_goals"] is not None else m for m in lessons]
        self.assertEqual(fitted.attack, model.fit(changed, day, league=CHAMPIONS_LEAGUE).attack)


class UpdateTests(unittest.TestCase):
    """Runs the daily job in a temporary folder with made-up downloads."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        # Real past results to learn from, cut short for speed, in three of the competitions.
        past = {league: data.load_matches(league) for league in (PREMIER_LEAGUE, "la-liga", CHAMPIONS_LEAGUE)}
        some = mock.patch.dict(LEAGUES, {league: LEAGUES[league] for league in past}, clear=True)
        some.start()
        self.addCleanup(some.stop)
        for module, name, value in [(data, "MATCH_DIR", root / "matches"),
                                    (data, "CUP_DIR", root / "cups"),
                                    (players, "PLAYER_DIR", root / "players"),
                                    (scoring, "GOAL_DIR", root / "goals"),
                                    (players, "SITE_CLUBS", root / "site" / "clubs"),
                                    (tips, "COMBINATIONS", root / "combinations.csv"),
                                    (tips, "FEATURED", root / "featured.csv"),
                                    (tips, "SITE_TIPS", root / "site" / "tips.json"),
                                    (update, "LEDGER", root / "ledger.csv"),
                                    (update, "SITE_DATA", root / "site")]:
            patch = mock.patch.object(module, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        for league, matches in past.items():
            for season, last in (("2023-24", 0), ("2024-25", -30), ("2025-26", -30)):
                data.save_season(league, season, [m for m in matches if m["season"] == season][last:])
        self.clubs = ["Arsenal", "Chelsea", "Everton", "Fulham"]
        self.start = datetime(2027, 8, 14, 14, tzinfo=UTC)
        self.results = {}
        self.moved = {}           # match -> its new kick-off, or None while there is no new date
        self.cup_ties = []        # (kick-off, club number)
        self.injured = {}         # gameweek -> players ruled out
        self.transfers = {}       # player -> club number he has moved to
        self.players_offline = False
        self.la_liga = None       # {"fixtures": rows, "results": rows} once its season is out
        self.unavailable = ()     # parts of addresses that do not answer

    def squad(self, club):
        """Fourteen made-up players for club number `club`: 2 keepers, 5 defenders, 5 midfielders, 2 forwards."""
        positions = ["Goalkeeper"] * 2 + ["Defender"] * 5 + ["Midfielder"] * 5 + ["Forward"] * 2
        return [(club * 100 + i, position) for i, position in enumerate(positions)]

    def starters(self, club):
        return [p for p, _ in self.squad(club) if p % 100 not in (1, 6, 13)]

    def player_file(self, week, name):
        everyone = [(p, position, c) for c in range(len(self.clubs)) for p, position in self.squad(c)]
        everyone += [(10000 + i, "Midfielder", 0) for i in range(200)]  # enough to look like a full list
        if name == "players":
            return "player_id,first_name,second_name,web_name,team_code,position\n" + "".join(
                "%d,First%d,Last%d,P%d,%d,%s\n" % (p, p, p, p, self.transfers.get(p, c) if week is None else c, position)
                for p, position, c in everyone)
        if name == "playerstats":
            newest = max(self.results, default=-1) + 1
            if week > max(newest, 1):
                return "id,status,chance_of_playing_next_round,news,yellow_cards,red_cards\n"
            out = self.injured.get(week, ())
            return "id,status,chance_of_playing_next_round,news,yellow_cards,red_cards,now_cost\n" + "".join(
                "%d,%s,%s,%s,1,0,4.5\n" % ((p, "i", "0.0", "Knee injury - Expected back 5 Sep") if p in out else (p, "a", "", ""))
                for p, _, _ in everyone)
        lines = ["player_id,match_id,start_min,minutes_played,goals,assists,xg,xa,tackles_won,saves,accurate_passes,gk_accurate_passes"]
        for i, h, a, _ in self.fixtures():
            if i + 1 == week and i in self.results:
                for club in (self.clubs.index(h), self.clubs.index(a)):
                    for p in self.starters(club):
                        star, keeper = p % 100 == 12, p % 100 == 0  # the first forward makes the most chances
                        lines.append("%d,m%d,0,90,0,0,%s,0.1,2,%s,%s,%s" % (
                            p, i, "0.9" if star else "", "3" if keeper else "", "" if keeper else "30", "20" if keeper else ""))
        return "\n".join(lines) + "\n"

    def fixtures(self):
        pairs = [(h, a) for h in self.clubs for a in self.clubs if h != a]
        return [(i, h, a, self.start + timedelta(days=7 * i)) for i, (h, a) in enumerate(pairs)]

    def site(self, url):
        """Stands in for the internet."""
        if any(part in url for part in self.unavailable):
            raise data.SourceUnavailable("No answer from " + url)
        spain = re.search(r"/ESP_(1_la-liga|CUP_copa-del-rey)/(fixtures|results|players)_2728\.csv$", url)
        if spain and self.la_liga:
            rows = self.la_liga.get(spain[2], ()) if "la-liga" in spain[1] else self.la_liga.get("copa_" + spain[2], ())
            return (SHEET_HEAD if spain[2] == "players" else "gw,date,time,home,away,ft_home,ft_away\n") + "".join(row + "\n" for row in rows)
        if url.endswith("2027-2028/teams.csv"):
            return "code,name,short_name\n" + "".join("%d,%s,%s\n" % (i, c, c[:3].upper()) for i, c in enumerate(self.clubs))
        week = re.search(r"/2027-2028/By%20Gameweek/GW(\d+)/(\w+)\.csv$", url)
        if url.endswith("2027-2028/players.csv") or (week and week[2] != "matches"):
            if self.players_offline:
                raise data.SourceUnavailable("Player files are down")
            return self.player_file(int(week[1]) if week else None, week[2] if week else "players")
        if week:  # one match in each gameweek
            lines = ["match_id,tournament,kickoff_time,home_team,away_team,home_score,away_score,finished,home_expected_goals_xg,away_expected_goals_xg"]
            for i, h, a, kickoff in self.fixtures():
                if i + 1 != int(week[1]):
                    continue
                done, kickoff = self.results.get(i), self.moved.get(i, kickoff)
                lines.append("m%d,prem,%s,%d.0,%d.0,%s,%s,%s,," % (
                    i, kickoff.strftime("%Y-%m-%dT%H:%M:%S") if kickoff else "", self.clubs.index(h), self.clubs.index(a),
                    done[0] if done else "", done[1] if done else "", bool(done)))
            for n, (kickoff, club) in enumerate(self.cup_ties):
                if int(week[1]) == 1:
                    lines.append("c%d,efl-cup,%s,%d.0,,,,True,," % (n, kickoff.strftime("%Y-%m-%dT%H:%M:%S"), club))
            return "\n".join(lines) + "\n"
        raise data.NotPublished(url)

    def club_page(self, name, league=PREMIER_LEAGUE):
        return json.loads((players.SITE_CLUBS / league / (name + ".json")).read_text(encoding="utf-8"))

    def page(self, league=PREMIER_LEAGUE):
        return json.loads((update.SITE_DATA / (league + ".json")).read_text(encoding="utf-8"))

    def run_job(self, now, get=None):
        """Run the daily job. Returns the Premier League's page, and keeps what was printed."""
        with mock.patch("builtins.print") as printed:
            update.run(now=now, get=get or self.site)
        self.printed = "\n".join(" ".join(map(str, call.args)) for call in printed.call_args_list)
        return self.page()

    def test_forecasts_freeze_at_kick_off(self):
        self.results = {0: (1, 0)}
        first_kickoff = self.fixtures()[1][3]
        self.run_job(first_kickoff - timedelta(hours=2))
        key = PREMIER_LEAGUE, "2027-28", "Arsenal", "Everton", False
        before = update.load_ledger()[key]
        self.assertEqual(before["kind"], "live")
        self.assertLess(before["made_at"], before["kickoff"])

        self.results = {0: (1, 0), 1: (0, 6)}
        self.run_job(first_kickoff + timedelta(hours=5))
        after = update.load_ledger()
        self.assertEqual(before, after[key])
        # A match still to come does learn from the new result.
        later = PREMIER_LEAGUE, "2027-28", "Arsenal", "Fulham", False
        self.assertGreater(after[later]["made_at"], before["made_at"])

    def test_matches_missed_by_the_job_are_marked_as_replays(self):
        self.results = {0: (2, 1), 1: (0, 0)}
        page = self.run_job(self.fixtures()[2][3] - timedelta(hours=1))
        kinds = [m["kind"] for m in page["matches"]][:3]
        self.assertEqual(kinds, ["replay", "replay", "live"])

    def test_a_club_nobody_has_heard_of(self):
        self.clubs = ["Arsenal", "Chelsea", "Everton", "Barnsley"]
        self.results = {0: (1, 1)}
        page = self.run_job(self.fixtures()[1][3] - timedelta(hours=1))
        self.assertEqual(page["clubs"]["Barnsley"]["code"], "BAR")

    def test_a_download_with_fewer_results_is_refused(self):
        self.results = {0: (1, 0), 1: (2, 2)}
        now = self.fixtures()[2][3]
        self.run_job(now)
        self.results = {0: (1, 0)}
        page = self.run_job(now)
        self.assertIn("looks incomplete", self.printed)
        self.assertEqual([m["score"] for m in page["matches"][:2]], [[1, 0], [2, 2]])

    def test_summer_before_fixtures_are_out(self):
        self.results = {i: (1, 0) for i, *_ in self.fixtures()}
        self.run_job(self.fixtures()[-1][3] + timedelta(days=1))
        page = self.run_job(datetime(2028, 7, 5, tzinfo=UTC))
        self.assertEqual(page["season"], "2027-28")

    def test_a_source_that_fails_does_not_stop_the_others(self):
        self.results = {0: (1, 0)}
        self.la_liga = {"fixtures": ["2,2027-08-22,20:00,Getafe CF,FC Barcelona,,"], "results": ["1,2027-08-15,20:00,FC Barcelona,Getafe CF,2,0"]}
        now = self.fixtures()[1][3] - timedelta(hours=1)
        self.run_job(now)

        self.results[1] = (2, 2)
        self.unavailable = ["ESP_1_la-liga"]
        page = self.run_job(now + timedelta(hours=8))
        self.assertIn("::warning::La Liga was not updated", self.printed)
        self.assertEqual(page["matches"][1]["score"], [2, 2])
        self.assertEqual([m["score"] for m in self.page("la-liga")["matches"]], [[2, 0], None])

    def test_files_that_vanish_mid_season_are_noticed(self):
        self.results = {0: (1, 0)}
        now = self.fixtures()[1][3]
        self.run_job(now)
        def gone(url):
            raise data.NotPublished(url)
        page = self.run_job(now + timedelta(days=1), gone)
        self.assertIn("moved or removed", self.printed)
        self.assertEqual((page["season"], page["matches"][0]["score"]), ("2027-28", [1, 0]))

    def test_nothing_changes_when_every_source_fails(self):
        self.results = {0: (1, 0)}
        self.run_job(self.fixtures()[1][3])
        saved = self.page()
        self.unavailable = ["http"]
        with self.assertRaises(data.SourceUnavailable):
            self.run_job(self.fixtures()[2][3])
        self.assertEqual(self.page(), saved)

    def test_missing_results_are_noticed(self):
        self.results = {0: (1, 0)}
        self.run_job(self.fixtures()[1][3])
        self.assertEqual(update.overdue(self.fixtures()[1][3]), {})
        self.assertEqual({league: len(late) for league, late in update.overdue(self.fixtures()[6][3]).items()}, {PREMIER_LEAGUE: 5})

    def test_likely_lineup_leaves_out_the_injured(self):
        # Arsenal (club 0) play the first three matches and the seventh.
        self.results = {i: (1, 0) for i in range(6)}
        now = self.fixtures()[6][3] - timedelta(days=2)
        self.run_job(now)
        usual = self.club_page("arsenal")["lineup"]
        self.assertEqual(sorted(usual), sorted(self.starters(0)))

        self.injured = {6: [12, 0]}  # the best forward and the keeper
        page = self.run_job(now)
        club = self.club_page("arsenal")
        self.assertNotIn(12, club["lineup"])
        self.assertNotIn(0, club["lineup"])
        self.assertEqual(club["lineup"][0], 1)  # the reserve keeper steps in, though he has never played
        self.assertEqual(len(set(club["lineup"])), 11)
        self.assertEqual(page["clubs"]["Arsenal"]["without"], ["P12", "P0"])
        note = [p["note"] for p in club["players"] if p["id"] == 12][0]
        self.assertEqual(note, "Knee injury, expected back 5 Sep")

    def test_the_best_forward_is_the_key_player(self):
        self.results = {i: (1, 0) for i in range(6)}
        self.run_job(self.fixtures()[6][3] - timedelta(days=2))
        people = self.club_page("arsenal")["players"]
        self.assertEqual((people[0]["id"], people[0]["key"]), (12, 100))
        self.assertGreater(people[0]["shares"][0], 0.4)

    def test_rest_counts_cup_matches(self):
        self.results = {0: (1, 0)}
        third = self.fixtures()[2][3]  # Arsenal's third match, a week after their second
        self.cup_ties = [(third - timedelta(days=3), 0)]
        page = self.run_job(self.start + timedelta(days=1))
        match = page["matches"][2]
        self.assertEqual((match["home"], match["away"]), ("Arsenal", "Fulham"))
        self.assertEqual(match["rest"], [3, None])  # Fulham have not played yet
        self.assertEqual(match["busy"], [3, None])

    def test_a_transfer_does_not_rewrite_old_matches(self):
        self.results = {i: (1, 0) for i in range(6)}
        now = self.fixtures()[6][3] + timedelta(days=30)
        self.run_job(now)
        self.transfers = {12: 1}  # Arsenal's forward joins Chelsea
        self.run_job(now + timedelta(days=1))
        old, new = self.club_page("arsenal"), self.club_page("chelsea")
        self.assertEqual([p["status"] for p in old["players"] if p["id"] == 12], ["left"])
        self.assertEqual(len(old["log"]["12"]), 4)
        self.assertIn(12, [p["id"] for p in new["players"]])
        self.assertNotIn(12, old["lineup"])

    def test_keepers_passes_come_from_their_own_column(self):
        self.results = {0: (1, 0)}
        self.run_job(self.fixtures()[1][3] - timedelta(days=1))
        club = self.club_page("arsenal")
        passes = club["stats"].index("passes")
        self.assertEqual((club["log"]["0"][0][passes], club["log"]["12"][0][passes]), (20, 30))

    def test_forecasts_go_on_without_player_data(self):
        self.results = {0: (1, 0)}
        self.players_offline = True
        page = self.run_job(self.fixtures()[1][3] - timedelta(hours=1))
        self.assertEqual(len(page["matches"]), 12)
        self.assertNotIn("team_news", page)

    def test_a_fault_in_team_news_never_stops_the_forecasts(self):
        self.results = {0: (1, 0)}
        now = self.fixtures()[1][3] - timedelta(hours=1)
        for broken in ("load_all", "key_scores"):
            with mock.patch.object(players, broken, side_effect=RuntimeError("something new")):
                page = self.run_job(now)
            self.assertEqual(len(page["matches"]), 12)
            self.assertNotIn("team_news", page)
            self.assertIn("left out", self.printed)
        self.assertIn("team_news", self.run_job(now))
        self.assertNotIn("::warning::", self.printed)

    def test_past_meetings(self):
        def played(league, day, home, away, *score):
            goals = score or (None, None)
            return {"league": league, "season": data.season_for(when(day)), "kickoff": when(day), "home": home, "away": away,
                    "home_goals": goals[0], "away_goals": goals[1]}
        current = [played(PREMIER_LEAGUE, "2027-08-14", "Chelsea", "Arsenal", 0, 0), played(PREMIER_LEAGUE, "2027-12-14", "Arsenal", "Chelsea"),
                   played(PREMIER_LEAGUE, "2027-08-21", "Everton", "Arsenal")]
        everything = {PREMIER_LEAGUE: [played(PREMIER_LEAGUE, "2025-09-01", "Arsenal", "Chelsea", 2, 1),
                                       played(PREMIER_LEAGUE, "2025-09-08", "Fulham", "Chelsea", 3, 3)] + current,
                      CHAMPIONS_LEAGUE: [played(CHAMPIONS_LEAGUE, "2026-04-08", "Chelsea", "Arsenal", 1, 4)]}
        self.assertEqual(update.past_meetings(PREMIER_LEAGUE, current, everything), {"since": "2025", "pairs": {"Arsenal|Chelsea": [
            ["2027-08-14", 1, 0, 0], ["2026-04-08", 1, 1, 4, "Champions League"], ["2025-09-01", 0, 2, 1]]}})

    def test_when_clubs_score(self):
        self.assertEqual([scoring.band(minute) for minute in (1, 10, 11, 45, 47, 50, 51, 90, 91, 120)], [0, 0, 1, 4, 4, 4, 5, 8, 9, 9])
        first = {"league": PREMIER_LEAGUE, "kickoff": when("2027-08-14T14:00Z"), "home": "Arsenal", "away": "Chelsea", "home_goals": 3, "away_goals": 1}
        second = dict(first, home="Chelsea", away="Arsenal", home_goals=2, away_goals=0)
        later = dict(first, home="Everton", away="Arsenal", home_goals=None, away_goals=None)
        page = {"clubs": {club: {} for club in ("Arsenal", "Chelsea", "Everton")}}
        found = {data.key(first): ([1, 1], [[47, 88], [3]]), data.key(second): (None, [[45, 46], []])}
        scoring.add_to_page(page, [first, second, later], found)
        self.assertEqual(page["clubs"], {
            "Arsenal": {"scoring": {"goals": 3, "halves": [1, 2], "bands": [0, 0, 0, 0, 1, 0, 0, 0, 1, 0]}},
            "Chelsea": {"scoring": {"goals": 3, "halves": [2, 1], "bands": [1, 0, 0, 0, 2, 0, 0, 0, 0, 0]}},
            "Everton": {}})

    def test_forecasts_go_on_without_goal_minutes(self):
        self.results = {0: (1, 0)}
        self.unavailable = ("/goals_",)
        page = self.run_job(self.fixtures()[1][3] - timedelta(hours=1))
        self.assertIn("goal minutes were not updated", self.printed)
        self.assertEqual(len(page["matches"]), 12)
        self.assertNotIn("scoring", page["clubs"]["Arsenal"])
        self.unavailable = ()
        with mock.patch.object(scoring, "add_to_page", side_effect=RuntimeError("something new")):
            self.assertEqual(len(self.run_job(self.fixtures()[1][3] - timedelta(hours=1))["matches"]), 12)
        self.assertIn("left out", self.printed)

    def test_a_fault_in_past_meetings_never_stops_the_forecasts(self):
        with mock.patch.object(update, "past_meetings", side_effect=RuntimeError("something new")):
            page = self.run_job(self.fixtures()[0][3] - timedelta(hours=1))
        self.assertEqual(len(page["matches"]), 12)
        self.assertIsNone(page["meetings"])
        self.assertIn("left out", self.printed)

    def test_a_wrong_score_is_corrected(self):
        self.results = {0: (0, 1)}
        real = self.site
        def with_second_source(url):
            if url.startswith(premier_league.OPENFOOTBALL):
                return json.dumps({"matches": [{"team1": "Arsenal FC", "team2": "Chelsea FC", "score": {"ft": [1, 2]}}]})
            return real(url)
        def with_a_third(url):
            if "ENG_1_premier-league/results" in url:
                return "gw,date,time,home,away,ft_home,ft_away\n1,2027-08-14,15:00,Arsenal,Chelsea,0,1\n"
            return with_second_source(url)
        self.assertEqual(self.run_job(self.fixtures()[1][3], with_second_source)["matches"][0]["score"], [1, 2])
        # If another source agrees with ours, ours stands.
        self.assertEqual(self.run_job(self.fixtures()[1][3], with_a_third)["matches"][0]["score"], [0, 1])

    # ------------------------------------------------ the daily combinations

    def tips_page(self):
        return json.loads(tips.SITE_TIPS.read_text(encoding="utf-8"))

    def test_combinations_are_fixed_once_and_then_marked(self):
        self.results = {0: (1, 0)}
        day = self.fixtures()[1][3]
        self.run_job(day - timedelta(days=2))
        fixed = tips.COMBINATIONS.read_text()
        recorded = {d["day"]: d for d in self.tips_page()["recorded"]}[day.date().isoformat()]
        self.assertGreaterEqual(len(recorded["combinations"]), 3)
        self.assertTrue(all(c["status"] == "waiting" for c in recorded["combinations"]))

        # A shock result moves the forecasts, but not what was fixed.
        self.results = {0: (0, 9)}
        self.run_job(day - timedelta(hours=1))
        self.assertEqual(tips.COMBINATIONS.read_text(), fixed)

        self.results[1] = (3, 1)
        self.run_job(day + timedelta(hours=5))
        self.assertTrue(tips.COMBINATIONS.read_text().startswith(fixed))
        after = {d["day"]: d for d in self.tips_page()["recorded"]}[day.date().isoformat()]
        self.assertTrue(all(c["status"] in ("won", "lost") for c in after["combinations"]))
        for c in after["combinations"]:
            self.assertEqual(c["status"] == "won", all(p["status"] == "right" for p in c["picks"]))

    def test_featured_are_fixed_once_on_a_day_that_was_already_fixed(self):
        self.results = {0: (1, 0)}
        day = self.fixtures()[1][3]
        self.la_liga = {"results": [], "fixtures": ["1,%s,21:00,FC Barcelona,Getafe CF,," % day.date(), "1,%s,18:30,Real Madrid,Valencia CF,," % day.date()]}
        with mock.patch.object(tips, "make_featured", side_effect=ValueError), mock.patch("builtins.print"):
            self.run_job(day - timedelta(days=2))  # a problem with these stops nothing else
        others = tips.COMBINATIONS.read_text()
        self.assertEqual(self.tips_page()["recorded"][0]["featured"], [])
        self.run_job(day - timedelta(days=1))
        fixed, page = tips.FEATURED.read_text(), self.tips_page()
        self.assertEqual(tips.COMBINATIONS.read_text(), others)
        self.assertEqual([c["kind"] for c in page["recorded"][0]["featured"]], list(tips.FEATURED_KINDS))
        self.assertEqual((page["featured_since"], page["featured_record"]["all"]["waiting"]), (day.date().isoformat(), 3))
        self.results = {0: (0, 9)}
        self.run_job(day - timedelta(hours=1))
        self.assertEqual(tips.FEATURED.read_text(), fixed)

    def test_featured_began_with_the_matches_still_to_come(self):
        day = self.fixtures()[1][3]
        times = ("18:30", "18:30", "20:00", "21:00", "21:00")
        clubs = ("Real Madrid,Valencia CF", "FC Barcelona,Getafe CF", "Sevilla FC,Villarreal CF", "Real Betis,CA Osasuna", "Athletic Club,Girona FC")
        self.la_liga = {"results": [], "fixtures": ["1,%s,%s,%s,," % (day.date(), t, c) for t, c in zip(times, clubs)]}
        self.results = {0: (1, 0)}
        with mock.patch.object(tips, "FIRST_FEATURED", day.date().isoformat()):
            self.run_job(day + timedelta(minutes=30))
            fixed = tips.load(tips.FEATURED)[day.date().isoformat()]
            self.assertEqual([len(one["picks"]) for one in fixed], [5, 5, 5])
            self.assertTrue(all(p["kickoff"] > one["made_at"] for one in fixed for p in one["picks"]))
            self.assertNotIn(day.date().isoformat(), tips.load())  # the others keep to the rule
            saved = tips.FEATURED.read_text()
            self.run_job(day + timedelta(hours=1))
            self.assertEqual(tips.FEATURED.read_text(), saved)

    def test_combinations_are_never_added_late(self):
        self.results = {0: (1, 0)}
        self.run_job(self.fixtures()[1][3] + timedelta(minutes=1))  # the first run comes a minute after kick-off
        self.assertNotIn(self.fixtures()[1][3].date().isoformat(), tips.load())
        self.assertNotIn(self.fixtures()[1][3].date().isoformat(), tips.load(tips.FEATURED))

    def test_a_postponed_match_stops_nothing_and_does_not_count(self):
        self.results = {0: (1, 0)}
        day = self.fixtures()[1][3]
        self.run_job(day - timedelta(days=2))
        fixed = tips.COMBINATIONS.read_text()
        for new_date in (None, day + timedelta(days=30)):  # first without a new date, then with one
            self.moved = {1: new_date}
            self.run_job(day - timedelta(days=1))
            page = self.tips_page()
            self.assertEqual([d["day"] for d in page["recorded"]], [day.date().isoformat()])
            self.assertEqual({c["status"] for c in page["recorded"][0]["combinations"]}, {"void"})
            self.assertEqual((page["record"]["all"]["settled"], page["record"]["all"]["waiting"]), (0, 0))
        self.assertEqual(tips.COMBINATIONS.read_text(), fixed)

    def test_days_before_the_record_are_kept_apart(self):
        self.results = {0: (1, 0), 1: (2, 2)}
        self.run_job(self.fixtures()[2][3] - timedelta(days=1))
        page = self.tips_page()
        self.assertEqual([d["day"] for d in page["practice"]], ["2027-08-21", "2027-08-14"])
        self.assertTrue(all(d["made"] is None for d in page["practice"]))
        self.assertEqual([d["day"] for d in page["recorded"]], ["2027-08-28"])
        self.assertEqual(page["record"]["all"]["settled"], 0)
        # The single predictions too: marked on practice days, but not in the record.
        self.assertTrue(all(p[2] in ("right", "wrong") for d in page["practice"] for m in d["matches"] for p in m["singles"].values()))
        self.assertTrue(all(kind["settled"] == 0 for kind in page["singles_record"].values()))
        self.assertGreaterEqual(page["singles_tested"]["win"]["settled"], 2)

    def test_a_day_mixes_every_competition(self):
        self.results = {0: (1, 0)}
        day = self.fixtures()[1][3]
        self.la_liga = {"results": [], "fixtures": [
            "1,%s,21:00,FC Barcelona,Getafe CF,," % day.date(), "1,%s,18:30,Real Madrid,Valencia CF,," % day.date(),
            "2,2027-08-29,01:00,Getafe CF,Real Madrid,,"]}  # this one has no time yet, so it cannot be tipped
        self.run_job(day - timedelta(days=2))
        page = self.tips_page()
        picks = [p for c in page["recorded"][0]["combinations"] for p in c["picks"]]
        self.assertEqual({p["league"] for p in picks}, {PREMIER_LEAGUE, "la-liga"})
        self.assertEqual({tuple(p[k] for k in ("home", "away")) for p in picks if p["league"] == "la-liga"},
                         {("Barcelona", "Getafe"), ("Real Madrid", "Valencia")})
        self.assertEqual(page["clubs"]["Barcelona"]["code"], "BAR")
        self.assertNotEqual(page["next"], "2027-08-29")


    def test_team_news_in_a_league_without_an_injury_list(self):
        # Barcelona (club 1) play four times. Their striker, number 11, is sent off in the third.
        days = ["2027-08-14", "2027-08-21", "2027-08-28", "2027-09-04", "2027-09-11", "2027-09-18"]
        rivals = ["Getafe CF", "Elche CF", "Valencia CF", "Sevilla FC", "Real Betis", "Celta"]
        def matches(kind, first, last):
            return ["%d,%s,20:00,FC Barcelona,%s,%s" % (i + 1, days[i], rivals[i], "2,0" if kind == "results" else ",") for i in range(first, last)]
        def sheets(last):
            special = {1: {"p5": {"yellow": 1}}, 2: {"p11": {"red": 1}}}
            return [line for i in range(last) for line in sheet(days[i], "FC Barcelona", rivals[i], "H", 1, week=i + 1, **special.get(i, {}))
                    ] + [line for i in range(last) for line in sheet(days[i], "FC Barcelona", rivals[i], "A", i + 2, week=i + 1)]
        self.la_liga = {"fixtures": matches("fixtures", 3, 6), "results": matches("results", 0, 3), "players": sheets(3)}
        now = when("2027-09-01T12:00Z")
        self.run_job(now)
        page, club = self.page("la-liga"), self.club_page("barcelona", "la-liga")
        self.assertEqual({p["id"]: p["note"] for p in club["players"] if p["status"] != "a"}, {111: "Banned after a red card"})
        self.assertEqual(club["lineup"], [])  # only ten others have ever played
        self.assertEqual(page["clubs"]["Barcelona"]["without"], ["First Last11"])
        self.assertEqual(club["players"][0]["id"], 111)  # he takes all their shots
        self.assertFalse(club["injuries"])
        self.assertEqual([m["rest"] for m in page["matches"] if m["home"] == "Barcelona"][3], [7, None])

        # He serves it, number 12 plays instead, and then he gets his place back.
        self.la_liga = {"fixtures": matches("fixtures", 4, 6), "results": matches("results", 0, 4),
                        "players": sheets(3) + sheet(days[3], "FC Barcelona", rivals[3], "H", 1, out=[11], week=4)}
        self.run_job(when("2027-09-08T12:00Z"))
        club = self.club_page("barcelona", "la-liga")
        self.assertEqual({p["status"] for p in club["players"]}, {"a"})
        self.assertEqual(sorted(club["lineup"]), [101 + i for i in range(11)])

        # A download that has lost most of its rows is refused, and the old team news stays.
        self.la_liga["players"] = sheets(1)
        self.run_job(when("2027-09-08T18:00Z"))
        self.assertIn("La Liga team news was not updated", self.printed)
        self.assertEqual(self.club_page("barcelona", "la-liga"), club)

    def test_a_cup_match_shows_that_a_player_is_fit(self):
        days = ["2027-08-14", "2027-08-21", "2027-08-28", "2027-09-04"]
        rivals = ["Getafe CF", "Elche CF", "Valencia CF", "Sevilla FC", "Real Betis"]
        line = lambda i, score: "%d,%s,20:00,FC Barcelona,%s,%s" % (i + 1, (days + ["2027-09-18"])[i], rivals[i], score)
        self.la_liga = {"fixtures": [line(4, ",")], "results": [line(i, "2,0") for i in range(4)],
                        "players": [row for i in range(4) for row in sheet(days[i], "FC Barcelona", rivals[i], "H", 1, out=[11, 10] if i == 3 else [], week=i + 1)]}
        now = when("2027-09-12T12:00Z")
        self.run_job(now)
        missing = lambda: {p["id"]: p["note"] for p in self.club_page("barcelona", "la-liga")["players"] if p["status"] != "a"}
        self.assertEqual(missing(), {110: "Missed the last league match", 111: "Missed the last league match"})
        # Number 11 plays in the cup, number 10 does not.
        self.la_liga.update(copa_fixtures=[], copa_results=["1,2027-09-08,21:00,CD Mirandés,FC Barcelona,0,1"],
                            copa_players=sheet("2027-09-08", "CD Mirandés", "FC Barcelona", "A", 1, out=[10]))
        self.run_job(now)
        self.assertEqual(missing(), {110: "Missed the last league match"})
        self.assertEqual([m["rest"] for m in self.page("la-liga")["matches"]][-1], [10, None])

    def test_the_job_goes_on_without_the_cups(self):
        self.la_liga = {"fixtures": ["1,2027-08-14,20:00,FC Barcelona,Getafe CF,,"], "results": []}
        self.unavailable = ("CUP", "UEFA")
        self.run_job(when("2027-08-01T12:00Z"))
        self.assertEqual(self.page("la-liga")["season"], "2027-28")
        self.assertIn("copa-del-rey was not updated", self.printed)


class AbsenceTests(unittest.TestCase):
    """Bans and absences, worked out from made-up team sheets."""

    def news(self, league, cards=None, out=None, days=8, cups=(), start="2026-09-12"):
        """A club that plays every Saturday. `cards` and `out` map a match (0 is the first) to players."""
        first, cards, out = when(start + "T19:00Z"), cards or {}, out or {}
        matches = [{"league": league, "season": "2026-27", "gameweek": i + 1, "kickoff": first + timedelta(days=7 * i), "undated": False,
                    "home": "Lyon", "away": "Rival %d" % i, "home_goals": 1, "away_goals": 0} for i in range(days)]
        appearances = [{"gameweek": i + 1, "home": "Lyon", "away": "Rival %d" % i, "club": "Lyon", "player": p, "started": True, "minutes": 90.0,
                        "yellow": float(cards.get(i, {}).get(p) == "yellow"), "red": float(cards.get(i, {}).get(p) == "red")}
                       for i in range(days - 1) for p in range(1, 12) if p not in out.get(i, ())]
        self.days = [m["kickoff"].date() for m in matches]
        histories = {league: players.club_histories(league, appearances, matches)}
        return absences.Absences(histories, {league: matches}, list(cups))

    def banned(self, found, league, player):
        return [i for i, day in enumerate(self.days) if found.ban(league, "Lyon", player, day)]

    def test_a_red_card_costs_the_next_match(self):
        self.assertEqual(self.banned(self.news("serie-a", {2: {5: "red"}}), "serie-a", 5), [3])

    def test_yellow_cards_add_up(self):
        booked = {i: {5: "yellow"} for i in range(7)}
        self.assertEqual(self.banned(self.news("la-liga", booked), "la-liga", 5), [5])
        # Four in the Champions League, and then every second one.
        self.assertEqual(self.banned(self.news(CHAMPIONS_LEAGUE, booked), CHAMPIONS_LEAGUE, 5), [4, 6])
        found = self.news("la-liga", booked)
        self.assertEqual(found.ban("la-liga", "Lyon", 5, self.days[5]), ("m", "Due a ban for his fifth yellow card"))

    def test_french_bans_start_later_and_count_in_the_cup(self):
        booked = {i: {5: "yellow"} for i in range(5)}  # the fifth one on Saturday 10 October
        found = self.news("ligue-1", booked)
        self.assertEqual(str(self.days[4]), "2026-10-10")
        self.assertEqual(self.banned(found, "ligue-1", 5), [6])  # from Tuesday 20 October
        cup = {"kickoff": when("2026-10-21T19:00Z"), "competition": "coupe-de-france", "club": "Lyon", "played": []}
        self.assertEqual(self.banned(self.news("ligue-1", booked, cups=[cup]), "ligue-1", 5), [])
        # Elsewhere the cup makes no difference.
        cup["competition"] = "coppa-italia"
        self.assertEqual(self.banned(self.news("serie-a", booked, cups=[cup]), "serie-a", 5), [5])

    def test_matches_missed(self):
        found = self.news("serie-a", {3: {5: "red"}}, out={4: [5], 5: [5, 6], 6: [6, 7]})
        last = self.days[7]
        self.assertEqual([found.missed("Lyon", p, last) for p in (4, 5, 6, 7)], [0, 0, 2, 1])
        self.assertEqual(found.note("Lyon", 6, last), "Missed the last 2 league matches")
        # Number 5 was banned for one match but missed two.
        self.assertEqual((found.missed("Lyon", 5, self.days[5]), found.missed("Lyon", 5, self.days[6])), (0, 2))
        self.assertEqual(found.note("Lyon", 5, self.days[6]), "Sent off on 3 October and not seen since")
        self.assertEqual(found.out("serie-a", "Lyon", last), {6, 7})

    def test_the_future_is_never_used(self):
        early = self.news("serie-a", {1: {5: "red"}}, out={2: [5], 3: [8]})
        late = self.news("serie-a", {1: {5: "red"}, 5: {9: "red"}}, out={2: [5], 3: [8], 6: [1, 2, 9]})
        for day in self.days[:5]:
            self.assertEqual(early.out("serie-a", "Lyon", day), late.out("serie-a", "Lyon", day))


class NameTests(unittest.TestCase):
    def test_short_names(self):
        names = ["Kylian Mbappé", "Pedri", "Frenkie de Jong", "Iñigo Ruiz de Galarreta", "Kim Min-Jae", "Vinícius Júnior", "Randal Kolo Muani",
                 "José María Giménez", "Virgil van Dijk", "Eric García", "Joan García"]
        self.assertEqual(list(players.short_names(dict(enumerate(names))).values()),
                         ["Mbappé", "Pedri", "De Jong", "Ruiz de Galarreta", "Kim Min-Jae", "Vinícius Júnior", "Kolo Muani", "Giménez", "Van Dijk", "E. García", "J. García"])

    def test_the_same_player_in_two_sources(self):
        def squad(*names):
            return {i: {"club": club, "name": name, "full_name": full} for i, (club, name, full) in enumerate(names)}
        fantasy = squad(("Arsenal", "White", "Benjamin White"), ("Arsenal", "Ødegaard", "Martin Ødegaard"), ("Arsenal", "Gabriel", "Gabriel dos Santos Magalhães"),
                        ("Arsenal", "Jesus", "Gabriel Fernando de Jesus"), ("Chelsea", "Martin", "Martin Odegaard"))
        espn = squad(*(("Arsenal", name, name) for name in ["Ben White", "Martin Odegaard", "Gabriel Magalhães", "Gabriel Jesus", "Somebody Else"]))
        self.assertEqual(players._same_people(espn, fantasy), {0: 0, 1: 1, 2: 2, 3: 3})

    def test_every_club_has_a_plain_address_of_its_own(self):
        addresses = [players.slug(club) for club in data.load_clubs()]
        self.assertEqual(len(addresses), len(set(addresses)))
        for address in addresses:
            self.assertRegex(address, r"^[a-z0-9-]+$")
        self.assertEqual(players.slug("Bodø/Glimt"), "bodo-glimt")


class TipsTests(unittest.TestCase):
    kickoff = when("2027-01-02T15:00Z")

    def day(self, *strengths):
        return [{"league": "la-liga", "home": "Home %d" % i, "away": "Away %d" % i, "kickoff": self.kickoff,
                 "grid": model.score_grid(h, a, -0.1)} for i, (h, a) in enumerate(strengths)]

    def test_picks_come_from_different_matches_when_there_are_enough(self):
        made = tips.make_day(self.day((2.4, 0.7), (1.2, 1.9), (1.4, 1.3), (1.0, 1.0), (1.8, 1.1), (0.9, 2.2)))
        self.assertEqual([c["kind"] for c in made], ["steady", "winners", "goals", "mixed", "long"])
        self.assertEqual([len(c["picks"]) for c in made][:4], [2, 2, 3, 4])
        for c in made:
            self.assertEqual(len({p["home"] for p in c["picks"]}), len(c["picks"]))
            self.assertAlmostEqual(c["chance"], np.prod([p["chance"] for p in c["picks"]]))

    def test_a_long_shot_grows_with_the_day(self):
        def long_shots(strengths, n):
            return [c for c in tips.make_day(self.day(*[strengths] * n)) if c["kind"] == "long"]
        close, one_sided = (1.6, 1.0), (2.6, 0.7)
        self.assertEqual(len(long_shots(close, 3)[0]["picks"]), 3)
        self.assertEqual(len(long_shots(one_sided, 30)[0]["picks"]), tips.MOST_PICKS)
        # It stops as soon as the chance is low enough.
        big_day = long_shots(close, 30)[0]
        self.assertLessEqual(big_day["chance"], tips.LONG_SHOT)
        self.assertGreater(big_day["chance"] / big_day["picks"][0]["chance"], tips.LONG_SHOT)
        # Three clear favourites are no long shot at all.
        self.assertEqual(long_shots(one_sided, 3), [])

    def test_the_unlikely_side_is_never_tipped(self):
        strengths = [(2.4, 0.7), (1.2, 1.9), (0.9, 2.2)]
        for n in (1, 2, 3):
            for c in tips.make_day(self.day(*strengths[:n])):
                for p in c["picks"]:
                    home_is_better = p["home"] == "Home 0"
                    self.assertNotEqual(p["pick"], "away" if home_is_better else "home")
                    self.assertTrue(p["pick"] in tips.WINNERS or p["chance"] > 0.5)

    def test_one_match_is_not_treated_as_two_separate_events(self):
        day = self.day((1.9, 1.2))
        goals = [c for c in tips.make_day(day) if c["kind"] == "goals"][0]
        both = np.logical_and(*[tips.PICKS[p["pick"]][1] for p in goals["picks"]])
        self.assertAlmostEqual(goals["chance"], day[0]["grid"][both].sum())
        self.assertNotAlmostEqual(goals["chance"], np.prod([p["chance"] for p in goals["picks"]]), places=2)

    def marked(self, *results, now=None):
        picks = [{"league": "la-liga", "home": "H%d" % i, "away": "A%d" % i, "kickoff": self.kickoff, "pick": pick, "chance": 0.5}
                 for i, (pick, _, _) in enumerate(results)]
        found = {data.key(p): {
            "kickoff": self.kickoff + timedelta(days=moved), "home_goals": score and score[0], "away_goals": score and score[1]}
            for p, (_, score, moved) in zip(picks, results)}
        one = tips.mark({"kind": "steady", "chance": 0.25, "picks": picks}, found, now)
        return one["status"], [p["status"] for p in one["picks"]]

    def test_marking(self):
        self.assertEqual(self.marked(("home", (2, 1), 0), ("over_2", (2, 1), 0)), ("won", ["right", "right"]))
        self.assertEqual(self.marked(("home", (2, 2), 0), ("home_or_draw", (2, 2), 0)), ("lost", ["wrong", "right"]))
        self.assertEqual(self.marked(("home", (2, 1), 0), ("both_score", None, 0)), ("waiting", ["right", "waiting"]))
        # One wrong pick settles it, even with matches still to play.
        self.assertEqual(self.marked(("under_2", (2, 1), 0), ("both_score", None, 0)), ("lost", ["wrong", "waiting"]))
        # A match moved to another day is ignored, even if it was played by then.
        self.assertEqual(self.marked(("home", (0, 3), 20), ("away", (0, 3), 0)), ("won", ["void", "right"]))
        self.assertEqual(self.marked(("home", None, 20), ("away", None, 9)), ("void", ["void", "void"]))
        # So is one with no score long after it should have been played.
        for hours, expected in ((30, ("waiting", ["right", "waiting"])), (37, ("won", ["right", "void"]))):
            self.assertEqual(self.marked(("home", (2, 1), 0), ("away", None, 0), now=self.kickoff + timedelta(hours=hours)), expected)
        # The same day at a new time still counts.
        self.assertEqual(self.marked(("home", (3, 0), 0.2), ("not_both", (3, 0), 0)), ("won", ["right", "right"]))

    def test_featured(self):
        some = [(2.4, 0.7), (1.2, 1.9), (1.4, 1.3), (1.0, 1.0), (1.8, 1.1), (0.9, 2.2)]
        for n, size in ((0, 0), (1, 0), (2, 2), (3, 3), (5, 5), (6, 5), (11, 5), (12, 6), (17, 8), (20, 10), (30, 10)):
            day = self.day(*(some * 5)[:n])
            for i, f in enumerate(day):  # one competition has a single match
                f["league"] = "serie-a" if i == 1 else ("la-liga", "ligue-1", "bundesliga")[i % 3]
            made, playing = tips.make_featured(day), {f["league"] for f in day}
            self.assertEqual([len(c["picks"]) for c in made], [size] * 3 if size else [], n)
            self.assertEqual([c["kind"] for c in made], list(tips.FEATURED_KINDS) if size else [])
            self.assertEqual([c["chance"] for c in made], sorted((c["chance"] for c in made), reverse=True))
            every = [(p["home"], p["pick"]) for c in made for p in c["picks"]]
            self.assertEqual(len(every), len(set(every)))
            others = [{(p["home"], p["pick"]) for p in c["picks"]} for c in tips.make_day(day)]
            for c in made:
                self.assertNotIn({(p["home"], p["pick"]) for p in c["picks"]}, others)
                self.assertEqual(len({p["home"] for p in c["picks"]}), size)
                self.assertEqual({p["league"] for p in c["picks"]}, playing, (n, c["kind"]))
                self.assertAlmostEqual(c["chance"], np.prod([p["chance"] for p in c["picks"]]))
                kinds = [next(k for k, names in enumerate(tips.MIX) if p["pick"] in names) for p in c["picks"]]
                self.assertGreaterEqual(len(set(kinds)), min(4, size))
                self.assertLessEqual(max(kinds.count(k) for k in kinds), 2)

    def test_singles(self):
        grid = self.day((1.0, 1.6))[0]["grid"]
        made = tips.singles(grid)
        self.assertEqual(list(made), list(tips.SINGLES))
        self.assertEqual(made["win"][0], "away")
        self.assertAlmostEqual(made["draw"][1], np.trace(grid))
        self.assertAlmostEqual(made["score"][1], grid.max())
        for kind in ("over_1", "over_2", "both_score"):  # a choice of two is never the unlikely one
            self.assertGreaterEqual(made[kind][1], 0.5)
        self.assertEqual(tips.singles(self.day((0.4, 0.4))[0]["grid"])["over_1"][0], "under_1")

        def marks(home, away, now=None):
            m = {"league": "la-liga", "home": "H", "away": "A", "kickoff": self.kickoff, "home_goals": home, "away_goals": away}
            return {kind: p["status"] for kind, p in tips.mark_singles(m, grid, now)["singles"].items()}
        self.assertEqual(set(marks(None, None).values()), {"waiting"})
        self.assertEqual(set(marks(None, None, self.kickoff + timedelta(days=3)).values()), {"void"})
        level = marks(1, 1)
        self.assertEqual((level["win"], level["draw"], level["over_1"], level["both_score"]), ("wrong", "right", "right", "right"))
        self.assertEqual(marks(0, 14)["win"], "right")  # more goals than the grid has

    def test_every_pick_matches_its_meaning(self):
        right = {name: {(h, a) for h in range(6) for a in range(6) if scores[h, a]} for name, (_, scores) in tips.PICKS.items()}
        meaning = {
            "home": lambda h, a: h > a, "away": lambda h, a: a > h, "home_or_draw": lambda h, a: h >= a,
            "away_or_draw": lambda h, a: a >= h, "over_1": lambda h, a: h + a >= 2, "over_2": lambda h, a: h + a >= 3,
            "under_2": lambda h, a: h + a <= 2, "under_3": lambda h, a: h + a <= 3, "both_score": lambda h, a: h and a,
            "not_both": lambda h, a: not (h and a), "home_scores": lambda h, a: h, "away_scores": lambda h, a: a}
        self.assertEqual(set(right), set(meaning))
        for name, test in meaning.items():
            self.assertEqual(right[name], {(h, a) for h in range(6) for a in range(6) if test(h, a)}, name)


class OpenMatchdayTests(unittest.TestCase):
    """Reads made-up files in the source's format."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.object(data, "MATCH_DIR", Path(folder.name))
        patch.start()
        self.addCleanup(patch.stop)

    def fetch(self, league, fixtures=(), results=()):
        def get(url):
            rows = results if "/results_2627.csv" in url else fixtures
            return "gw,date,time,home,away,ft_home,ft_away\n" + "".join(row + "\n" for row in rows)
        with mock.patch("builtins.print") as printed:
            matches = open_matchday.fetch_season(league, "2026-27", get)["matches"]
        self.printed = str(printed.call_args_list)
        return {(m["home"], m["away"]): m for m in matches}

    def test_the_two_clocks(self):
        # Real Madrid at home at 21:00 in Spain, before and after the clocks change.
        found = self.fetch("la-liga", fixtures=["20,2027-01-16,21:00,Real Madrid,Getafe CF,,", "33,2027-04-24,20:00,Real Madrid,Elche CF,,"],
                           results=["5,2026-09-19,20:00,Real Madrid,Valencia CF,2,1", "14,2026-12-05,20:00,Real Madrid,Sevilla FC,1,1"])
        self.assertEqual(found["Real Madrid", "Getafe"]["kickoff"], when("2027-01-16T20:00Z"))
        self.assertEqual(found["Real Madrid", "Elche"]["kickoff"], when("2027-04-24T19:00Z"))
        self.assertEqual(found["Real Madrid", "Valencia"]["kickoff"], when("2026-09-19T19:00Z"))
        self.assertEqual(found["Real Madrid", "Sevilla"]["kickoff"], when("2026-12-05T20:00Z"))
        # Champions League results keep the clock of the fixtures.
        found = self.fetch(CHAMPIONS_LEAGUE, results=["6,2026-12-09,21:00,PSV,Atleti,1,1"])
        self.assertEqual(found["PSV", "Atlético Madrid"]["kickoff"], when("2026-12-09T20:00Z"))

    def test_a_result_does_not_move_a_kick_off_by_an_hour(self):
        saved = self.fetch("la-liga", fixtures=["20,2027-01-16,21:00,Real Madrid,Getafe CF,,"])
        data.save_season("la-liga", "2026-27", saved.values())
        found = self.fetch("la-liga", results=["20,2027-01-16,21:00,Real Madrid,Getafe CF,3,0"])
        self.assertEqual(found["Real Madrid", "Getafe"]["kickoff"], when("2027-01-16T20:00Z"))
        self.assertEqual(found["Real Madrid", "Getafe"]["home_goals"], 3)

    def test_a_kick_off_that_is_not_decided(self):
        found = self.fetch("la-liga", fixtures=["30,2027-04-04,01:00,Real Madrid,Getafe CF,,"])
        self.assertTrue(found["Real Madrid", "Getafe"]["undated"])
        data.save_season("la-liga", "2026-27", found.values())
        again = data.load_matches("la-liga")[0]
        self.assertTrue(again["undated"])
        self.assertEqual((data.write_time(again), again["kickoff"]), ("2027-04-04", when("2027-04-04T12:00Z")))

    def test_one_match_under_two_spellings(self):
        found = self.fetch(CHAMPIONS_LEAGUE, results=["6,2026-12-08,21:00,Bayern Munich,Slavia Prague,3,5", "6,2026-12-08,21:00,Bayern München,Slavia Praha,3,5"])
        self.assertEqual(list(found), [("Bayern Munich", "Slavia Prague")])
        # A spelling nobody knows yet: the club cannot play twice on one day.
        found = self.fetch(CHAMPIONS_LEAGUE, results=["6,2026-12-08,21:00,FC Bayern,Slavia Praha,3,5", "6,2026-12-08,21:00,Bayern München,Slavia Praha,3,5"])
        self.assertEqual(list(found), [("Bayern Munich", "Slavia Prague")])
        self.assertIn("FC Bayern", self.printed)

    def test_clubs_can_meet_twice_at_the_same_ground(self):
        def get(url):
            return "gw,date,time,home,away,ft_home,ft_away\n" + ("" if "fixtures" in url else
                   "3,2026-10-20,20:00,Real Madrid,Man City,1,2\n10,2027-03-10,21:00,Real Madrid,Man City,3,0\n13,2027-06-05,18:00,Arsenal,Paris,1,1\n")
        matches = sorted(open_matchday.fetch_season(CHAMPIONS_LEAGUE, "2026-27", get)["matches"], key=lambda m: m["kickoff"])
        self.assertEqual(len({data.key(m) for m in matches}), 3)
        self.assertEqual([round_name(CHAMPIONS_LEAGUE, m["gameweek"]) for m in matches], ["Matchday 3", "Round of 16", "Final"])


    def appearances(self, *rows):
        saved = self.fetch("la-liga", results=["1,2026-08-22,20:00,Real Madrid,Getafe CF,2,0"])
        found = open_matchday.fetch_appearances("la-liga", "2026-27", saved.values(), lambda url: SHEET_HEAD + "".join(row + "\n" for row in rows))
        return {row["player"]: row for row in found}

    def goals(self, results, goals):
        match = {"league": "la-liga", "kickoff": when("2026-08-16T19:00Z"), "home": "Barcelona", "away": "Getafe", "home_goals": 2, "away_goals": 2}
        def get(url):
            if "/goals_" in url:
                return "gw,date,home,away,minute,score_home,score_away,side\n" + "".join("1,2026-08-16,%s\n" % row for row in goals)
            return "gw,date,home,away,ft_home,ft_away,ht_home,ht_away\n" + "".join("1,2026-08-16,%s\n" % row for row in results)
        rows = open_matchday.fetch_goals("la-liga", "2026-27", [match], get)
        self.assertLessEqual(len(rows), 1)
        return rows and (rows[0]["half_home"], rows[0]["half_away"], rows[0]["home_minutes"], rows[0]["away_minutes"])

    def test_goals_and_who_scored_them(self):
        listed = ["Barcelona,Getafe,12,1,0,", "Barcelona,Getafe,47,1,1,", "Barcelona,Getafe,93,1,2,"]
        self.assertEqual(self.goals(["Barcelona,Getafe,2,2,1,1"], listed), (1, 1, [12], [47, 93]))  # one of them has no minute
        # The same match under two spellings, of which one has the half-time score.
        self.assertEqual(self.goals(["Barcelona,Getafe,2,2,1,1", "FC Barcelona,Getafe CF,2,2,,"], listed), (1, 1, [12], [47, 93]))
        self.assertEqual(self.goals(["Barcelona,Getafe,2,2,,"], listed), (None, None, [12], [47, 93]))
        self.assertEqual(self.goals(["Barcelona,Getafe,2,2,1,1"], listed + listed), (1, 1, [], []))  # listed twice
        self.assertEqual(self.goals(["Barcelona,Getafe,3,2,1,1"], listed), [])  # the sources disagree

    def test_minutes_that_stop_at_a_goal_are_mended(self):
        # Number 9 scored in the 12th minute, 11 set it up, and both were taken off later. Substitute 13 is a
        # striker and 12 a midfielder, which shows in the other team sheets.
        day, game = "2026-08-22", ("Real Madrid", "Getafe CF")
        found = self.appearances(*sheet(day, *game, "H", 1, subs=[(12, 26), (13, 10)], p9={"goals": 1, "minutes": 12}, p11={"assists": 1, "minutes": 12}),
                                 *(row.replace(",201,", ",112,").replace(",211,", ",113,") for row in sheet(day, *game, "A", 2) if ",AM," not in row))
        self.assertEqual({p: found[p]["minutes"] for p in (109, 111, 108)}, {109: 64, 111: 80, 108: 90})
        self.assertEqual([found[p]["about"] for p in (109, 111, 108)], [1, 1, 0])
        # If only one of them needs it, there is no doubt.
        found = self.appearances(*sheet(day, *game, "H", 1, subs=[(12, 26), (13, 10)], p9={"goals": 1, "minutes": 12}, p11={"minutes": 80}))
        self.assertEqual([(found[p]["minutes"], found[p]["about"]) for p in (109, 111)], [(64, 0), (80, 0)])
        # Someone who left early without a goal or a card is left alone, and so is a player who was sent off.
        found = self.appearances(*sheet(day, *game, "H", 1, subs=[(12, 71)], p9={"minutes": 19}, p11={"red": 1, "minutes": 30}))
        self.assertEqual([found[p]["minutes"] for p in (109, 111)], [19, 30])

    def test_places_in_the_team(self):
        spots = lambda text: " ".join(open_matchday._spots(text.split()))
        self.assertEqual(spots("G LB CD-L CD-R RB LM RM AM-L AM AM-R F"), "G LB CD-L CD-R RB CM-L CM-R AM-L AM AM-R F")
        self.assertEqual(spots("G LB CD-L CD-R RB LM CM-L CM-R RM CF-L CF-R"), "G LB CD-L CD-R RB LM CM-L CM-R RM CF-L CF-R")
        self.assertEqual(spots("G CD-L CD CD-R LM CM-L CM-R RM AM CF-L CF-R"), "G CD-L CD CD-R LWB CM-L CM-R RWB CM CF-L CF-R")
        self.assertEqual(spots("G SW CD-L CD CD-R LM CM-L CM-R RM F RCF"), "G DM CD-L CD CD-R LWB CM-L CM-R RWB CF-L CF-R")


class DataTests(unittest.TestCase):
    def test_saved_seasons_are_complete(self):
        size = {PREMIER_LEAGUE: 380, "la-liga": 380, "bundesliga": 306, "serie-a": 380}
        for league in LEAGUES:
            matches = data.load_matches(league)
            self.assertEqual(len({data.key(m) for m in matches}), len(matches), league)
            for season in ["2020-21", "2021-22", "2022-23", "2023-24", "2024-25", "2025-26"]:
                played = sum(m["season"] == season and m["home_goals"] is not None for m in matches)
                expected = size.get(league)
                if league == "ligue-1":  # it went from 20 clubs to 18, and one match in 2026 was never finished
                    expected = {"2020-21": 380, "2021-22": 380, "2022-23": 380, "2025-26": 305}.get(season, 306)
                if league == CHAMPIONS_LEAGUE:
                    expected = 125 if season < "2024-25" else 189
                self.assertEqual(played, expected, (league, season))

    def test_every_club_so_far_is_known(self):
        clubs = data.load_clubs()
        for matches in data.load_everything().values():
            for m in matches:
                if m["season"] <= "2026-27":  # later clubs get plain colours until they are added
                    self.assertIn(m["home"], clubs)
                    self.assertIn(m["away"], clubs)
        for name, club in clubs.items():
            self.assertRegex(club["code"], r"^[A-Z]{3}$", name)
            for colour in ("base", "stripe", "ink"):
                self.assertRegex(club.get(colour, "#000000"), r"^#[0-9a-f]{6}$", name)
        spellings = [n for name, club in clubs.items() for n in [name, *club["aliases"]]]
        self.assertEqual(len(spellings), len(set(spellings)))

    def test_season_changes_in_july(self):
        self.assertEqual(data.season_for(when("2027-06-30T12:00Z")), "2026-27")
        self.assertEqual(data.season_for(when("2027-07-01T12:00Z")), "2027-28")
        self.assertEqual(data.season_for(when("2099-08-01T12:00Z")), "2099-00")


class DownloadTests(unittest.TestCase):
    URL = "https://raw.githubusercontent.com/someone/results/master/data/ESP%201/x.csv"

    def read(self, *answers, key=None, started=0):
        """Download with these answers from the web, in this order: a text or the number of an error."""
        answers, self.asked, self.waited = iter(answers), [], []

        def urlopen(request, timeout):
            self.asked.append((request.full_url, request.get_header("Authorization")))
            answer = next(answers)
            if isinstance(answer, int):
                raise urllib.error.HTTPError(request.full_url, answer, "No", {}, None)
            if isinstance(answer, Exception):
                raise answer
            return io.BytesIO(answer.encode("utf-8"))

        with mock.patch("urllib.request.urlopen", urlopen), mock.patch.object(data, "sleep", self.waited.append), \
                mock.patch.object(data, "STARTED", data.monotonic() - started), \
                mock.patch.dict("os.environ", {"READ_KEY": key} if key else {}):
            if not key:
                data.os.environ.pop("READ_KEY", None)
            return data.download(self.URL)

    def test_a_busy_server_gets_more_time(self):
        self.assertEqual(self.read(503, ConnectionResetError(), "\ufeffa,b"), "a,b")
        self.assertEqual(self.waited, [0, 2, 8])

    def test_a_job_with_a_key_asks_the_api_first(self):
        self.assertEqual(self.read("a,b", key="k"), "a,b")
        self.assertEqual(self.asked, [("https://api.github.com/repos/someone/results/contents/data/ESP%201/x.csv?ref=master", "Bearer k")])

    def test_the_file_server_steps_in_for_the_api_and_never_sees_the_key(self):
        self.assertEqual(self.read(403, "a,b", key="k"), "a,b")
        self.assertEqual((self.asked[1], self.waited), ((self.URL, None), [0]))

    def test_only_the_file_server_can_say_that_a_file_is_missing(self):
        with self.assertRaises(data.NotPublished):
            self.read(404, 404, key="k")
        self.assertEqual(self.read(404, 503, "a,b", key="k"), "a,b")

    def test_giving_up(self):
        with self.assertRaisesRegex(data.SourceUnavailable, "503"):
            self.read(503, 503, 503, 503)
        with self.assertRaises(data.SourceUnavailable):
            self.read(503, started=data.PATIENCE + 1)  # too late to wait
        self.assertEqual(self.waited, [0])


if __name__ == "__main__":
    unittest.main()
