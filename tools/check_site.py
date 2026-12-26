"""Open the site in a real browser and try it out.

    pip install playwright
    python -m playwright install chromium

    python tools/check_site.py                  the site folder
    python tools/check_site.py preview          another copy of it
    python tools/check_site.py site --pictures  also save pictures, in preview-pictures

It follows every kind of address, opens the panels of four rounds in each competition, looks for
names that collide on the pitch and for pages that are wider than the screen, and collects errors.
"""

import csv
import functools
import http.server
import json
import sys
import threading
from collections import Counter
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
LEAGUES = ["premier-league", "la-liga", "bundesliga", "serie-a", "ligue-1", "champions-league"]
PHONE, SMALL, TABLET, LAPTOP = 390, 320, 820, 1280

# An address, what has to be on show and what has to be at the top of the window.
ADDRESSES = [
    ("", "Premier League", None), ("#la-liga", "La Liga", None), ("#serie-a-3", "Serie A", None), ("#serie-a-99", "Serie A", None),
    ("#champions-league", "Champions League", None), ("#gameweek-5", "Premier League", None), ("#record", "Premier League", "record"),
    ("#how", "Premier League", "how"), ("#clubs", "Premier League", "clubs"), ("#nonsense", "Premier League", None),
    ("#club-arsenal", "Premier League / Arsenal", "clubs"), ("#la-liga-club-atletico-madrid", "La Liga / Atlético Madrid", "clubs"),
    ("#bundesliga-club-koln", "Bundesliga / Köln", "clubs"), ("#champions-league-club-club-brugge", "Champions League / Club Brugge", "clubs"),
    ("#ligue-1-club-nobody", "Ligue 1", "clubs"), ("#tips", "Tips", None),
    ("#tips-featured", "Tips", "tips-featured"), ("#tips-draws", "Tips", "tips-draws"), ("#tips-correct-score", "Tips", "tips-correct-score"),
]

COLLISIONS = """news => {
  const box = e => { const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect(); };
  const hit = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1;
  const names = [...news.querySelectorAll('.pitch li')].map(li => ({ name: li.children[1].textContent, box: box(li.children[1]) })), found = [];
  names.forEach((a, i) => names.slice(i + 1).forEach(b => { if (hit(a.box, b.box)) found.push(a.name + ' and ' + b.name); }));
  return found;
}"""

problems = []


def need(true, *what):
    if not true:
        problems.append(" ".join(map(str, what)))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


class Browser:
    def __init__(self, playwright, folder):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(folder)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.address, self.chromium = "http://127.0.0.1:%d/" % server.server_port, playwright.chromium.launch()

    def page(self, width, dark=False):
        page = self.chromium.new_context(viewport={"width": width, "height": 900}, color_scheme="dark" if dark else "light",
                                         reduced_motion="reduce", timezone_id="Africa/Lagos").new_page()
        page.on("pageerror", lambda error: problems.append("An error at %s: %s" % (page.url, error)))
        page.on("console", lambda message: message.type == "error" and problems.append("An error at %s: %s" % (page.url, message.text)))
        return page

    def open(self, page, address):
        page.goto(self.address + address)
        page.wait_for_selector(".match, .tip", state="attached")
        page.wait_for_timeout(600)


def check_addresses(browser):
    for address, wanted, at_top in ADDRESSES:
        page = browser.page(LAPTOP)
        browser.open(page, address)
        shown = page.evaluate("""() => document.querySelector('#home').hidden ? 'Tips' : document.querySelector('#leagues [aria-current]').textContent.trim()""")
        if "/" in wanted:
            shown += " / " + page.evaluate("document.querySelector('#club').value")
        need(shown == wanted, "The address", address or "(none)", "shows", shown, "instead of", wanted)
        if at_top:  # or as near the top as the end of the page allows
            there = page.evaluate("""id => Math.abs(document.getElementById(id).getBoundingClientRect().top) < 24
                || scrollY + innerHeight > document.documentElement.scrollHeight - 3""", at_top)
            need(there, "The address", address, "does not lead to", at_top)
        page.context.close()
    print("%d addresses tried" % len(ADDRESSES))


