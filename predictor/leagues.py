"""The competitions this project covers, in the order the site shows them.

`folder` is where open-matchday keeps each one. The Premier League is downloaded
from FPL Core Insights instead, because that has its player data too, and uses
open-matchday as a second opinion.
"""

PREMIER_LEAGUE = "premier-league"
CHAMPIONS_LEAGUE = "champions-league"

LEAGUES = {
    PREMIER_LEAGUE: {"name": "Premier League", "round": "Gameweek", "folder": "ENG_1_premier-league"},
    "la-liga": {"name": "La Liga", "round": "Matchday", "folder": "ESP_1_la-liga"},
    "bundesliga": {"name": "Bundesliga", "round": "Matchday", "folder": "GER_1_bundesliga"},
    "serie-a": {"name": "Serie A", "round": "Matchday", "folder": "ITA_1_serie-a"},
    "ligue-1": {"name": "Ligue 1", "round": "Matchday", "folder": "FRA_1_ligue-1"},
    CHAMPIONS_LEAGUE: {"name": "Champions League", "round": "Matchday", "folder": "UEFA_1_champions-league"},
}

# Other competitions of the same clubs. They have no forecasts, but show how much rest a club
# has had and who has been playing. Super cups are missing, except for Italy's.
CUPS = {
    "europa-league": "UEFA_1_europa-league",
    "conference-league": "UEFA_1_conference-league",
    "copa-del-rey": "ESP_CUP_copa-del-rey",
    "dfb-pokal": "GER_CUP_dfb-pokal",
    "coppa-italia": "ITA_CUP_coppa-italia",
    "supercoppa-italiana": "ITA_CUP_supercoppa",
    "coupe-de-france": "FRA_CUP_coupe-de-france",
}

# A red card costs at least the next match, and so do these yellow cards, counted over the season.
# In France a ban for yellow cards only starts on the second Tuesday after the match, and it can
# also be served in the cup. The Premier League is not here because its source lists suspensions.
YELLOW_CARDS = {
    "la-liga": {"bans": range(5, 100, 5)},
    "bundesliga": {"bans": range(5, 100, 5)},
    "serie-a": {"bans": (5, 10, 14, 17, *range(19, 100))},
    "ligue-1": {"bans": range(5, 100, 5), "from_second_tuesday": True, "also_in": "coupe-de-france"},
    CHAMPIONS_LEAGUE: {"bans": range(4, 100, 2), "until": 11},  # wiped after the quarter-finals
}

# After its eight matchdays the Champions League goes on with these rounds.
KNOCKOUTS = {9: "Knockout play-offs", 10: "Round of 16", 11: "Quarter-finals", 12: "Semi-finals", 13: "Final"}


def round_name(league, number):
    if league == CHAMPIONS_LEAGUE and number in KNOCKOUTS:
        return KNOCKOUTS[number]
    return "%s %d" % (LEAGUES[league]["round"], number)


def is_knockout(league, kickoff):
    """Champions League matches from February on are knockout matches."""
    return league == CHAMPIONS_LEAGUE and 2 <= kickoff.month <= 6


def knockout_round(kickoff):
    """Which knockout round a date belongs to. UEFA plays them at the same time every year."""
    month, day = kickoff.month, kickoff.day
    if month <= 3:
        return 9 if month == 2 else 10
    if month == 4:
        return 11 if day <= 20 else 12
    return 12 if month == 5 and day <= 20 else 13
