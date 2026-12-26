"""Team news: who is likely to start, who matters most, who may be missing and how each has played.

None of this changes the forecasts. It is shown beside them.

Every competition has a folder in data/players, with these files for each season:
  appearances.csv  one row for each player in each match
  checked.txt      when that was last brought up to date
The Premier League's source also has injuries and suspensions, so there are two more:
  squads.csv       the current squads
  missing.csv      who was ruled out before each gameweek, so that the likely
                   line-ups can be tested on matches already played
For the other competitions, absences.py works out who may be missing from the team sheets.
"""

import json
import unicodedata
from collections import Counter, defaultdict
from datetime import timedelta

from . import data, open_matchday, premier_league
from .absences import Absences
from .leagues import CHAMPIONS_LEAGUE, KNOCKOUTS, PREMIER_LEAGUE

PLAYER_DIR = data.ROOT / "data" / "players"
SITE_CLUBS = data.ROOT / "site" / "data" / "clubs"

OTHER_STATS = ["spot", "about"] + [ours for ours, _ in open_matchday.STATS]  # everywhere but in the Premier League
APPEARANCE_COLUMNS = ["gameweek", "home", "away", "club", "player", "name", "started"] + OTHER_STATS
TEXT = {"home", "away", "club", "name", "spot"}  # every other column is a number
LINES = {  # where the starters stand, see open_matchday.py
    "Goalkeeper": ("G",),
    "Defender": ("LB", "CD-L", "CD", "CD-R", "RB", "LWB", "RWB"),
    "Midfielder": ("DM", "LM", "CM-L", "CM", "CM-R", "RM", "AM-L", "AM", "AM-R"),
    "Forward": ("LF", "CF-L", "F", "CF-R", "RF"),
}

RECENT_MATCHES = 6      # how far back likely line-ups look
CARRY_ON = 0.5          # each match counts half as much as the one after it
ENOUGH_MATCHES = 3      # matches a club must have played before we guess a line-up
DEFENDERS = 3           # the fewest defenders a likely line-up may have
KEY_WEIGHTS = {"chances": 60, "defending": 25, "playing": 15}
KEY_CAUTION = 3         # extra blank matches, so a couple of good games is not enough

# Only the Premier League's source has expected goals and tackles. In the other leagues the chances
# a player makes are estimated from these numbers, and his defending from his position. Both sets of
# figures come from this season's Premier League. There, scores made this way came close to the real
# ones, with a correlation of 0.96.
CHANCE_VALUE = {"off_target": 0.12, "on_target": 0.17, "goals": 0.31, "assists": 0.21}  # a goal comes on top of its shot
USUAL_DEFENDING = {"Defender": 0.143, "Midfielder": 0.073, "Forward": 0.034}  # share of the club's, per 90 minutes


# ---------------------------------------------------------------- files

def folder(league, season):
    return PLAYER_DIR / league / season


def refresh(league, season, download, now, get=None):
    """Bring a competition's player files up to date."""
    where = folder(league, season)
    if league == PREMIER_LEAGUE:
        premier_league.refresh_players(where, season, download, now, get)
    else:
        rows, saved = open_matchday.fetch_appearances(league, season, download["matches"], get), data.read_rows(where / "appearances.csv")
        if len(rows) < 0.95 * len(saved):
            raise data.SourceUnavailable("The download has %d rows but %d are already saved, so it looks incomplete." % (len(rows), len(saved)))
        data.write_rows(where / "appearances.csv", APPEARANCE_COLUMNS, rows)
    (where / "checked.txt").write_text(now.strftime("%Y-%m-%dT%H:%MZ"), encoding="utf-8")