def check_panels(browser, folder):
    """Open every match of four rounds in each competition."""
    page = browser.page(LAPTOP)
    for league in LEAGUES:
        shown = json.loads((folder / "data" / (league + ".json")).read_text(encoding="utf-8"))
        current, last = shown["gameweek"], shown["rounds"][-1][0]
        counts = Counter()
        for number in sorted({1, max(1, current - 1), current, min(last, current + 1)}):
            page.goto("%s#%s-%d" % (browser.address, league, number))
            page.wait_for_function("n => document.querySelector('#round').value == n", arg=str(number))
            page.wait_for_timeout(250)
            for i in range(page.locator(".match").count()):
                match = page.locator(".match").nth(i)
                match.locator("summary").first.click()
                news = match.locator(".news")
                if not shown.get("team_news") or match.locator(".more").inner_text().startswith("Forecast locked"):
                    continue  # a match that is being played has no team news until its result is in
                page.wait_for_function("e => e.querySelector('.pitch li, .quiet') && !e.textContent.includes('Loading')", arg=news.element_handle())
                men, text = news.locator(".pitch li").count(), news.inner_text()
                counts["panels"] += 1
                counts["with both elevens"] += men == 22
                name = "%s %d, match %d" % (league, number, i + 1)
                need(not any(word in text for word in ("undefined", "NaN", "null")), "A gap in the text of", name)
                need(men in (0, 11, 22) or "missing from the source" in text, name, "has", men, "players on the pitch")
        print("%-17s %s" % (league, ", ".join("%d %s" % (n, what) for what, n in counts.items()) or "no team news yet"))
    page.context.close()


def check_last_five(browser, folder):
    """Work out every club's last five results again, for every match of the season."""
    page, forms = browser.page(LAPTOP), 0
    for league in LEAGUES:
        shown = json.loads((folder / "data" / (league + ".json")).read_text(encoding="utf-8"))
        for number, _ in shown["rounds"]:
            page.goto("%s#%s-%d" % (browser.address, league, number))
            page.wait_for_function("([league, n]) => document.querySelector('#leagues [aria-current]').hash === '#' + league && document.querySelector('#round').value == n", arg=[league, str(number)])
            drawn = page.evaluate("""() => [...document.querySelectorAll('.match')].map(match => [
                ...[...match.querySelectorAll('.side b')].map(b => b.textContent),
                ...(match.querySelector('.forms') ? [...match.querySelectorAll('.form')].map(form => [...form.querySelectorAll('.result')].map(r => r.textContent).join('')) : ['', ''])])""")
            matches = {(m["home"], m["away"]): m for m in shown["matches"] if m["gw"] == number}
            need(len(drawn) == len(matches), league, number, "shows", len(drawn), "matches instead of", len(matches))
            for home, away, *letters in drawn:
                for club, found in zip((home, away), letters):
                    results = []
                    for m in sorted(shown["matches"], key=lambda m: m["kickoff"]):
                        if m["score"] and club in (m["home"], m["away"]) and m["kickoff"] < matches[home, away]["kickoff"]:
                            margin = (m["score"][0] - m["score"][1]) * (1 if club == m["home"] else -1)
                            results.append("W" if margin > 0 else "L" if margin < 0 else "D")
                    need(found == "".join(results[-5:]), league, number, club, "shows the results", found, "instead of", "".join(results[-5:]))
                    forms += 1
    print("%d sets of last five results checked" % forms)
    page.context.close()


def check_meetings(browser, folder):
    """The past meetings on every match of the season, counted again from the saved results."""
    page, tallies, results = browser.page(LAPTOP), 0, []
    for path in (ROOT / "data" / "matches").glob("*/*.csv"):
        with open(path, newline="", encoding="utf-8") as f:
            results += [row for row in csv.DictReader(f) if row["home_goals"]]
    for league in LEAGUES:
        shown = json.loads((folder / "data" / (league + ".json")).read_text(encoding="utf-8"))
        for number, _ in shown["rounds"]:
            page.goto("%s#%s-%d" % (browser.address, league, number))
            page.wait_for_function("([league, n]) => document.querySelector('#leagues [aria-current]').hash === '#' + league && document.querySelector('#round').value == n", arg=[league, str(number)])
            drawn = page.evaluate("""() => [...document.querySelectorAll('.match')].map(match => {
                match.open = true;
                const names = [...match.querySelectorAll('.side b')].map(b => b.textContent);
                return [...names, match.querySelector('.tally').textContent];
            })""")
            page.wait_for_function("[...document.querySelectorAll('.match')].every(match => match.querySelector('.meetings'))")
            page.evaluate("document.querySelectorAll('.meetings button').forEach(button => button.click())")
            lists = page.evaluate("[...document.querySelectorAll('.match')].map(match => [...match.querySelectorAll('.meetings li p')].map(p => p.textContent))")
            matches = {(m["home"], m["away"]): m for m in shown["matches"] if m["gw"] == number}
            for (home, away, tally), listed in zip(drawn, lists):
                past = sorted((r for r in results if {r["home"], r["away"]} == {home, away} and r["kickoff"][:10] < matches[home, away]["kickoff"][:10]),
                              key=lambda r: r["kickoff"], reverse=True)
                won = Counter(r["home"] if int(r["home_goals"]) > int(r["away_goals"]) else r["away"] if int(r["home_goals"]) < int(r["away_goals"]) else None for r in past)
                many = lambda n, word: "%d %s%s" % (n, word, "" if n == 1 else "s")
                wanted = "%s %sPast meetings, %s%s %s" % (home, many(won[home], "win"), many(won[None], "draw"), away, many(won[away], "win")) if past else "No meetings since 2020"
                need(tally == wanted, league, number, "shows", tally, "instead of", wanted)
                need(listed == ["%(home)s %(home_goals)s–%(away_goals)s %(away)s" % r for r in past], league, number, home, away, "lists", listed)
                tallies += 1
    print("%d sets of past meetings checked" % tallies)
    page.context.close()


