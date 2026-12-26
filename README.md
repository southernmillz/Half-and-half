# Half and Half

Football forecasts, shown as knitted half-and-half scarves. Each scarf is 100 stitches long, one for each percentage point.

**[Open the site](https://southernmillz.github.io/Half-and-half/)**

It covers the Premier League, La Liga, the Bundesliga, Serie A, Ligue 1 and the Champions League. Open a match for the chance of each score, the likely line-ups, key players, who may be missing, rest days and, after the match, every player's statistics. The Tips page has three featured combinations and several others for each match day, fixed before kick-off and marked won or lost after the matches.

It costs nothing to run. GitHub works out new predictions every two hours and hosts the site. There is no server, database or API key.

**Keep it free to use.** The results and players of every league except the Premier League come from [open-matchday](https://github.com/oladeeayo/open-matchday), which allows non-commercial sites that link back to it. The link is in the site's footer. If you want to charge for the site or run it as a business, get permission or switch to a paid source first.

## Put it online

You need a free [GitHub](https://github.com) account and about 10 minutes.

**1. Put the project on GitHub**

1. Install [GitHub Desktop](https://desktop.github.com) and sign in. Dragging the files onto the GitHub website can miss the hidden `.github` folder, and the daily job lives there.
2. Choose **File > Add local repository**, pick this folder, then follow the link to **create a repository**.
3. Select **Publish repository** and untick **Keep this code private**. On its free plan, GitHub only hosts sites from public repositories.

**2. Switch on the site**

1. On github.com, open the repository, then **Settings > Pages**.
2. Under **Build and deployment**, set **Source** to **GitHub Actions**. Nothing else needs filling in.

**3. Start the daily job**

1. Open the **Actions** tab. If GitHub asks, enable workflows.
2. Open **Update predictions** and select **Run workflow**.
3. After two or three minutes, `update` and `publish` should both have a green tick. The site is now at `your-name.github.io/repository-name`, and anyone with that address can open it.

From then on the job runs by itself every two hours, at 17 minutes past the even hours in UTC, and publishes the site each time. GitHub sometimes starts it late.

GitHub's free hosting is not meant for businesses, and it allows about 100 GB of traffic a month. A visit usually takes less than 1 MB, so that is enough for about 100,000 visits.

**With Cloudflare instead**

[Cloudflare Pages](https://pages.cloudflare.com) is free too. Its addresses look like `half-and-half.pages.dev`, without your GitHub name, and the repository can stay private. Do steps 1 and 3 and leave out step 2. The job then skips `publish`, which is fine. After that:

1. In the Cloudflare dashboard, go to **Workers & Pages > Create application**, then follow the link at the bottom to **Pages**.
2. Choose **Import an existing Git repository** and pick this one.
3. Leave the framework and build command empty. Set **Build output directory** to `site`.
4. Select **Save and Deploy**.

Each time the job saves new predictions, Cloudflare should publish them within a minute or two. After the first scheduled run, check that a new deployment appears there.

## Make it yours

| To change | Edit |
|---|---|
| Name, headline and other fixed text | `site/index.html` |
| Page colours, type and layout | `site/style.css` |
| A club's name, code and scarf colours | `predictor/clubs.json` |
| Which competitions there are, and their card rules | `predictor/leagues.py` |
| Scarves and bobbles | `site/knit.js` |
| Team news, line-ups and the clubs section | `site/players.js` |
| The Tips page | `site/tips.js` |
| What goes into each combination | `make_day` in `predictor/tips.py`, and `make_featured` for the featured three |
| The kinds of single predictions | `SINGLES` in `predictor/tips.py`, and their wording in `site/tips.js` |
| How the model learns | `Settings` in `predictor/model.py` |
| How key player scores are weighted | `KEY_WEIGHTS` in `predictor/players.py` |
| Who counts as missing without an injury list | `predictor/absences.py` |

In `clubs.json`, `aliases` are the other spellings a source uses, `base` is the main wool, `stripe` is the second colour, and `ink` is the lettering if the stripe is hard to read. When both clubs play in the same colour, the away scarf is knitted in reverse. A promoted club that isn't listed gets plain teal until you add it. Colour changes reach the site the next time the job runs.

## Run it on your computer

You need Python 3.10 or newer.

```
pip install -r predictor/requirements.txt
python -m predictor.update
python -m http.server --directory site
```

Then open http://localhost:8000. More commands:

```
python -m predictor.backtest    how good the model is
python -m unittest              check that the code still works
python tools/audit.py           check the site's numbers against the sources' own files
python tools/check_site.py      try the whole site in a browser (needs playwright)
```

## How the predictions work

1. **Download.** Premier League fixtures, scores and expected goals (xG) come from FPL Core Insights, which is updated about three times a day. The other competitions come from open-matchday, about once a day. That is usually in the morning, but sometimes only in the afternoon or evening. The job looks for new results every two hours, so they reach the site soon after a source has them, not every two hours.
2. **Learn.** A Dixon-Coles model gives each club an attack and a defence rating. Newer matches count for more: one from 240 days ago counts half as much as one today. Promoted clubs start below average. In the Premier League since 2024/25, ratings learn from 70% xG and 30% goals, because xG is less affected by luck. The other leagues only have xG for a handful of matches so far, so they learn from goals.
3. **Predict.** The two ratings and home advantage give a chance for every scoreline. Added up, those give home win, draw and away win. The total number of goals is pulled a quarter of the way back to the usual total, because in tests the ratings alone were too sure of high-scoring matches.
4. **Freeze.** Each forecast is stored in `data/ledger.csv` and refreshed until kick-off. After that it never changes. Rows marked `replay` are matches from before the project went live. They were predicted afterwards, using only results from before that day.

Each league has a model of its own. The **Champions League** is different, because clubs from different leagues rarely meet. There, all six competitions are fitted together, so a club's league form counts too, and European matches count for longer (half as much after 500 days). Clubs from other countries start a little below average, because their own leagues are not in the data. Trying to learn how strong each league is as well did not make the forecasts better.

Dates and times further ahead are often not decided yet. Those matches are shown as "dates and times to be confirmed".

## Tips

Each day with matches in any of the six competitions gets up to five combinations, made from the forecasts. They are fixed at the first run within three days of the day's first kick-off, and marked by the runs after the matches. Last season had 209 match days, so some days have none.

| Combination | What's in it | Won in tests | Expected |
|---|---|---|---|
| Steady | The two safest picks of the day | 204 of 296 (69%) | 69% |
| Winners | The two strongest favourites | 129 of 274 (47%) | 42% |
| Goals | Two or three picks on goals | 85 of 298 (29%) | 29% |
| Mixed | Two to four picks, each a different kind | 83 of 298 (28%) | 31% |
| Long shot | Three to seven favourites, all to win | 25 of 241 (10%) | 7% |

The tests cover 298 match days from August 2025 to 21 December 2026. The recipes were chosen on earlier seasons. Go by the expected figures: long shots in particular had a lucky autumn in 2026.

- **The record can't be tidied up later.** Each day is written to `data/combinations.csv` once and never changed, even if the forecasts move. If the job misses a match day, that day stays empty.
- **Practice days** are earlier days this season, worked out afterwards from the forecasts of the time. They are shown apart and never counted.
- **Marking** uses the full-time score. A match that is called off or moved by more than 36 hours is ignored, and the other picks still count. In Champions League knockout matches the source may add goals from extra time, so check those yourself.
- **Picks from the same match** depend on each other, so their chance is worked out together instead of being multiplied.
- **Changing the recipes** only affects days that haven't been fixed yet.

Fair odds are 1 divided by the chance. Bookmakers usually pay less than that, so betting on these is likely to lose money over time.

### The featured three

At the top of the Tips page are three featured combinations for each match day, as tables. Each one is a mix:

- **Different picks.** They take turns between a winner, over 1.5 or under 3.5 goals, a bolder pick on goals (over or under 2.5, both teams to score or not), win or draw, and a team to score. From each match comes the likeliest pick of that kind.
- **Different competitions.** The next pick comes from the competition with the fewest picks so far, so every competition playing that day is normally in each combination. On some days only one of them plays, such as between Christmas and New Year.
- **More matches on bigger days.** Up to five matches: all of them. From 6 to 11: five. After that it is half the day's matches, up to ten.

A match can be in more than one of the three, but never with the same pick. A day with a single match has none.

| Combination | Won in tests | Expected |
|---|---|---|
| Featured 1 | 65 of 274 (24%) | 23% |
| Featured 2 | 50 of 274 (18%) | 18% |
| Featured 3 | 41 of 274 (15%) | 14% |

The tests cover the same period as above, on the 274 days with at least two matches. Every match added makes a combination less likely to win. The page shows the chance of each one: with five matches it was 23% on average this season, and with ten it was 5%.

They are fixed and marked by the same rules as the others, but stored in `data/featured.csv` and counted in a record of their own. There is one exception: they began on 26 December 2026, after that day's first match had started. That day they were made from the matches still to come, and the page says so.

### Single predictions

Below the combinations, the Tips page has six lists with one prediction for every match of the day: the winner, over or under 1.5 goals, over or under 2.5 goals, both teams to score, a draw and the correct score. Each one is the likelier side of the forecast, or the likeliest score. The draw list shows the chance of a draw in every match.

| Prediction | Right in tests | Expected |
|---|---|---|
| Winner | 1,493 of 2,792 (53%) | 52% |
| 1.5 goals | 2,192 (79%) | 77% |
| 2.5 goals | 1,636 (59%) | 58% |
| Both teams to score | 1,591 (57%) | 56% |
| Draw | 671 (24%) | 24% |
| Correct score | 326 (12%) | 12% |

The tests cover every match from August 2025 to 21 December 2026 in the six competitions. The site works these figures out again on every run.

These lists are not written to a file of their own. They come from `data/ledger.csv`, where forecasts can move until kick-off and never after it, and no match is left out, so nothing can be picked with hindsight. A match whose forecast was made late is not shown on a recorded day.

## Team news and players

Every competition has team news. It is shown beside the forecasts and never changes them.

**Likely line-ups** use each club's last six matches in the competition, with the newest counting most. Players who are out are left out, and one who was banned gets his place back afterwards. Tested on this season's matches up to 21 December, this is how many of the 11 starters were right on average. The site works it out again on every run.

| | Line-ups tested | Starters right |
|---|---|---|
| Premier League | 249 | 9.2 |
| La Liga | 283 | 8.1 |
| Bundesliga | 198 | 8.8 |
| Serie A | 260 | 8.3 |
| Ligue 1 | 198 | 8.7 |
| Champions League | 105 | 7.9 |

**Who is missing** depends on the source.

- *Premier League:* injuries and suspensions come from the fantasy game's own player notes. English clubs keep their injuries in the Champions League too.
- *Everywhere else* the free data has no injuries, so `predictor/absences.py` works out who may be missing from past team sheets. It doesn't know why somebody was away.
  - A red card costs the next match. That was right 107 times out of 107 this season.
  - So do yellow cards: the fifth, tenth and so on in the leagues, and the fourth, sixth and so on in the Champions League. That was right 28 times out of 33. All five misses were in Spain, where clubs can appeal against a card.
  - A regular who missed the last league match, and hasn't played in a cup or in Europe since, is listed too. After missing one match, players were back for the next one 45% of the time. After two it was 28%.

**Key player scores** add up a player's share of three things, over the matches he was available for: the club's chances (60%), its defending, or saves for a keeper (25%), and its minutes (15%). The most relied-on player in the competition scores 100. The weights are a judgement, not something the data proves. For the Premier League, chances are xG plus expected assists, and defending is tackles, interceptions, blocks and clearances. The other leagues have no such figures, so chances are estimated from shots, goals and assists, and defending from the player's position. Scores made that way for the Premier League came close to its real ones, with a correlation of 0.96.

**Rest days** count the league, national cups and Europe. Super cups are not in the data, except for Italy's. Champions League clubs from countries outside the five leagues have no rest days, because their league matches are not here.

**Last five results** are shown above each scarf, oldest first: W for a win, D for a draw and L for a loss. They count this season's matches in the same competition only, so there are fewer than five early on. A match that has been played shows the results from before it. In Champions League knockout matches the source may add goals from extra time, so a draw after 90 minutes can show as a win or a loss.

**Past meetings** are under the last five results: how often each club won and how often they drew. Open a match for the dates and scores. They count every league and Champions League match between the two clubs in `data/matches`, which starts in 2020/21, and a match that has been played shows only the meetings before it. Domestic cups and other European matches are missing, because the free sources used here have no past scores for them. The caution about extra time applies here too.

**When they score** is in the details of each match: every club's goals in that competition this season by half and in ten bands, nine of ten minutes and one for everything after 90. It comes from open-matchday for all six competitions.

- The best half uses half-time scores, which cover every league match but one so far. The Champions League has none, so there the half comes from the goals with a known minute.
- The source has the minute of every goal in Germany. Elsewhere it lists 82% of them so far this season, and the site says how many are missing for each club.
- Time added on before half-time is written as 46, 47 and so on, which is why it counts in 41 to 50.
- Most league clubs have 20 to 25 goals by Christmas, and only about four of them in their best ten minutes. In the Champions League it is about two. Go by them loosely. They don't change the percentages.

**Line-ups and statistics** appear after each match. Outside the Premier League they include the formation. In the Premier League the source gives positions only, and 11 of this season's first 320 line-ups are missing one starter. The site says so when that happens.

**Minutes marked with ~** are worked out. open-matchday gives the wrong minutes for starters who scored, set up a goal or were booked before they went off, so the job takes them from the substitutions instead. On 1,264 team sheets, a team's minutes added up correctly in 25% before this and in 99% after it. The ~ means that more than one player could have been the one who went off at that time.

Confirmed line-ups are not shown before kick-off. They come out 75 minutes before a match, and getting them that quickly needs a paid data service.

Why doesn't team news change the percentages? In a test on 440 Premier League matches from last season and this one, allowing for missing players improved the RPS from 0.2086 to 0.2073, which is too small a gain to rule out luck.

The files are in `data/players`, `data/cups` and `data/goals`. If the Premier League's statistics ever look wrong, delete that season's `appearances.csv` and the next run downloads every match again. The others are downloaded in full on every run.

## How good is it?

The settings were chosen on seasons up to 2024/25. The model was then tested on 2,792 matches that played no part in choosing them, from August 2025 to 21 December 2026:

| | Matches | Favourite won | Log loss | Log loss of the league's averages |
|---|---|---|---|---|
| Premier League | 540 | 48% | 1.027 | 1.087 |
| La Liga | 552 | 53% | 0.972 | 1.061 |
| Bundesliga | 432 | 55% | 0.982 | 1.063 |
| Serie A | 540 | 55% | 0.980 | 1.078 |
| Ligue 1 | 431 | 52% | 1.001 | 1.063 |
| Champions League | 297 | 59% | 0.926 | 1.020 |

Log loss scores the percentages rather than just the pick, and lower is better. The last column is what you get by giving every match the same chances. Across all six, the percentages were close to what happened: results given 40 to 50% happened 45% of the time, and those given 50 to 60% happened 55% of the time. Clear favourites did slightly better than forecast.

It has not been compared with bookmakers' odds. Expect bookmakers to be better, because they know about injuries and line-ups and this model doesn't. The forecasts are not betting advice.

## If something goes wrong

If one competition can't be downloaded, it keeps its saved matches and the others carry on. The run's log has a warning that says why. "503" there means that GitHub's file server was too busy. The next run usually puts that right.

- **The address shows "404" or a page with only this text.** In the repository, check that **Settings > Pages** has **GitHub Actions** as its source. Then start the job again from the **Actions** tab.
- **The forecasts have stopped updating.** GitHub switches off scheduled jobs in public repositories after 60 days without activity. The job's own saves should prevent that. If it does happen, the **Actions** tab has a button to switch it on again.
- **You get an email that a run failed.** Open the **Actions** tab and read the last lines of the run. The site keeps showing its last predictions in the meantime.
- **"Matches are missing results".** A source has probably stopped updating. The Premier League download is in `predictor/premier_league.py` and the others are in `predictor/open_matchday.py`, so another source can replace either one there. [football-data.org](https://www.football-data.org) covers all six competitions with a free key.
- **"Left out one match, because a club already plays that day".** The source has spelled a club in a new way. Add that spelling to the club's `aliases` in `predictor/clubs.json`.
- **"New club".** A club has no colours yet and is shown in plain teal. Add it to `predictor/clubs.json`.
- **A match day has no tips.** The job didn't run in the three days before it. Combinations are never added after the first kick-off.
- **Team news looks old or is missing.** The match details show when it was last updated. A problem with the player files never stops the forecasts. The run's log says what went wrong.
- **The new season isn't showing.** Each competition switches when its source has the fixtures, usually in the summer. Until then it stays on the old season.

## Add another league

open-matchday has 147 competitions, so most leagues can be added:

1. Add a line to `predictor/leagues.py`, with the league's folder name on open-matchday.
2. Put at least two past seasons in `data/matches/<league>`, in the same format as the others. The model needs them to learn from. [openfootball](https://github.com/openfootball) has many.
3. Add the clubs to `predictor/clubs.json`.
4. Add a link to the row of competitions in `site/index.html`, with the same short name as in step 1.
5. For team news, add its card rules and its cup to `predictor/leagues.py`. Without them, bans for yellow cards and cup matches are left out.

## Work on it with Claude

`CLAUDE.md` tells Claude what it needs to know: the commands, the rules, and what the sources get wrong. Add the repository to a project on claude.ai, and every new thread there starts by reading it.

## Credits

- Premier League results, xG and player data: [FPL Core Insights](https://github.com/olbauday/FPL-Core-Insights), free to use. Its author asks for a link back, which is in the site's footer.
- Results, fixtures and players of the other competitions: [open-matchday](https://github.com/oladeeayo/open-matchday), free for non-commercial use with a link back. It builds on [fixturedownload.com](https://fixturedownload.com), [OpenLigaDB](https://www.openligadb.de), [football-data.co.uk](https://www.football-data.co.uk) and ESPN.
- Past seasons: [openfootball](https://github.com/openfootball), public domain.
- Typefaces: [Besley](https://github.com/indestructible-type/Besley) and [Libre Franklin](https://github.com/googlefonts/Libre-Franklin), under the SIL Open Font License. The licences are in `site/fonts`.

Not connected with any league or club.