def load(league, season):
    """Everything saved about a competition's players, or None before the first download."""
    where = folder(league, season)
    if not (where / "checked.txt").exists():
        return None
    info = {"appearances": [_from_row(row) for row in data.read_rows(where / "appearances.csv")],
            "checked": data.parse_time((where / "checked.txt").read_text(encoding="utf-8")),
            "injuries": league == PREMIER_LEAGUE}
    if info["injuries"]:
        info["squads"], info["missing"] = {}, defaultdict(set)
        for row in data.read_rows(where / "squads.csv"):
            row["player"] = int(row["player"])
            row["chance"] = int(row["chance"]) if row["chance"] != "" else None
            row["cards"] = [int(row["yellow_cards"]), int(row["red_cards"])]
            info["squads"][row["player"]] = row
        for row in data.read_rows(where / "missing.csv"):
            info["missing"][int(row["gameweek"])].add(int(row["player"]))
    return info


def _from_row(row):
    return {name: text if name in TEXT else float(text) if text != "" else None for name, text in row.items()} | {
        "gameweek": int(row["gameweek"]), "player": int(row["player"]), "started": row["started"] == "1"}


# ---------------------------------------------------------------- bringing everything together

def load_all(current, cups):
    """Every competition's players, or None for one without player data. `current` holds the matches
    of each competition's season. They are loaded together because a club plays in several, so a
    player who missed a league match may have been in action in the cup."""
    news = {league: load(league, matches[0]["season"]) for league, matches in current.items()}
    for league, info in news.items():
        if info:
            info["histories"] = club_histories(league, info["appearances"], current[league])
    if news.get(PREMIER_LEAGUE):
        for history in news[PREMIER_LEAGUE]["histories"].values():
            for h in history:
                h["out"] = h["excused"] = news[PREMIER_LEAGUE]["missing"].get(h["gameweek"] - 1, set())

    others = {league: info for league, info in news.items() if info and not info["injuries"]}
    absences = Absences({league: info["histories"] for league, info in others.items()}, current, cups)
    for league, info in others.items():
        for club, history in info["histories"].items():
            for h in history:
                h["out"], h["excused"] = absences.out(league, club, h["day"]), absences.banned(league, club, h["day"])
        info["absences"] = absences
    _fill_squads(others, cups)
    if news.get(PREMIER_LEAGUE) and news.get(CHAMPIONS_LEAGUE):
        news[CHAMPIONS_LEAGUE]["english"] = _same_people(news[CHAMPIONS_LEAGUE]["squads"], news[PREMIER_LEAGUE]["squads"])
    return news


def match_id(league, m):
    """A match within a season. Two clubs can meet twice at the same ground in the Champions
    League, once in the league phase and once after it."""
    return m["home"], m["away"], league == CHAMPIONS_LEAGUE and m["gameweek"] in KNOCKOUTS


def club_histories(league, appearances, matches):
    """club -> its matches so far with everyone who played in them, oldest first. load_all adds
    `out`, who was known to be missing beforehand, and `excused`, who could not have played."""
    when = {match_id(league, m): m for m in matches}
    sheets = defaultdict(list)
    for a in appearances:
        sheets[a["club"], match_id(league, a)].append(a)
    histories = defaultdict(list)
    for (club, match), rows in sheets.items():
        if match in when:
            m = when[match]
            histories[club].append({"kickoff": m["kickoff"], "day": m["kickoff"].date(), "gameweek": m["gameweek"], "match": m, "rows": rows})
    for history in histories.values():
        history.sort(key=lambda h: h["kickoff"])
    return histories


