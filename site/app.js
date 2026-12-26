/* Draws the home page: the fixtures and the record of one competition at a time. */
{
  let scarves = [];

  /* ----------------------------------------------------------- a match */

  function drawMatch(match, order) {
    const home = page.clubs[match.home], away = page.clubs[match.away];
    const widths = wholePercents(match.p);
    const came = match.score ? outcome(match.score) : null;
    const wools = matchWool(home, away);

    const middle = make('div', { className: 'middle' });
    if (match.score) {
      middle.classList.add('score');
      middle.append(make('span', { textContent: scoreline(match.score) }));
    } else {
      middle.append(make('b', { textContent: 'Draw' }), make('span', { textContent: widths[1] + '%' }));
    }

    const canvas = make('canvas');
    canvas.setAttribute('aria-hidden', 'true'); // the same numbers are in the text above it
    canvas.style.setProperty('--wait', order * 0.07 + 's');
    const scarf = {
      canvas,
      options: {
        widths, wools, came,
        words: [[match.home, home.short || match.home, home.code], ['Draw'], [match.away, away.short || match.away, away.code]],
      },
    };
    scarves.push(scarf);

    const summary = make('summary', {},
      make('div', { className: 'odds' },
        make('div', { className: 'side' }, make('b', { textContent: match.home }), make('span', { textContent: widths[0] + '%' })),
        middle,
        make('div', { className: 'side away' }, make('b', { textContent: match.away }), make('span', { textContent: widths[2] + '%' }))),
      ...drawForms(match),
      ...drawTally(match),
      make('div', { className: 'scarf' }, canvas),
      make('div', { className: 'more' }, make('span', { textContent: footnote(match, widths, came) }), icon('M6 9l6 6 6-6')));

    const box = make('details', { className: 'match' }, summary);
    box.addEventListener('toggle', () => {
      if (box.open && box.children.length === 1) box.append(drawDetail(match, wools), ...(page.team_news ? [drawTeamNews(match, wools)] : []));
      knit(scarf.canvas, scarf.options); // an open match takes the full width
    });
    return box;
  }

  /* A club's last five results in this competition and season before a match, oldest first. */
  function lastFive(club, before) {
    return page.matches.filter(m => m.score && m.kickoff < before && (m.home === club || m.away === club))
      .sort((a, b) => a.kickoff.localeCompare(b.kickoff)).slice(-5)
      .map(m => {
        const home = m.home === club, [own, theirs] = home ? m.score : [...m.score].reverse();
        const [letter, how] = own > theirs ? ['W', 'Won'] : own < theirs ? ['L', 'Lost'] : ['D', 'Drew'];
        return { letter, text: `${how} ${own}–${theirs} ${home ? 'v ' + m.away : 'at ' + m.home}` };
      });
  }

  function drawForms(match) {
    const forms = [match.home, match.away].map(club => {
      const results = lastFive(club, match.kickoff);
      const badges = results.map(({ letter, text }) => {
        const badge = make('span', { className: 'result ' + letter, title: text, textContent: letter });
        badge.setAttribute('aria-hidden', 'true'); // read out in full below
        return badge;
      });
      return make('div', { className: 'form' }, ...badges,
        ...(results.length ? [make('span', { className: 'unseen', textContent: `${club}, latest results, oldest first: ${results.map(r => r.text).join(', ')}.` })] : []));
    });
    if (!forms.some(form => form.children.length)) return []; // the first round of a season
    return [make('div', { className: 'forms' }, forms[0], make('span', { className: 'forms-name', textContent: 'Last five results' }), forms[1])];
  }

  /* The earlier matches between the same two clubs, in every competition we have, newest first. */
  function meetings(match) {
    const clubs = [match.home, match.away].sort();
    return (page.meetings.pairs[clubs.join('|')] || []).filter(([date]) => date < match.kickoff.slice(0, 10))
      .map(([date, at, home, away, competition]) => ({ date, home: clubs[at], away: clubs[1 - at], score: [home, away], competition }));
  }

  const winner = ({ home, away, score }) => [home, null, away][outcome(score)];

  function drawTally(match) {
    if (!page.meetings) return []; // the job couldn't work them out
    const past = meetings(match);
    if (!past.length) return [make('div', { className: 'tally none' }, make('span', { textContent: `No meetings since ${page.meetings.since}` }))];
    const count = club => past.filter(m => winner(m) === club).length;
    const many = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
    const wins = club => make('b', {}, make('span', { className: 'unseen', textContent: club + ' ' }), many(count(club), 'win'));
    return [make('div', { className: 'tally' }, wins(match.home), make('span', { textContent: `Past meetings, ${many(count(null), 'draw')}` }), wins(match.away))];
  }

  function drawMeetings(match) {
    const past = meetings(match), since = page.meetings.since;
    const box = make('div', { className: 'meetings' }, make('h3', { textContent: 'Past meetings' }));
    const show = number => past.slice(0, number).map(m => {
      const name = club => make(winner(m) === club ? 'b' : 'span', { textContent: club });
      return make('li', {},
        make('p', {}, name(m.home), ` ${scoreline(m.score)} `, name(m.away)),
        make('span', { textContent: when(m.date, { day: 'numeric', month: 'long', year: 'numeric' }) + (m.competition ? ', ' + m.competition : '') }));
    });
    if (past.length) {
      const list = make('ul', {}, ...show(5));
      box.append(list);
      if (past.length > 5) {
        const all = make('button', { type: 'button', textContent: `Show all ${past.length} meetings` });
        const holder = make('div', { className: 'switch' }, all);
        all.addEventListener('click', () => {
          list.replaceChildren(...show(past.length));
          holder.remove();
          list.tabIndex = -1; // so that the keyboard carries on from here
          list.focus({ preventScroll: true });
        });
        box.append(holder);
      }
    }
    box.append(make('p', { className: 'quiet', textContent: (past.length ? 'League and Champions League matches' : 'They have not met in a league or Champions League match')
      + ` since ${since}. Domestic cups and other European matches aren’t in our data.` }));
    return box;
  }

  function footnote(match, widths, came) {
    if (match.score) {
      const what = [`a ${match.home} win`, 'a draw', `a ${match.away} win`][came];
      // Matches from before the site went live were forecast afterwards, so say so.
      return `${match.kind === 'live' ? 'We gave' : 'We’d have given'} ${what} ${widths[came]}%`;
    }
    if (hasTime(match.kickoff) && new Date(match.kickoff) < Date.now()) return 'Forecast locked, waiting for the result';
    const absent = (page.team_news ? [match.home, match.away] : []).filter(club => isNext(match, club) && page.clubs[club].without.length)
      .map((club, i) => `${club} ${i ? '' : 'are '}without ${listed(page.clubs[club].without)}`);
    return 'Likeliest scores ' + likeliest(match).map(s => s.name).join(', ') + (absent.length ? '. ' + absent.join(', ') : '');
  }

  function likeliest(match) {
    const all = [];
    match.grid.forEach((row, h) => row.forEach((v, a) => {
      if (h < 5 && a < 5) all.push({ name: scoreline([h, a]), chance: v / 1000 }); // the last row and column mean "5 or more"
    }));
    return all.sort((x, y) => y.chance - x.chance).slice(0, 3);
  }

  function drawDetail(match, wools) {
    const labels = ['0', '1', '2', '3', '4', '5+'];
    const top = Math.max(...match.grid.flat());
    const night = isNight(), paper = night ? [0, 0, 0] : [255, 255, 255];
    // White wool would vanish on a white page and black wool on a black one,
    // so those clubs are shown in their second colour here.
    const tints = wools.map(one => {
      const light = luminance(rgb(one.base));
      return rgb((night ? light < 0.03 : light > 0.8) ? one.stripe : one.base);
    });

    const table = make('table', { className: 'grid' });
    table.append(make('caption', { textContent: 'Chance of each score' }));
    const across = make('tr', {}, make('td', { className: 'slim' }), make('td', { className: 'slim' }),
      make('th', { className: 'away-goals', colSpan: 6, scope: 'colgroup', textContent: match.away + ' goals' }));
    const head = make('tr', {}, make('td', { colSpan: 2 }));
    labels.forEach(n => head.append(make('th', { className: 'away-goals', scope: 'col', textContent: n })));
    table.append(make('thead', {}, across, head));

    const body = make('tbody');
    match.grid.forEach((row, h) => {
      const line = make('tr');
      if (h === 0) line.append(make('th', { className: 'home-name', rowSpan: 6, scope: 'rowgroup', textContent: match.home + ' goals' }));
      line.append(make('th', { className: 'home-goals', scope: 'row', textContent: labels[h] }));
      row.forEach((v, a) => {
        const fill = mix(paper, tints[h > a ? 0 : h < a ? 2 : 1], 0.08 + 0.72 * v / top);
        const cell = make('td', { textContent: v >= 5 ? Math.round(v / 10) + '%' : '' });
        cell.style.background = css(fill);
        cell.style.color = luminance(fill) > 0.18 ? '#0c0c0c' : '#ffffff';
        if (match.score && Math.min(match.score[0], 5) === h && Math.min(match.score[1], 5) === a) cell.className = 'happened';
        line.append(cell);
      });
      body.append(line);
    });
    table.append(body);

    // The two clubs side by side.
    const clubs = [match.home, match.away], about = clubs.map(club => page.clubs[club]);
    const versus = make('table', { className: 'versus' }, make('thead', {}, make('tr', {},
      make('th', { scope: 'col', textContent: match.home }), make('td'), make('th', { scope: 'col', textContent: match.away }))));
    const rows = make('tbody'), where = page.league === 'champions-league' ? 'competition' : 'league';
    const compare = (name, values) => {
      if (values.some(v => v === null || v === undefined)) return;
      rows.append(make('tr', {}, make('td', { textContent: values[0] }), make('th', { scope: 'row', textContent: name }), make('td', { textContent: values[1] })));
    };
    compare('Expected goals', match.goals.map(g => g.toFixed(1)));
    compare('Attack in the ' + where, about.map(club => place(club.attack)));
    compare('Defence in the ' + where, about.map(club => place(club.defence)));
    compare('Days since last match', match.rest || [null]);
    compare('Matches in the last 30 days', match.busy || [null]);
    compare('Sprints per match', about.map(club => club.sprints));
    versus.append(rows);

    const facts = make('dl', { className: 'facts' });
    const fact = (name, value) => facts.append(make('div', {}, make('dt', { textContent: name }), make('dd', { textContent: value })));
    fact('Three or more goals', percent(match.over));
    fact('Both teams score', percent(match.both));

    const timed = about.every(club => club.scoring);
    const side = make('div', {}, versus, facts, ...(timed ? [drawScoring(clubs, tints)] : []));
    if (match.score) {
      const today = ['places', ...(page.team_news ? ['sprints'] : []), ...(timed ? ['scoring times'] : [])];
      side.append(make('p', { className: 'quiet', textContent: `The ${listed(today)} are from today, not from the day of the match.` }));
    }
    return make('div', { className: 'detail' }, make('div', {}, table, ...(page.meetings ? [drawMeetings(match)] : [])), side);
  }

  /* When the two clubs score: their best half, their best ten minutes and all their goals in ten bands. */
  const BANDS = ['1–10', '11–20', '21–30', '31–40', '41–50', '51–60', '61–70', '71–80', '81–90', 'After 90'];

  function drawScoring(clubs, tints) {
    const about = clubs.map(club => page.clubs[club].scoring);
    const goals = n => `${n} goal${n === 1 ? '' : 's'}`;
    const table = make('table', { className: 'times' }, make('thead', {}, make('tr', {},
      make('th', { scope: 'col', textContent: clubs[0] }), make('td'), make('th', { scope: 'col', textContent: clubs[1] }))));
    const best = (name, answers) => make('tr', { className: 'best' }, ...[answers[0], null, answers[1]].map(answer => answer
      ? make('td', {}, make('b', { textContent: answer[0] }), make('span', { textContent: answer[1] }))
      : make('th', { scope: 'row', textContent: name })));

    const half = ({ halves: [first, second] }) => !(first + second) ? ['None yet', 'no goals'] : first === second ? ['Level', `${first} in each half`]
      : [first > second ? 'First' : 'Second', `${Math.max(first, second)} of ${goals(first + second)}`];
    const ten = ({ bands }) => {
      const most = Math.max(...bands), tied = BANDS.filter((_, i) => bands[i] === most);
      if (!most) return ['None yet', 'no known minutes'];
      return tied.length > 2 ? ['No clear one', `${goals(most)} each in ${tied.length} of them`] : [listed(tied), goals(most) + (tied.length > 1 ? ' each' : '')];
    };
    table.append(make('tbody', {}, best('Best half', about.map(half)), best('Best ten minutes', about.map(ten))));

    const longest = Math.max(1, ...about.flatMap(club => club.bands));
    table.append(make('tbody', { className: 'bands' }, ...BANDS.map((name, i) => {
      const cells = about.map(({ bands }, k) => {
        const bar = make('i');
        bar.style.setProperty('--long', bands[i] / longest);
        bar.style.background = css(tints[k ? 2 : 0]);
        const top = bands[i] && bands[i] === Math.max(...bands);
        return make('td', { title: `${clubs[k]}, ${name === 'After 90' ? 'after 90 minutes' : 'minutes ' + name}: ${goals(bands[i])}` },
          make('div', {}, bar, make(top ? 'b' : 'span', { textContent: bands[i] })));
      });
      return make('tr', {}, cells[0], make('th', { scope: 'row', textContent: name }), cells[1]);
    })));

    // The source doesn't have the minute of every goal.
    const missing = about.map(({ goals, bands }) => goals - bands.reduce((a, b) => a + b));
    const gaps = clubs.map((club, k) => missing[k] && `${missing[k]} of the ${goals(about[k].goals)} by ${club}`).filter(Boolean);
    const halves = about.every(club => club.halves[0] + club.halves[1] === club.goals);
    return make('div', { className: 'scoring' }, make('h3', { textContent: 'When they score' }), table,
      make('p', { className: 'quiet', textContent: `Goals in ${inText()} this season. Added time at the end of the first half counts in 41–50.`
        + (gaps.length ? ` Our source has no minute for ${listed(gaps)}, so ${halves ? 'those are missing from the bars' : 'those are left out'}.` : '') }));
  }

  /* ----------------------------------------------------------- a round */

  function showRound(round) {
    const matches = page.matches.filter(m => m.gw === round).sort((a, b) => a.kickoff.localeCompare(b.kickoff) || a.home.localeCompare(b.home));
    const slots = new Map();
    matches.forEach(m => slots.set(m.kickoff, [...(slots.get(m.kickoff) || []), m]));

    // Two kick-offs with one match each share a row, if the screen is wide enough.
    const groups = [...slots.values()], half = new Set();
    for (let i = 0; i < groups.length; i++) {
      let run = 0;
      while (groups[i + run]?.length === 1) run++;
      for (let k = run % 2; k < run; k++) half.add(i + k);
      i += run;
    }

    scarves = [];
    let order = 0;
    $('matches').replaceChildren(...[...slots].map(([time, group], i) =>
      make('section', { className: 'slot' + (group.length > 1 ? ' several' : half.has(i) ? ' half' : '') },
        make('h2', { textContent: hasTime(time) ? `${day(time)}, ${clock(time)}` : `Around ${shortDay(time)}, dates and times to be confirmed` }),
        make('div', {}, ...group.map(m => drawMatch(m, order++))))));
    knitAll();

    $('round').value = round;
    $('earlier').disabled = round <= rounds()[0];
    $('later').disabled = round >= rounds().at(-1);
    $('round-note').textContent = roundNote(matches);
  }

  function roundNote(matches) {
    const played = matches.filter(m => m.score);
    if (played.length === matches.length) {
      const right = played.filter(m => m.p[outcome(m.score)] === Math.max(...m.p)).length;
      return `The favourite came in ${right} times out of ${played.length}. The half that kept its colour is what happened.`;
    }
    return matches.some(m => hasTime(m.kickoff) && !m.score) ? 'Kick-off times are in your time zone.' : 'Leagues usually confirm these a few weeks ahead.';
  }

  const rounds = () => page.rounds.map(([number]) => number);
  const knitAll = () => scarves.forEach(s => knit(s.canvas, s.options));
  const redraw = () => {
    if (page) showRound(Number($('round').value));
    if (page?.team_news) showClub($('club').value);
    redrawTips();
  };

  /* ----------------------------------------------------------- the record */

  function showRecord() {
    const { season, live, tested } = page.record;
    $('record-title').textContent = season.matches
      ? `The favourite has won ${season.favourite_won} of ${season.matches} ${page.name} matches this season`
      : `No ${page.name} matches yet this season`;
    $('record-note').textContent = season.matches
      ? `Backing the home side every time would have got ${season.home_won}. Another ${season.drawn} were draws, which count as a miss.`
      : 'The record starts after the first match.';

    const names = b => b.from === 0 ? `Under ${Math.round(100 * b.to)}%` : b.to === 1 ? `Over ${Math.round(100 * b.from)}%` : `${Math.round(100 * b.from)} to ${Math.round(100 * b.to)}%`;
    $('bands').replaceChildren(...tested.bands.map(b => {
      const bar = make('div', { className: 'bar' }, make('i'), make('u'));
      bar.children[0].style.width = 100 * b.happened + '%';
      bar.children[1].style.left = 100 * b.said + '%';
      return make('div', { className: 'band', title: `${b.count} forecasts` }, make('span', { textContent: names(b) }), bar, make('strong', { textContent: percent(b.happened) }));
    }));
    const key = make('div', { className: 'key' },
      make('span', {}, make('i'), 'How often it happened'), make('span', {}, make('u'), 'What we said on average'));
    const seasons = tested.seasons.map(s => s.replace('-', '/')).join(' and ');
    $('bands').append(key, make('p', { className: 'key', textContent: `${tested.matches} matches from ${seasons}.` }));

    const first = page.matches.filter(m => m.kind === 'live').sort((a, b) => a.kickoff.localeCompare(b.kickoff))[0];
    const start = first ? shortDay(first.kickoff) : null;
    $('live-note').textContent = 'Forecasts refresh every two hours, then freeze when the match starts. '
      + (live.matches ? `Live since ${start}, the favourite has won ${live.favourite_won} of ${live.matches}. ` : start ? `The first live ones are for ${start}. ` : '')
      + 'Earlier matches were forecast afterwards, with the model shown only results from before each match day.';
    if (page.lineups) $('lineup-note').textContent = `On average, ${page.lineups.right} of the 11 starters were right across ${page.lineups.lineups} line-ups this season.`;
    $('lineup-block').hidden = !page.lineups;
  }

  /* ----------------------------------------------------------- one competition */

  const LEAGUES = [...$('leagues').children].map(link => link.hash.slice(1));
  const loading = {};
  function load(league) {
    loading[league] ||= fetch(`data/${league}.json`, { cache: 'no-cache' })
      .then(answer => { if (!answer.ok) throw new Error(answer.status); return answer.json(); })
      .then(data => { pages[league] = data; });
    loading[league].catch(() => delete loading[league]); // so that it can be tried again
    return loading[league];
  }

  let chosen = null;
  async function showLeague(league, round, club) {
    chosen = league;
    [...$('leagues').children].forEach(link => {
      if (link.hash.slice(1) === league) link.setAttribute('aria-current', 'true');
      else link.removeAttribute('aria-current');
    });
    if (!pages[league]) $('matches').replaceChildren(make('p', { className: 'wait', textContent: 'Loading the forecasts…' }));
    try {
      await load(league);
    } catch (problem) {
      console.error(problem);
      if (chosen === league) $('matches').replaceChildren(make('p', { className: 'wait', textContent: 'The forecasts didn’t load. Check your connection and reload the page.' }));
      return;
    }
    if (chosen !== league) return; // another one was chosen while this one loaded
    page = pages[league];
    $('round').replaceChildren(...page.rounds.map(([value, textContent]) => make('option', { value, textContent })));
    startClubs(clubFromAddress(club));
    showRound(rounds().includes(round) ? round : page.gameweek);
    showRecord();
    $('updated').textContent = `Updated ${day(page.updated)} at ${clock(page.updated)}` + (page.results_to ? `, with results up to ${shortDay(page.results_to)}.` : '.');
  }

  /* ----------------------------------------------------------- addresses */

  /* Everything has an address that can be shared: a competition (#la-liga), a round in it
     (#la-liga-18) or a club (#la-liga-club-barcelona). The Tips page has #tips and
     #tips-2026-12-26. #gameweek-17 and #club-arsenal are old forms for the Premier League. */
  function fromAddress() {
    const hash = location.hash.slice(1).replace(/^gameweek-/, PREMIER_LEAGUE + '-').replace(/^club-/, PREMIER_LEAGUE + '-club-');
    const league = LEAGUES.find(name => hash === name || hash.startsWith(name + '-'));
    if (!league) return {};
    const rest = hash.slice(league.length + 1);
    return rest.startsWith('club-') ? { league, club: rest.slice(5) } : { league, round: Number(rest) || 0 };
  }

  async function follow(opening) {
    const tips = /^#tips(-|$)/.test(location.hash), changed = $('tips').hidden === tips;
    $('home').hidden = tips;
    $('tips').hidden = !tips;
    document.querySelectorAll('.top nav a').forEach(link => {
      if (tips && link.hash === '#tips') link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
    if (tips) {
      document.title = 'Tips, Half and Half';
      openTips(changed);
      return;
    }
    const { league, round, club } = fromAddress(), before = chosen;
    if (!chosen || (league && league !== chosen)) await showLeague(league || PREMIER_LEAGUE, round, club);
    else if (round && page && round !== Number($('round').value) && rounds().includes(round)) showRound(round);
    document.title = chosen === PREMIER_LEAGUE || !page ? 'Half and Half' : page.name + ', Half and Half';

    const asked = club && page?.team_news && clubFromAddress(club);
    if (asked && asked !== $('club').value) showClub(asked);
    // The place asked for may have been hidden or still empty until now.
    if (opening || changed || before !== chosen || club) document.getElementById(club ? 'clubs' : location.hash.slice(1))?.scrollIntoView();
  }

  const go = round => {
    showRound(round);
    location.hash = chosen + '-' + round;
  };
  const step = by => go(rounds()[rounds().indexOf(Number($('round').value)) + by]);
  $('round').addEventListener('change', e => go(Number(e.target.value)));
  $('earlier').addEventListener('click', () => step(-1));
  $('later').addEventListener('click', () => step(1));
  addEventListener('hashchange', () => follow());
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', redraw);
  new MutationObserver(redraw).observe(document.documentElement, { attributeFilter: ['data-theme'] });

  let last = 0;
  new ResizeObserver(([entry]) => {
    const width = Math.round(entry.contentRect.width);
    if (width && width !== last) { last = width; knitAll(); if (page) knitClub(); }
  }).observe($('matches'));
  follow(true);
}
