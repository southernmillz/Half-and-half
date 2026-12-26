# Half and Half: notes for Claude

Football forecasts for six competitions, drawn as knitted half-and-half scarves. A Python job downloads results, fits a model and writes JSON files. A static site shows them. There is no server, database or API key, and it costs nothing to run.

The site is https://southernmillz.github.io/Half-and-half/, and the capital H matters. A commit to `main` that touches `predictor/`, `site/` or `tests/` starts the job, which publishes the site within a few minutes.

README.md explains everything for people, including how each number was tested. This file has what you need before you change something. Keep both up to date.

## Commands

```
pip install -r predictor/requirements.txt
python -m predictor.update              download, predict, fix and mark the tips, write site/data (20 seconds)
python -m predictor.update --offline    the same with the saved files
python -m predictor.backtest            how good the model is
python -m unittest                      the tests (15 seconds)
python tools/audit.py                   does the sums on the site again from the source's own files
python tools/check_site.py              opens the whole site in a browser (2 minutes, needs playwright)
python tools/refresh.py                 after a git pull: tests, audit, how the tips did, and a copy in preview/
python -m http.server --directory site  look at it on http://localhost:8000
```

After any change, run the tests and the audit. After a change to the site, also run `check_site.py` and look at it at 320, 390 and 1280 pixels, in light and dark.

## Rules

- **The record is never tidied up.** Don't change or delete a row in `data/combinations.csv` or `data/featured.csv`, or a forecast in `data/ledger.csv` whose match has kicked off. The site promises this. If one turns out to be wrong, say so on the site instead.
- **Only the job on GitHub adds to the record.** Pull before you start, and leave `data/` and `site/data/` out of your commits (`git restore data site/data` after trying something). Otherwise two runs could fix different tips for the same day.
- Practice days (tips worked out afterwards) and replayed forecasts are shown apart and never count towards the real record.
- Nothing may stop the forecasts. Whatever they can do without, such as team news and tips, goes through `extra()` in `update.py` or catches its own errors, and prints a `::warning::`.
- Team news doesn't change the percentages. In a test on 440 matches it improved the RPS from 0.2086 to 0.2073, which could be luck. Changing that needs a better test first.
- The model's settings were chosen on seasons up to 2024/25, so that everything after them is a fair test. Don't tune anything on 2025/26 or later.
- Every number in the README and on the site was measured. When you change how something works, measure it again or take the number out.
- open-matchday is free for non-commercial sites that link back to it. So no adverts or charges, and the links in the footer stay.
- Stay with sources that are free and need no key, unless the owner asks for something else.

## Where things are

- `predictor/leagues.py`: the competitions, their cups and their card rules. `predictor/clubs.json`: names, other spellings and colours.
- `predictor/premier_league.py` and `predictor/open_matchday.py`: the two sources. `predictor/data.py`: reading, writing and downloading.
- `predictor/model.py`: Dixon-Coles with recent matches counting more. The Champions League is fitted on all six competitions together.
- `predictor/players.py` and `predictor/absences.py`: line-ups, key scores, squads, and who may be missing.
- `predictor/scoring.py`: when clubs score, by half and in ten bands. The files are in `data/goals`.
- `predictor/tips.py`: the combinations, the featured three (`make_featured`) and the single predictions. `predictor/update.py`: the daily job, which ties it all together.
- `site/`: plain HTML, CSS and JavaScript, with no build step and no libraries. `knit.js` draws scarves and bobbles, `players.js` team news and clubs, `tips.js` the Tips page, `app.js` the rest.
- `site/data/<competition>.json` has the matches, `site/data/clubs/<competition>/<club>.json` a club's players, and `site/data/tips.json` the tips. The job writes them all, so don't edit them by hand.
- `.github/workflows/update.yml`: runs every two hours, at 17 minutes past the even hours in UTC, saves the results in the repository, then publishes to GitHub Pages if that is switched on. Cloudflare Pages can follow the repository instead.

## What the sources get wrong

**open-matchday** (all competitions except the Premier League, rebuilt about once a day at varying times)

- Fixtures are in UTC+1 all year, but league results are in London time. 23:00, 00:00 and 01:00 mean that the kick-off is undecided.
- A starter who scored, assisted or was booked and then went off has the wrong minutes. `_mend_minutes` works them out from the substitutions and marks the unsure ones with `about`, shown as ~.
- Position codes depend on the formation. LM is a wing-back beside a back three and a wide midfielder in a 4-4-2. `_spots` sorts that out.
- `goals_*.csv` leaves out about one goal in five, except in Germany, and its running score skips them too. The side is blank in Germany, so `fetch_goals` works it out from that score. Added time before the break is written as 46 and up, like the start of the second half.
- Half-time scores are blank in the Champions League, and some of its results are listed twice under two spellings.
- It has no injuries, almost no xG, and a `shots_faced` column that is always 0.
- In Champions League knockout matches the score may include extra time.

**FPL Core Insights** (Premier League, about three times a day at varying times)

- One result in 2025/26 was wrong, so scores are compared with two other sources.
- A few line-ups are missing one starter. The site says so.
- Injuries are the fantasy game's notes. English clubs keep them in the Champions League, where players are matched by club and name.

**GitHub's file server**, where both come from, is too busy now and then ("503 Backend.max_conn reached"). `download` in `data.py` waits and tries again. The daily job reads through GitHub's API first, with the key that GitHub gives every job. If a competition still can't be read, it keeps its saved matches, and the run's log says so.

**All of them** spell clubs in their own way. A new spelling looks like a new club, and its match is left out if the club already plays that day. The fix is an alias in `clubs.json`.

## Easy to get wrong

- A match day for the tips is a date in England. Combinations are fixed at the first run within three days of the first kick-off, never after it.
- Combinations keep the figures from when they were fixed. The single predictions below them follow the ledger until kick-off, so the two can differ a little for the same match.
- The featured three are stored in `data/featured.csv` with a record of their own, because they started later than the other combinations. The owner wants them mixed, both in kinds of picks and in competitions, with five to ten matches when the day has enough. On their first day, 26 December 2026, they were fixed after the first kick-off from the matches still to come, at the owner's request (`FIRST_FEATURED`). No other day gets that.
- Two clubs can meet twice at the same ground in the Champions League, so `data.key` tells the league phase and the knockout rounds apart.
- At the start of a season some clubs have no matches or players yet, and some files don't exist. A change has to work then too.
- The last five results are worked out in `app.js` from the competition's own matches this season, up to the match they are shown with. Cups can't count, because `data/cups` has no scores.
- Past meetings come from `past_meetings` in `update.py`, for each pair of clubs and from every competition. `app.js` leaves out those that came after the match on show.
- Addresses use plain letters, such as `#la-liga-club-atletico-madrid`. All paths are relative, so the site also works in a subfolder like `name.github.io/half-and-half/`.

## Style of the site

- White page (black in dark mode), pitch green for the record, and colour only from the clubs. The one exception, asked for by the owner, is a club's last five results: green W, orange D and red L. Besley for headings and numbers, Libre Franklin for the rest.
- Sentence case everywhere. No labels in capitals, no middle dots between facts, no arrows after links.
- Plain words. Say what is known and what isn't, and put a warning where the number is.
- Never show a state by colour alone. Things to tap are at least 44 pixels high. Respect reduced motion.
- It has to work on a screen 320 pixels wide, including with names like Mönchengladbach.