def _fill_squads(news, cups):
    """There are no squad lists for these leagues, so a player belongs to the club he last played
    for, in any competition, and his position is where he has started most often."""
    sheets = sorted(((h["kickoff"], league, club, h) for league, info in news.items() for club, history in info["histories"].items() for h in history),
                    key=lambda sheet: sheet[0])
    latest, starts, last_spot = {}, defaultdict(Counter), {}
    played = [(kickoff, club, a["player"]) for kickoff, _, club, h in sheets for a in h["rows"]]
    played += [(match["kickoff"], match["club"], player) for match in cups for player in match["played"]]
    for _, club, player in sorted(played):
        latest[player] = club
    line_of = {spot: line for line, spots in LINES.items() for spot in spots}

    squads = {league: {} for league in news}
    for _, league, _, h in sheets:
        for a in h["rows"]:
            player = a["player"]
            p = squads[league].setdefault(player, {"cards": [0, 0], "status": "a", "chance": None, "note": ""})
            p.update(name=a["name"], full_name=a["name"], club=latest[player])
            p["cards"][0] += int(a["yellow"] or 0)
            p["cards"][1] += int(a["red"] or 0)
            if a["spot"] in line_of:
                starts[player][a["spot"]] += 1
                p["spot"] = last_spot[player] = a["spot"]

    # Someone who has only played in the league lately may be next to play in Europe.
    for league, info in news.items():
        if league != CHAMPIONS_LEAGUE and CHAMPIONS_LEAGUE in news:
            for club, history in info["histories"].items():
                if club in news[CHAMPIONS_LEAGUE]["histories"]:
                    for player in {a["player"] for h in history[-RECENT_MATCHES:] for a in h["rows"]}:
                        if latest[player] == club:
                            squads[CHAMPIONS_LEAGUE].setdefault(player, dict(squads[league][player], cards=[0, 0]))

    for league, info in news.items():
        clubs = defaultdict(dict)
        for player, p in squads[league].items():
            p.setdefault("spot", last_spot.get(player, ""))
            lines = Counter()
            for spot, count in starts[player].items():
                lines[line_of[spot]] += count
            p["position"] = lines.most_common(1)[0][0] if lines else ""
            p["wing_back"] = p["position"] == "Defender" and 2 * (starts[player]["LWB"] + starts[player]["RWB"]) > lines["Defender"]
            clubs[p["club"]][player] = p["name"]
        for names in clubs.values():
            for player, short in short_names(names).items():
                squads[league][player]["short"] = short
        info["squads"] = squads[league]


# ---------------------------------------------------------------- names

PARTICLES = set("de da di do dos del della delli der den van von ter ten el al la le lo mac aït st.".split())
SECOND_FIRST_NAMES = set("María Carlos David Ángel Antonio Ander Matar Can Alper Petter André Johann Didrik Finn Nicolas Ives Anthony".split())
FAMILY_NAME_FIRST = set("Kim Lee Park Hwang Jeong Jung Seol Son Cho Choi Hong Kang Yang Bae Oh Paik Kwon Lim Seo".split())
SUFFIXES = {"jr", "júnior", "junior", "neto", "filho"}


def short_names(names):
    """Shorter names for the pitch. Two players of the same club who would get the same one also get an initial."""
    short = {player: _surname(name) for player, name in names.items()}
    shared = {name for name, count in Counter(short.values()).items() if count > 1}
    return {player: "%s. %s" % (names[player][0], name) if name in shared and name != names[player] else name for player, name in short.items()}


def _surname(name):
    words = name.split()
    if len(words) == 1 or (words[0] in FAMILY_NAME_FIRST and "-" in words[-1]):
        return name
    start = len(words) - 1
    if any(word.lower() in PARTICLES for word in words[1:]) or words[-1].lower().strip(".") in SUFFIXES:
        start = 1 if len(words) > 2 else 0
    elif len(words) == 3 and words[1] not in SECOND_FIRST_NAMES:
        start = 1  # a double surname, such as Kolo Muani
    short = " ".join(words[start:])
    return short[0].upper() + short[1:]


def _plain(name):
    """A name in small letters without accents, so that it is spelled the same everywhere."""
    letters = unicodedata.normalize("NFD", name.lower().translate(str.maketrans({"ø": "o", "ß": "ss", "ı": "i", "ł": "l", "đ": "d", "æ": "ae"})))
    return "".join(c for c in letters if not unicodedata.combining(c))