def check_scoring(browser, folder):
    """The table of when clubs score, on every match of the current round, against the site's data."""
    page, tables = browser.page(PHONE), 0
    for league in LEAGUES:
        shown = json.loads((folder / "data" / (league + ".json")).read_text(encoding="utf-8"))
        browser.open(page, "#%s-%d" % (league, shown["gameweek"]))
        page.evaluate("document.querySelectorAll('.match').forEach(match => { match.open = true; })")
        page.wait_for_function("[...document.querySelectorAll('.match')].every(match => match.querySelector('.detail'))")
        drawn = page.evaluate("""() => [...document.querySelectorAll('.match')].map(match => ({
            clubs: [...match.querySelectorAll('.side b')].map(b => b.textContent),
            rows: [...match.querySelectorAll('.bands tr')].map(row => [...row.querySelectorAll('td')].map(cell => Number(cell.textContent))),
            best: [...match.querySelectorAll('.best')].map(row => [...row.querySelectorAll('td')].map(cell => cell.textContent)) }))""")
        for one in drawn:
            about = [shown["clubs"][club].get("scoring") for club in one["clubs"]]
            if None in about:
                need(not one["rows"], league, one["clubs"], "shows goals that are not in the data")
                continue
            need(one["rows"] == [list(row) for row in zip(*(club["bands"] for club in about))], league, one["clubs"], "shows the goals", one["rows"])
            for text, club in zip(one["best"][0], about):
                first, second = club["halves"]
                need(text.startswith("None" if not first + second else "Level" if first == second else "First" if first > second else "Second"), league, one["clubs"], "best half", text)
            for text, club in zip(one["best"][1], about):
                most = max(club["bands"])
                need(("%d goal" % most if most else "no known") in text, league, one["clubs"], "best ten minutes", text)
            tables += 1
        page.goto("about:blank")
    print("%d tables of when clubs score checked" % tables)
    page.context.close()


def check_singles(browser, folder):
    """Every match of a day is in each of the six lists, and the links above them lead there."""
    shown, page, lists = json.loads((folder / "data" / "tips.json").read_text(encoding="utf-8")), browser.page(PHONE), 0
    for day in (shown["recorded"] + shown["practice"])[:12]:
        browser.open(page, "#tips-" + day["day"])
        while page.locator(".single button").count():
            page.locator(".single button").first.click()
        counts = page.evaluate("[...document.querySelectorAll('.single')].map(one => one.querySelectorAll('li').length)")
        need(counts == [len(day["matches"])] * 6, "The lists of", day["day"], "have", counts, "matches instead of", len(day["matches"]))
        text = page.locator("#singles").inner_text()
        need(not any(word in text for word in ("undefined", "NaN", "null")), "A gap in the lists of", day["day"])
        need(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "The lists are too wide on", day["day"])
        lists += len(counts)
        page.goto("about:blank")
    browser.open(page, "#tips")
    for i in range(page.locator("#singles-links a").count()):
        link = page.locator("#singles-links a").nth(i)
        link.click()
        page.wait_for_timeout(200)
        top = page.evaluate("document.getElementById(location.hash.slice(1)).getBoundingClientRect().top")
        need(-3 < top < 60 or page.evaluate("scrollY + innerHeight > document.documentElement.scrollHeight - 3"), "The link", link.inner_text(), "does not lead to its list")
    print("%d lists of single predictions checked" % lists)
    page.context.close()


