"""Who may be missing, for the leagues whose source has no list of injuries.

Past team sheets can tell two things:
  banned   a red card or too many yellow cards cost the player the next match
  unseen   he missed the club's latest league matches, and hasn't played in a cup or in Europe since

Replayed on the first half of 2026/27, a red card kept the player out every time (107 of 107). A ban
for yellow cards held 28 times out of 33, probably because Spanish clubs can appeal against a card.
Being unseen can also mean rested or dropped: a regular who had missed one league match played in
the next one 45% of the time, and after two 28% of the time.
"""

from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import timedelta

from .leagues import CHAMPIONS_LEAGUE, YELLOW_CARDS

ORDINALS = {4: "fourth", 5: "fifth", 6: "sixth", 8: "eighth", 10: "tenth"}


class Absences:
    def __init__(self, histories, current, cups):
        """`histories` maps each competition to its clubs' matches so far, as players.club_histories
        makes them. `current` has every match of the season and `cups` the cup matches."""
        self.home = {}         # club -> the competition whose matches count when he misses them
        self.counted = {}      # club -> the days of those matches so far
        self.seen = defaultdict(lambda: defaultdict(list))  # club -> player -> the days he played, anywhere
        self.sent_off = set()  # (club, player, day)
        self.bans = {}         # competition, club -> day -> {player: (how sure, why)}

        for league in sorted(histories, key=lambda name: name == CHAMPIONS_LEAGUE):  # the clubs' own leagues first
            for club, history in histories[league].items():
                if club not in self.home:
                    self.home[club], self.counted[club] = league, [h["day"] for h in history]
                for h in history:
                    for a in h["rows"]:
                        self.seen[club][a["player"]].append(h["day"])
                        if a["red"]:
                            self.sent_off.add((club, a["player"], h["day"]))
                self.bans[league, club] = _bans(league, history, _days(club, league, current[league], cups))
        for match in cups:
            if match["club"] in self.home:
                for player in match["played"]:
                    self.seen[match["club"]][player].append(match["kickoff"].date())
        for players in self.seen.values():
            for days in players.values():
                days.sort()

    def missed(self, club, player, day):
        """How many of the club's latest league matches before `day` he has missed. Missing
        one because of a ban doesn't count."""
        days = self.seen[club].get(player, [])
        seen = bisect_left(days, day)
        if not seen:
            return 0
        since = [d for d in self.counted[club] if days[seen - 1] < d < day]
        bans = self.bans[self.home[club], club]
        return 0 if all(player in bans.get(d, ()) for d in since) else len(since)

    def out(self, league, club, day):
        """Everyone who was banned or unseen before the club's match on `day`."""
        return self.banned(league, club, day) | {p for p in self.seen.get(club, ()) if self.missed(club, p, day)}

    def banned(self, league, club, day):
        return set(self.bans.get((league, club), {}).get(day, ()))

    def ban(self, league, club, player, day):
        """(status, why) if the player is banned from the club's match on `day`, otherwise None."""
        return self.bans.get((league, club), {}).get(day, {}).get(player)

    def note(self, club, player, day):
        """Why a player counts as missing on `day`, in a few words."""
        n = self.missed(club, player, day)
        last = max(d for d in self.seen[club][player] if d < day)
        if (club, player, last) in self.sent_off:
            return "Sent off on %d %s and not seen since" % (last.day, last.strftime("%B"))
        kind = "Champions League" if self.home[club] == CHAMPIONS_LEAGUE else "league"
        return "Missed the last %s match" % kind if n == 1 else "Missed the last %d %s matches" % (n, kind)


def _days(club, league, matches, cups):
    """The days on which a club can serve a ban from this competition."""
    days = {m["kickoff"].date() for m in matches if club in (m["home"], m["away"])}
    also = YELLOW_CARDS.get(league, {}).get("also_in")
    return sorted(days | {c["kickoff"].date() for c in cups if c["club"] == club and c["competition"] == also})


def _bans(league, history, days):
    """day -> {player: (status, why)} for one club, from the cards in all its earlier matches.
    The status is s if he is certain to be suspended and m if he may be missing."""
    rules, yellows, bans = YELLOW_CARDS.get(league, {}), Counter(), defaultdict(dict)
    for h in history:
        for a in h["rows"]:
            if a["red"]:
                starts, ban = h["day"] + timedelta(days=1), ("s", "Banned after a red card")
            elif a["yellow"] and h["gameweek"] <= rules.get("until", h["gameweek"]):
                yellows[a["player"]] += 1
                count = yellows[a["player"]]
                if count not in rules.get("bans", ()):
                    continue
                starts, ban = h["day"] + timedelta(days=1), ("m", "Due a ban for his %s yellow card" % ORDINALS.get(count, "%dth" % count))
                if rules.get("from_second_tuesday"):
                    starts = h["day"] + timedelta(days=7 + ((1 - h["day"].weekday()) % 7 or 7))
            else:
                continue
            served = next((day for day in days if day >= starts), None)
            if served:
                bans[served][a["player"]] = ban
    return dict(bans)