def _same_people(theirs, ours):
    """Find the same players in the squad lists of two sources, by club and name."""
    def words(name):
        return _plain(name).replace("-", " ").replace(".", " ").split()

    found, clubs = {}, defaultdict(list)
    for player, p in ours.items():
        clubs[p["club"]].append((player, words(p["full_name"]), words(p["name"])))
    for player, p in theirs.items():
        name, likeness = words(p["name"]), defaultdict(list)
        for other, full, short in clubs.get(p["club"], ()):
            if set(name) <= set(full) or name == short:
                likeness[3].append(other)
            elif name[-1] in full and name[0][0] == full[0][0]:
                likeness[2].append(other)
            elif set(short) <= set(name):
                likeness[1].append(other)
        best = likeness[max(likeness)] if likeness else []
        if len(best) == 1:
            found[player] = best[0]
    return found


# ---------------------------------------------------------------- working things out

def key_scores(info):
    """How much each club relies on each player, from 0 to 100.

    Three shares are added up, each over the matches the player was available for: the
    club's chances he made (60%), its defending (or saves for a keeper, 25%) and its
    playing time (15%). The player relied on most in the competition scores 100.
    """
    squads, parts = info["squads"], {}
    for club, history in info["histories"].items():
        done = [{a["player"]: _work(a, squads.get(a["player"], {}).get("position")) for a in h["rows"]} for h in history]
        totals = [{k: sum(work[k] for work in match.values()) for k in ("chances", "defending", "saves")} for match in done]
        for player in {p for match in done for p in match}:
            first = next(i for i, match in enumerate(done) if player in match)
            available = [i for i in range(first, len(done)) if player in done[i] or player not in history[i]["out"]]
            mine, n = [match[player] for match in done if player in match], len(available)

            def share(k):
                total = sum(totals[i][k] for i in available)
                return sum(work[k] for work in mine) / total if total else 0.0
            keeper = squads.get(player, {}).get("position") == "Goalkeeper"
            parts[club, player] = {
                "chances": share("chances"), "defending": share("saves" if keeper else "defending"),
                "playing": sum(work["minutes"] for work in mine) / (90 * n),
                "keeper": keeper, "trust": n / (n + KEY_CAUTION),
            }

    if not parts:
        return {}
    top = {
        "chances": max(p["trust"] * p["chances"] for p in parts.values()),
        "playing": max(p["trust"] * p["playing"] for p in parts.values()),
        True: max((p["trust"] * p["defending"] for p in parts.values() if p["keeper"]), default=0),
        False: max((p["trust"] * p["defending"] for p in parts.values() if not p["keeper"]), default=0),
    }
    for p in parts.values():
        p["points"] = p["trust"] * sum(
            KEY_WEIGHTS[k] * p[k] / (top[p["keeper"]] if k == "defending" else top[k] or 1)
            for k in KEY_WEIGHTS if (top[p["keeper"]] if k == "defending" else top[k]))
    most = max(p["points"] for p in parts.values())
    return {who: dict(p, score=round(100 * p["points"] / most)) for who, p in parts.items()}


def _work(a, position):
    """What one player did in one match."""
    work = {"minutes": a["minutes"], "saves": a["saves"] or 0}
    if "xg" in a:
        work["chances"] = (a["xg"] or 0) + (a["xa"] or 0)
        work["defending"] = sum(a[k] or 0 for k in ("tackles", "interceptions", "blocks", "clearances"))
    else:
        numbers = dict(a, off_target=(a["shots"] or 0) - (a["on_target"] or 0))
        work["chances"] = sum(value * (numbers[k] or 0) for k, value in CHANCE_VALUE.items())
        work["defending"] = USUAL_DEFENDING.get(position, 0) * a["minutes"] / 90
    return work