def check_featured(browser, folder):
    """The featured combinations are all there, at every width, with a row for each pick."""
    shown = json.loads((folder / "data" / "tips.json").read_text(encoding="utf-8"))
    days = (shown["recorded"] + shown["practice"])[:12]
    for width in (SMALL, PHONE, LAPTOP):
        page = browser.page(width)
        for day in days:
            browser.open(page, "#tips-" + day["day"])
            counts = page.evaluate("[...document.querySelectorAll('.featured')].map(one => one.querySelectorAll('tbody tr').length)")
            need(counts == [len(one["picks"]) for one in day["featured"]], "The featured combinations of", day["day"], "have", counts, "rows")
            text = page.locator("#featured").inner_text()
            need(not any(word in text for word in ("undefined", "NaN", "null")), "A gap in the featured combinations of", day["day"])
            wide = page.evaluate("[...document.querySelectorAll('.featured th, .featured td')].filter(c => c.scrollWidth > c.clientWidth + 1 && getComputedStyle(c.closest('thead') || c).position !== 'absolute').map(c => c.textContent)")
            need(not wide, "Featured text is cut off at", width, "pixels on", day["day"], wide)
            need(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "The featured combinations are too wide on", day["day"], "at", width)
            page.goto("about:blank")
        page.context.close()
    print("%d days of featured combinations checked" % len(days))


def check_sizes(browser, folder):
    """Nothing may be wider than the screen, and names on the pitch may not run into each other."""
    for width in (SMALL, PHONE, TABLET, LAPTOP):
        page, pitches = browser.page(width), 0
        for league in LEAGUES:
            current = json.loads((folder / "data" / (league + ".json")).read_text(encoding="utf-8"))["gameweek"]
            for number in (max(1, current - 1), current):
                page.goto("%s#%s-%d" % (browser.address, league, number))
                page.wait_for_function("n => document.querySelector('#round').value == n", arg=str(number))
                page.wait_for_timeout(200)
                for i in range(min(6, page.locator(".match").count())):
                    match = page.locator(".match").nth(i)
                    match.locator("summary").first.click()
                    try:
                        match.locator(".pitch li").first.wait_for(timeout=2500, state="attached")
                    except Exception:
                        continue  # not this club's next match, or no team news
                    pitches += 1
                    for pair in match.locator(".news").evaluate(COLLISIONS):
                        need(False, "Names collide at %d pixels in %s: %s" % (width, league, pair))
                need(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "The page is wider than a screen of", width, "pixels in", league)
        browser.open(page, "#tips")
        need(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "The Tips page is wider than a screen of", width, "pixels")
        print("%4d pixels: %d pitches looked at" % (width, pitches))
        page.context.close()


def take_pictures(browser):
    where = ROOT / "preview-pictures"
    where.mkdir(exist_ok=True)
    for name, width, dark, address in (("laptop", LAPTOP, False, ""), ("laptop-dark", LAPTOP, True, "#la-liga"), ("phone", PHONE, False, "#la-liga"),
                                       ("clubs", LAPTOP, False, "#la-liga-club-barcelona"), ("tips", LAPTOP, False, "#tips"), ("tips-phone", PHONE, True, "#tips")):
        page = browser.page(width, dark)
        browser.open(page, address)
        if name.startswith(("laptop", "phone")):
            page.locator(".match summary").first.click()
            page.wait_for_timeout(700)
        page.screenshot(path=where / (name + ".png"), full_page=name != "clubs")
        page.context.close()
    print("Pictures are in %s" % where)


def main():
    named = [a for a in sys.argv[1:] if not a.startswith("--")]
    folder = Path(named[0]).resolve() if named else ROOT / "site"
    with sync_playwright() as playwright:
        browser = Browser(playwright, folder)
        check_addresses(browser)
        check_panels(browser, folder)
        check_last_five(browser, folder)
        check_meetings(browser, folder)
        check_scoring(browser, folder)
        check_singles(browser, folder)
        check_featured(browser, folder)
        check_sizes(browser, folder)
        if "--pictures" in sys.argv:
            take_pictures(browser)
        browser.chromium.close()
    print("%d problems%s" % (len(problems), ":" if problems else ". Everything works."))
    for problem in problems[:40]:
        print("  " + problem)
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