def likely_lineup(history, squads, out, reserves=()):
    """The eleven most likely to start: recent starters, newest matches first, minus `out`.

    `history` is the club's matches so far, oldest first. A match that a player could not play in
    is passed over, so nobody loses his place to the man who stood in for him: this season,
    regulars started again right after a ban 44 times out of 67.
    `reserves` fill any place left when too few recent players are available.
    """
    def position(player):
        p = squads.get(player, {})
        return "Midfielder" if p.get("wing_back") else p.get("position")

    if len(history) < ENOUGH_MATCHES:
        return []
    recent = history[-2 * RECENT_MATCHES:][::-1]
    candidates = {a["player"] for h in recent[:RECENT_MATCHES] for a in h["rows"]}.union(*(h["excused"] for h in recent[:2])).difference(out)
    points, counted = {}, Counter()
    for h in recent:
        played = {a["player"]: a for a in h["rows"]}
        for p in candidates:
            if counted[p] < RECENT_MATCHES and (p in played or p not in h["excused"]):
                if p in played:
                    # Minutes only separate players with the same record of starts.
                    points[p] = points.get(p, 0) + CARRY_ON ** counted[p] * (played[p]["started"] + played[p]["minutes"] / 9000)
                counted[p] += 1
    ranked = sorted(points, key=lambda p: (-points[p], p)) + [p for p in reserves if p not in points]
    keepers = [p for p in ranked if position(p) == "Goalkeeper"][:1]
    others = [p for p in ranked if position(p) != "Goalkeeper"]
    chosen, spare = others[:10], [p for p in others[10:] if position(p) == "Defender"]
    while spare and sum(position(p) == "Defender" for p in chosen) < DEFENDERS:
        # Injuries can leave a back line too short, so bring in the next defender.
        chosen.remove([p for p in chosen if position(p) != "Defender"][-1])
        chosen.append(spare.pop(0))
    return keepers + chosen if len(keepers + chosen) == 11 else []


def lineup_record(info):
    """How many of the eleven starters the same method would have got right so far."""
    right = []
    for history in info["histories"].values():
        for i, h in enumerate(history):
            started = {a["player"] for a in h["rows"] if a["started"]}
            guess = likely_lineup(history[:i], info["squads"], h["out"])
            # A few matches in the source are missing a starter, so they are skipped.
            if len(started) == 11 and guess:
                right.append(len(started & set(guess)))
    return {"lineups": len(right), "right": round(sum(right) / len(right), 1)} if right else None


# ---------------------------------------------------------------- rest

def club_schedule(current, cups):
    """club -> day -> (kick-off, whether it is decided), in every competition we know about.
    Clubs from leagues that are not covered are left out, because most of their matches are unknown."""
    schedule = defaultdict(dict)
    for league, matches in current.items():
        if league != CHAMPIONS_LEAGUE:
            for m in matches:
                for club in (m["home"], m["away"]):
                    schedule[club][m["kickoff"].date()] = m["kickoff"], not m["undated"]
    for m in current.get(CHAMPIONS_LEAGUE, ()):
        for club in (m["home"], m["away"]):
            if club in schedule:
                schedule[club].setdefault(m["kickoff"].date(), (m["kickoff"], not m["undated"]))
    for c in cups:
        if c["club"] in schedule:
            schedule[c["club"]].setdefault(c["kickoff"].date(), (c["kickoff"], True))
    return schedule


def rest(club, m, schedule):
    """Days since the club's last match in any competition, and matches in the last 30 days."""
    earlier = [(kickoff, decided) for kickoff, decided in schedule.get(club, {}).values() if kickoff < m["kickoff"]]
    if not earlier or m["undated"] or not max(earlier)[1]:
        return None, None
    return ((m["kickoff"].date() - max(earlier)[0].date()).days,
            sum(kickoff >= m["kickoff"] - timedelta(days=30) for kickoff, _ in earlier))


# ---------------------------------------------------------------- website data

def add_to_page(page, info, current, schedule, now, england=None):
    """Add rest days to every match and team news to each club's next one, and write
    one file per club with its players and all their matches. Returns True once it is done."""
    league = page["league"]
    by_match = {(m["gameweek"], m["home"], m["away"]): m for m in current}
    for entry in page["matches"]:
        m = by_match[entry["gw"], entry["home"], entry["away"]]
        pair = [rest(club, m, schedule) for club in (m["home"], m["away"])]
        entry["rest"], entry["busy"] = [days for days, _ in pair], [count for _, count in pair]
    if info is None:
        return True

    upcoming = {}
    for m in sorted(current, key=lambda m: m["kickoff"]):
        if m["home_goals"] is None and m["kickoff"] > now:
            upcoming.setdefault(m["home"], m)
            upcoming.setdefault(m["away"], m)
    if not info["injuries"]:
        _note_absences(league, info, upcoming, now, england)

    squads, scores, histories = info["squads"], key_scores(info), info["histories"]
    page["team_news"] = info["checked"].strftime("%Y-%m-%dT%H:%MZ")
    page["lineups"] = lineup_record(info)

    written, where = set(), SITE_CLUBS / league
    where.mkdir(parents=True, exist_ok=True)
    for club, about in page["clubs"].items():
        about["page"] = slug(club)
        about["injuries"] = info["injuries"] or club in _clubs(england)
        history = histories.get(club, [])
        about.update(_running(history))
        out = {p for p, s in squads.items() if s["club"] == club and premier_league.ruled_out(s["status"], s["chance"])}
        # Players who have since left the club cannot start for it either.
        gone = {p for p, s in squads.items() if s["club"] != club or s["status"] == "u"}
        lineup, next_match = [], upcoming.get(club)
        if next_match:
            if not about["injuries"]:
                out |= info["absences"].out(league, club, next_match["kickoff"].date())  # not only the regulars
            lineup = likely_lineup(history, squads, out | gone, _reserves(info, club, next_match["kickoff"].date()))
        about["next"] = [next_match["home"], next_match["away"]] if next_match else None
        # Only the certain ones, because the page says that the club is without them.
        about["without"] = [squads[p]["name"] for p in _top_players(club, squads, scores, 3)
                            if premier_league.ruled_out(squads[p]["status"], squads[p]["chance"]) and squads[p]["status"] != "m"]
        path = where / (slug(club) + ".json")
        path.write_text(json.dumps(_club_file(league, club, about["injuries"], squads, scores, history, lineup),
                                   ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        written.add(path)
    for path in where.glob("*.json"):
        if path not in written:
            path.unlink()  # a club that is no longer in the competition
    return True


def _note_absences(league, info, upcoming, now, england):
    """Mark who may be missing from each club's next match. s: certain to be suspended, m: due a ban
    or not seen lately. The other letters are explained in premier_league.ruled_out."""
    absences, english = info["absences"], info.get("english", {})
    for player, p in info["squads"].items():
        club = p["club"]
        history = info["histories"].get(club)
        if not history:
            continue  # he has moved to a club that is not in this competition
        next_match = upcoming.get(club)
        day = next_match["kickoff"].date() if next_match else now.date() + timedelta(days=1)
        ban = absences.ban(league, club, player, day)
        if ban:
            p.update(status=ban[0], note=ban[1])
        elif club in _clubs(england):
            # England's clubs have a list of injuries. Its suspensions don't count in Europe.
            theirs = england["squads"].get(english.get(player))
            if theirs and theirs["status"] in "diu":
                p.update(status=theirs["status"], chance=theirs["chance"], note=theirs["note"])
        elif absences.missed(club, player, day) and _is_regular(player, history):
            p.update(status="m", note=absences.note(club, player, day), missed=absences.missed(club, player, day))


def _is_regular(player, history):
    """Whether he started at least half of the club's matches in the weeks up to his last one."""
    last = max((i for i, h in enumerate(history) if any(a["player"] == player for a in h["rows"])), default=-1)
    sheets = history[max(0, last - RECENT_MATCHES + 1):last + 1]
    return len(sheets) >= ENOUGH_MATCHES and 2 * sum(a["started"] for h in sheets for a in h["rows"] if a["player"] == player) >= len(sheets)


def _clubs(info):
    return info["histories"] if info else ()


def _reserves(info, club, day):
    """Who comes next if too few recent players are available: the dearest in the Premier League's
    fantasy game, or elsewhere those seen most recently and then those who have played most."""
    here = [p for p, s in info["squads"].items() if s["club"] == club and s["status"] != "u" and not premier_league.ruled_out(s["status"], s["chance"])]
    if info["injuries"]:
        return sorted(here, key=lambda p: -float(info["squads"][p]["price"]))
    seen = info["absences"].seen.get(club, {})
    return sorted(here, key=lambda p: (info["absences"].missed(club, p, day), -len(seen.get(p, ())), p))


def slug(club):
    """The club's name as it appears in addresses and file names, such as atletico-madrid."""
    return "".join(c if c.isalnum() else "-" for c in _plain(club))


def _top_players(club, squads, scores, count):
    here = [p for (c, p) in scores if c == club and squads.get(p, {}).get("club") == club and squads[p]["status"] != "u"]
    return sorted(here, key=lambda p: -scores[club, p]["score"])[:count]


def _running(history):
    """Average sprints and distance per match, for matches where they were measured."""
    sprints, distance = [], []
    for h in history:
        if sum(a.get("distance") or 0 for a in h["rows"]) > 80000:
            sprints.append(sum(a["sprints"] or 0 for a in h["rows"]))
            distance.append(sum(a["distance"] or 0 for a in h["rows"]) / 1000)
    if not sprints:
        return {}
    return {"sprints": round(sum(sprints) / len(sprints)), "distance": round(sum(distance) / len(distance), 1)}


def _club_file(league, club, injuries, squads, scores, history, lineup):
    stats = premier_league.STAT_NAMES if league == PREMIER_LEAGUE else OTHER_STATS
    log, matches = defaultdict(list), []
    for i, h in enumerate(history):
        m = h["match"]
        matches.append({"gw": m["gameweek"], "kickoff": m["kickoff"].strftime("%Y-%m-%dT%H:%MZ"), "home": m["home"], "away": m["away"],
                        "score": [m["home_goals"], m["away_goals"]]})
        for a in h["rows"]:
            log[a["player"]].append([i, int(a["started"])] + [_number(a[name]) for name in stats])

    players = []
    for p, s in squads.items():
        here = s["club"] == club and s["status"] != "u"
        if not here and p not in log:
            continue
        score = scores.get((club, p))
        players.append({
            "id": p, "name": s["name"], "full": s["full_name"], "position": s["position"],
            "key": score["score"] if score else 0,
            "shares": [round(score[k], 3) for k in ("chances", "defending", "playing")] if score else None,
            "status": s["status"] if here else "left", "chance": s["chance"], "note": tidy_note(s["note"]) if here else "",
            "cards": s["cards"],
        })
        extra = {"short": s.get("short"), "spot": s.get("spot"), "missed": s.get("missed") if here else None}
        players[-1].update((k, v) for k, v in extra.items() if v and v != s["name"])
    players.sort(key=lambda p: (-p["key"], p["name"]))
    return {"league": league, "club": club, "injuries": injuries, "players": players, "matches": matches, "stats": ["match", "started"] + stats,
            "log": {str(p): rows for p, rows in log.items()}, "lineup": lineup}


def tidy_note(note):
    """'Thigh injury - Expected back 30 Dec' becomes 'Thigh injury, expected back 30 Dec'."""
    what, dash, then = note.partition(" - ")
    return what + ", " + then[:1].lower() + then[1:] if dash else note


def _number(value):
    return value if value is None or isinstance(value, str) else int(value) if value == int(value) else value
