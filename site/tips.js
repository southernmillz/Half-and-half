/* The Tips page: daily combinations, fixed before the first kick-off and marked
   afterwards. Reads data/tips.json. */

const FOLD = { 2: 'double', 3: 'treble', 4: 'four' };
const NUMBER = { 3: 'Three', 4: 'Four', 5: 'Five', 6: 'Six', 7: 'Seven' };
const KINDS = {
  steady: { short: 'Steady', name: n => `Steady ${FOLD[n]}`, about: () => 'The safest picks of the day' },
  winners: { short: 'Winners', tiny: 'Wins', name: () => 'Two winners', about: () => 'The day’s strongest favourites' },
  goals: { short: 'Goals', name: n => `Goals ${FOLD[n]}`, about: () => 'Nothing but goals' },
  mixed: { short: 'Mixed', name: n => `Mixed ${FOLD[n]}`, about: () => 'Every pick is a different kind' },
  long: { short: 'Long shot', tiny: 'Long', name: () => 'Long shot', about: n => `${NUMBER[n]} favourites, all to win` },
};
const PICKS = {
  home: p => `${p.home} to win`, away: p => `${p.away} to win`,
  home_or_draw: p => `${p.home} win or draw`, away_or_draw: p => `${p.away} win or draw`,
  over_1: () => 'Over 1.5 goals', over_2: () => 'Over 2.5 goals', under_2: () => 'Under 2.5 goals', under_3: () => 'Under 3.5 goals',
  both_score: () => 'Both teams to score', not_both: () => 'Not both teams to score',
  home_scores: p => `${p.home} to score`, away_scores: p => `${p.away} to score`,
};
const KNITTED = { over_1: 'Over', over_2: 'Over', under_2: 'Under', under_3: 'Under', both_score: 'Both', not_both: 'Not' };
/* The three featured combinations: every kind of pick, from as many competitions as the day has. */
const FEATURED = {
  featured_1: { name: 'Featured 1', about: 'the likeliest of the three' },
  featured_2: { name: 'Featured 2', about: 'the next likeliest' },
  featured_3: { name: 'Featured 3', about: 'the boldest of the three' },
};
const STATES = { right: 'Right', wrong: 'Wrong', waiting: 'Waiting', void: 'Didn’t count' };
/* One prediction of each kind for every match. `id` is also the address, such as #tips-draws. */
const SINGLES = {
  win: { id: 'tips-wins', link: 'Wins', title: 'win', about: 'The likelier winner of each match. The rest of the chance is a draw or the other side.' },
  over_1: { id: 'tips-1-5-goals', link: '1.5 goals', title: '1.5', about: 'Over means two or more goals in the match, under means one or none.' },
  over_2: { id: 'tips-2-5-goals', link: '2.5 goals', title: '2.5', about: 'Over means three or more goals in the match, under means two or fewer.' },
  both_score: { id: 'tips-both-score', link: 'Both teams to score', title: 'both teams to score', about: 'Yes means each side gets at least one goal.' },
  draw: { id: 'tips-draws', link: 'Draws', title: 'draw', about: 'How likely each match is to end level. It’s rarely the likeliest result, so expect most of these to be wrong.' },
  score: { id: 'tips-correct-score', link: 'Correct score', title: 'correct score', about: 'The likeliest score of each match. There are so many possible scores that most of these will be wrong.' },
};
const SINGLE_PICKS = {
  home: m => shortName(m.home), away: m => shortName(m.away), draw: () => 'Draw',
  over_1: () => 'Over 1.5', under_1: () => 'Under 1.5', over_2: () => 'Over 2.5', under_2: () => 'Under 2.5',
  both_score: () => 'Yes', not_both: () => 'No',
};
const TICK = 'M5 12.5l4.6 4.6L19 7.5', CROSS = 'M6.5 6.5l11 11M17.5 6.5l-11 11';
const DYED = { base: '#0a5a31', stripe: '#ffc93c', ink: '#ffffff' };
const FIRST_DAYS = 8, FIRST_MATCHES = 5;

let tips = null, tipScarves = [];

const allDays = () => [...tips.practice].reverse().concat([...tips.recorded].reverse()); // oldest first
const isPractice = one => !one.made;
const shortName = club => tips.clubs[club].short || club;
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

/* A chance in everyday words, like "2 in 3". */
function inWords(p) {
  if (p < 0.36) return `1 in ${Math.round(1 / p)}`;
  const easy = [[2, 5], [1, 2], [3, 5], [2, 3], [3, 4], [4, 5], [9, 10]];
  const [a, b] = easy.reduce((best, f) => Math.abs(f[0] / f[1] - p) < Math.abs(best[0] / best[1] - p) ? f : best);
  return `${a} in ${b}`;
}

/* ------------------------------------------------------------- opening the page */

function openTips(arriving) {
  if (tips) {
    const wanted = dayFromAddress() || tips.shown || startDay();
    if (wanted !== tips.shown) showDay(wanted);
    goToPlace(arriving);
    return;
  }
  fetch('data/tips.json', { cache: 'no-cache' })
    .then(answer => { if (!answer.ok) throw new Error(answer.status); return answer.json(); })
    .then(data => {
      tips = data;
      const group = (label, days) => {
        const box = make('optgroup', { label });
        box.append(...days.map(d => make('option', { value: d.day, textContent: when(d.day, { weekday: 'short', day: 'numeric', month: 'long' }) })));
        return box;
      };
      if (tips.recorded.length) $('day').append(group('Recorded', tips.recorded));
      if (tips.practice.length) $('day').append(group('Practice', tips.practice));
      $('day').addEventListener('change', e => goToDay(e.target.value));
      const step = by => goToDay(allDays()[allDays().findIndex(d => d.day === $('day').value) + by].day);
      $('day-before').addEventListener('click', () => step(-1));
      $('day-after').addEventListener('click', () => step(1));
      drawCalendars();
      drawTipsRecord();
      showDay(dayFromAddress() || startDay());
      goToPlace(arriving);
      let last = 0;
      new ResizeObserver(([entry]) => {
        const width = Math.round(entry.contentRect.width);
        if (width && width !== last) { last = width; sewTips(); }
      }).observe($('combinations'));
    })
    .catch(problem => {
      console.error(problem);
      $('combinations').replaceChildren(make('p', { className: 'wait', textContent: 'The combinations didn’t load. Check your connection and reload the page.' }));
    });
}

/* An address like #tips-draws leads to that list, any other one to the top of the page. */
function goToPlace(arriving) {
  const list = Object.values(SINGLES).find(kind => '#' + kind.id === location.hash);
  if (list && $(list.id)) $(list.id).scrollIntoView();
  else if (location.hash === '#tips-featured' && !$('featured').hidden) $('tips-featured').scrollIntoView();
  else if (arriving) scrollTo(0, 0);
}

const dayFromAddress = () => {
  const asked = /^#tips-(\d{4}-\d\d-\d\d)$/.exec(location.hash);
  return asked && allDays().some(d => d.day === asked[1]) ? asked[1] : null;
};

/* The next day still to be decided, or failing that the newest one. */
function startDay() {
  const open = [...tips.recorded].reverse().find(d => d.combinations.some(c => c.status === 'waiting'));
  return (open || tips.recorded[0] || tips.practice[0])?.day;
}

function goToDay(iso) {
  showDay(iso);
  history.replaceState(null, '', '#tips-' + iso);
}

function redrawTips() {
  if (!tips) return;
  drawCalendars();
  showDay(tips.shown);
}

/* ------------------------------------------------------------- one day */

function showDay(iso) {
  const one = allDays().find(d => d.day === iso);
  $('day').closest('.week').hidden = !one;
  if (!one) {
    $('practice-note').hidden = true;
    drawSingles(null);
    drawFeatured(null);
    $('combinations').replaceChildren(make('p', { className: 'wait', textContent: `The first combinations appear ${tips.days_ahead} days before the next match day.` }));
    return;
  }
  tips.shown = iso;
  drawSingles(one);
  drawFeatured(one);
  $('day').value = iso;
  const at = allDays().indexOf(one);
  $('day-before').disabled = at === 0;
  $('day-after').disabled = at === allDays().length - 1;
  $('day-note').textContent = dayNote(one);

  tipScarves = [];
  const several = new Set(one.combinations.flatMap(c => c.picks.map(p => p.league))).size > 1; // then each pick says its competition
  const inOrder = Object.keys(KINDS).flatMap(kind => one.combinations.filter(c => c.kind === kind));
  const box = make('div', { className: 'tips' }, ...inOrder.map((c, i) => drawTip(c, i, several)));
  $('combinations').replaceChildren(box);
  $('practice-note').hidden = !isPractice(one);
  sewTips();
}

function dayNote({ made, combinations }) {
  const count = status => combinations.filter(c => c.status === status).length;
  const won = count('won'), settled = won + count('lost'), waiting = count('waiting');
  return (made ? `Fixed on ${shortDay(made)} at ${clock(made)}. ` : '')
    + (settled ? `${won} of ${settled} won${waiting ? `, ${waiting} still waiting` : ''}.` : waiting ? 'Waiting for the matches.' : 'These don’t count, because the matches were moved.');
}

function drawTip(combination, order, several) {
  const { kind, chance, status, picks } = combination, about = KINDS[kind], canvas = make('canvas');
  canvas.setAttribute('aria-hidden', 'true');
  canvas.style.setProperty('--wait', order * 0.09 + 's');
  tipScarves.push({ canvas, combination });
  return make('article', { className: `tip ${status}${kind === 'long' ? ' wide' : ''}` },
    make('header', {},
      make('div', {}, make('h3', { textContent: about.name(picks.length) }), make('p', { textContent: about.about(picks.length) })),
      make('strong', { textContent: percent(chance) })),
    make('div', { className: 'scarf' }, canvas),
    drawVerdict(combination),
    make('ul', { className: 'picks' }, ...picks.map(p => drawPick(p, several))));
}

function drawVerdict({ status, chance, picks }) {
  const line = make('p', { className: 'verdict' });
  const count = state => picks.filter(p => p.status === state).length;
  const badge = (word, path) => { const b = make('b', {}); b.append(icon(path), word); return b; };
  if (status === 'won') line.append(badge('Won', TICK), count('void') ? `${plural(count('right'), 'pick')} right, and ${count('void')} didn’t count` : `Every pick was right`);
  else if (status === 'lost') line.append(badge('Lost', CROSS), `${count('wrong')} of ${plural(picks.length, 'pick')} ${count('wrong') === 1 ? 'was' : 'were'} wrong` + (count('waiting') ? `, ${count('waiting')} still to play` : ''));
  else if (status === 'void') line.append('Doesn’t count, because the matches were moved');
  else if (count('right')) line.append(`${count('right')} right so far, ${count('waiting')} to come`);
  else line.append(`About ${inWords(chance)}, fair odds ${(1 / chance).toFixed(chance < 0.1 ? 0 : 2)}`);
  return line;
}

/* A match day is a date in England. Further east, a late match falls on the next day. */
const kickoff = p => (new Date(p.kickoff).getDate() === Number(tips.shown.slice(8)) ? '' : when(p.kickoff, { weekday: 'short' }) + ' ') + clock(p.kickoff);

function drawPick(p, several) {
  const mark = make('span', { className: 'mark' });
  if (p.status === 'right') mark.append(icon(TICK));
  if (p.status === 'wrong') mark.append(icon(CROSS));
  const said = { right: 'Right. ', wrong: 'Wrong. ', waiting: '', void: 'Didn’t count. ' }[p.status];
  const match = (p.score ? `${p.home} ${scoreline(p.score)} ${p.away}` : `${p.home} v ${p.away}, ${p.status === 'void' ? 'moved or called off' : kickoff(p)}`)
    + (several ? ', ' + tips.leagues[p.league] : '');
  return make('li', { className: p.status }, mark,
    make('p', {}, make('b', {}, make('span', { className: 'unseen', textContent: said }), PICKS[p.pick](p)), make('span', { textContent: match })),
    make('em', { textContent: percent(p.chance) }));
}

/* ------------------------------------------------------------- the featured three */

function drawFeatured(one) {
  $('featured').hidden = $('more').hidden = !one;
  if (!one) return;
  const some = one.featured, made = one.featured_made, since = tips.featured_since;
  const playing = [...new Set(one.matches.map(m => m.league))], begun = one.matches.filter(m => made && m.kickoff <= made).map(m => `${m.home} v ${m.away}`);
  $('featured-about').textContent = some.length
    ? `Each one mixes winners, win or draw, goals and teams to score, and every pick has to be right. A match can be in more than one, but never with the same pick.${playing.length === 1 ? ' The other competitions have no matches on this day.' : ''}${made ? ` Fixed on ${shortDay(made)} at ${clock(made)}.` : ''}${begun.length ? ` ${listed(begun)} had already started, so ${begun.length === 1 ? 'it was' : 'they were'} left out.` : ''}`
    : one.matches.length < 2 ? 'There are none on this day, because they need at least two matches.'
    : since && one.day < since ? `There are none on this day. The first were fixed for ${day(since)}, and they are never added late.`
    : 'There are none on this day, because they are never added after the first kick-off.';
  $('featured-lists').replaceChildren(...some.map(drawFeaturedOne));

  const { featured_record: { all: record }, featured_tested: tested } = tips, words = [];
  if (tested.all.settled) words.push(`In tests on ${tested.days} match days, ${percent(tested.all.won / tested.all.settled)} of these combinations won. We expected ${percent(tested.all.expected)}.`);
  if (record.settled) words.push(`Since ${shortDay(since)}, ${record.won} of ${record.settled} won.`);
  $('featured-record').textContent = some.length ? words.join(' ') : '';
}

function drawFeaturedOne(combination) {
  const { kind, chance, status, picks } = combination, leagues = new Set(picks.map(p => p.league)).size;
  /* On a phone the rows are laid out as blocks, and the roles keep them a table for screen readers. */
  const cell = (tag, role, className, ...children) => {
    const one = make(tag, { className }, ...children);
    one.setAttribute('role', role);
    return one;
  };
  const row = (className, ...cells) => cell('tr', 'row', className, ...cells);
  const head = cell('thead', 'rowgroup', '', row('', ...['Match', 'Tip', 'Chance', 'Score', 'Result'].map(text => cell('th', 'columnheader', '', text))));
  const body = cell('tbody', 'rowgroup', '', ...picks.map(p => {
    const mark = make('span', { className: 'mark' });
    if (p.status === 'right') mark.append(icon(TICK));
    if (p.status === 'wrong') mark.append(icon(CROSS));
    return row(p.status,
      cell('th', 'rowheader', 'match-name', make('b', { textContent: `${p.home} v ${p.away}` }), make('span', { textContent: `${p.status === 'void' ? 'Moved or called off' : kickoff(p)}, ${tips.leagues[p.league]}` })),
      cell('td', 'cell', 'call', make('b', { textContent: PICKS[p.pick](p) })),
      cell('td', 'cell', 'chance', percent(p.chance)),
      cell('td', 'cell', 'score', p.score ? scoreline(p.score) : '–'),
      cell('td', 'cell', 'outcome', mark, make('span', { textContent: STATES[p.status] })));
  }));
  const table = make('table', { className: 'picks' }, head, body);
  table.setAttribute('role', 'table');
  table.setAttribute('aria-label', FEATURED[kind].name);
  return make('article', { className: `tip featured ${status}` },
    make('header', {},
      make('div', {}, make('h3', { textContent: FEATURED[kind].name }), make('p', { textContent: `${leagues > 1 ? `${picks.length} matches from ${leagues} competitions` : `${picks.length} ${tips.leagues[picks[0].league]} matches`}, ${FEATURED[kind].about}` })),
      make('strong', { textContent: percent(chance) })),
    drawVerdict(combination), table);
}

/* ------------------------------------------------------------- single predictions */

function drawSingles(one) {
  const matches = one?.matches || [];
  $('singles').hidden = $('singles-links').hidden = !matches.length;
  if (!matches.length) return;
  const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/London', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
  const whose = one.day === today ? 'Today’s' : when(one.day, { weekday: 'long' }) + '’s';
  $('singles-links').replaceChildren(...[{ id: 'tips-featured', link: 'Featured' }, ...Object.values(SINGLES)].map(({ id, link }) => make('a', { href: '#' + id, textContent: link })));
  $('singles-lists').replaceChildren(...Object.keys(SINGLES).map(kind => drawSingle(kind, matches, whose, isPractice(one))));
}

function drawSingle(kind, matches, whose, practice) {
  const { id, title, about } = SINGLES[kind], of = m => m.singles[kind];
  const sorted = [...matches].sort((a, b) => of(b)[1] - of(a)[1] || a.kickoff.localeCompare(b.kickoff) || a.home.localeCompare(b.home));
  const right = matches.filter(m => of(m)[2] === 'right').length, settled = right + matches.filter(m => of(m)[2] === 'wrong').length;
  const list = make('ul', { className: 'picks' }, ...sorted.slice(0, FIRST_MATCHES).map(m => drawSinglePick(m, of(m))));
  const box = make('article', { className: 'tip single', id },
    make('header', {}, make('div', {}, make('h3', { textContent: `${whose} ${title} predictions` }), make('p', { textContent: about }))),
    ...(settled ? [make('p', { className: 'verdict', textContent: `${right} of ${settled} right${settled < matches.length ? ' so far' : ''}${practice ? ' on this practice day' : ''}` })] : []),
    list);
  if (sorted.length > FIRST_MATCHES) {
    const all = make('button', { type: 'button', textContent: `Show all ${sorted.length} matches` });
    all.addEventListener('click', () => {
      list.append(...sorted.slice(FIRST_MATCHES).map(m => drawSinglePick(m, of(m))));
      list.children[FIRST_MATCHES].tabIndex = -1;
      list.children[FIRST_MATCHES].focus();
      all.parentElement.remove();
    });
    box.append(make('div', { className: 'switch' }, all));
  }
  const { singles_tested: { [kind]: tested }, singles_record: { [kind]: record } } = tips;
  const words = [];
  if (tested.settled) words.push(`In tests on ${tested.settled.toLocaleString('en-GB')} matches, ${percent(tested.right / tested.settled)} were right. We expected ${percent(tested.expected)}.`);
  if (record.settled) words.push(`Since ${shortDay(tips.recorded.at(-1).day)}, ${record.right} of ${record.settled} were right.`);
  if (words.length) box.append(make('p', { className: 'quiet', textContent: words.join(' ') }));
  return box;
}

function drawSinglePick(m, [pick, chance, status]) {
  const mark = make('span', { className: 'mark' });
  if (status === 'right') mark.append(icon(TICK));
  if (status === 'wrong') mark.append(icon(CROSS));
  const said = { right: 'Right. ', wrong: 'Wrong. ', waiting: '', void: 'Didn’t count. ' }[status];
  const name = m.score ? `${m.home} ${scoreline(m.score)} ${m.away}` : `${m.home} v ${m.away}`;
  const about = (m.score ? '' : (status === 'void' ? 'Moved or called off' : kickoff(m)) + ', ') + tips.leagues[m.league];
  return make('li', { className: status }, mark,
    make('p', {}, make('b', {}, make('span', { className: 'unseen', textContent: said }), name), make('span', { textContent: about })),
    make('p', { className: 'call' }, make('b', { textContent: SINGLE_PICKS[pick] ? SINGLE_PICKS[pick](m) : scoreline(pick.split('-')) }), make('em', { textContent: percent(chance) })));
}

/* ------------------------------------------------------------- the scarves */

/* Before the matches, the coloured part is the chance that every pick is right.
   Afterwards each patch is one pick, and wrong ones lose their dye. */
function sewTips() {
  tipScarves.forEach(({ canvas, combination: { chance, status, picks } }) => {
    const settled = status === 'won' || status === 'lost' || status === 'void';
    const length = settled ? STITCHES : Math.max(1, Math.round(100 * chance));
    const parts = picks.map((p, i) => {
      const home = tips.clubs[p.home], away = tips.clubs[p.away], [homeWool, , awayWool] = matchWool(home, away);
      const width = Math.floor(length * (i + 1) / picks.length) - Math.floor(length * i / picks.length);
      const faded = settled && p.status !== 'right';
      const side = p.pick.startsWith('home') ? home : p.pick.startsWith('away') ? away : null;
      const words = side ? [side === home ? p.home : p.away, side.short || side.code, side.code] : [KNITTED[p.pick]];
      const first = side === away ? awayWool : homeWool;
      return { width, words, wool: faded ? undyed() : first, other: side || faded ? null : awayWool, bars: width < 20 ? null : i === 0 ? 'left' : settled && i === picks.length - 1 ? 'right' : null };
    });
    if (!settled) parts.push({ width: STITCHES - length, words: [''], wool: undyed(), bars: null });
    sew(canvas, parts);
  });
}

/* ------------------------------------------------------------- every day */

function drawCalendars() {
  const recorded = [make('h3', { textContent: 'Recorded' })];
  if (tips.recorded.length) {
    recorded.push(make('p', { className: 'quiet', textContent: 'Fixed before the first kick-off, so these are the ones that count. A coloured bobble won, a plain one lost and a ring is still waiting. Choose a day to see its picks.' }), foldedCalendar(tips.recorded, 'recorded days'));
  } else {
    recorded.push(make('p', { className: 'quiet', textContent: `The first combinations appear ${tips.days_ahead} days before the next match day.` }));
  }
  if (tips.next) recorded.push(make('p', { className: 'quiet', textContent: `Next to be fixed: ${day(tips.next)}. There are combinations on every day with matches in any of the six competitions.` }));
  $('recorded-days').replaceChildren(...recorded);

  $('practice-days').replaceChildren(...(tips.practice.length ? [make('h3', { textContent: 'Practice, earlier this season' }),
    make('p', { className: 'quiet', textContent: 'What the same method would have picked before this page existed. These were worked out afterwards, using only the forecasts from before each day, so they don’t count.' }),
    foldedCalendar(tips.practice, 'practice days')] : []));
}

/* The newest days, and a button for the rest. */
function foldedCalendar(days, name) {
  const box = make('div', {}, calendar(days.slice(0, FIRST_DAYS)));
  if (days.length > FIRST_DAYS) {
    const all = make('button', { type: 'button', textContent: `Show all ${days.length} ${name}` });
    all.addEventListener('click', () => {
      box.replaceChildren(calendar(days));
      box.querySelectorAll('tbody a')[FIRST_DAYS].focus();
    });
    box.append(make('div', { className: 'switch' }, all));
  }
  return box;
}

function calendar(days) {
  const kinds = Object.keys(KINDS), head = make('tr', {}, make('th', { scope: 'col', textContent: 'Match day' }));
  kinds.forEach(kind => head.append(make('th', { scope: 'col', textContent: KINDS[kind].tiny || KINDS[kind].short })));
  head.append(make('th', { scope: 'col', textContent: 'Total won' }));
  const body = make('tbody');
  days.forEach(d => {
    const link = make('a', { href: '#tips-' + d.day, textContent: when(d.day, { weekday: 'short', day: 'numeric', month: 'short' }) });
    link.addEventListener('click', () => setTimeout(() => { $('tips-day').scrollIntoView(); $('day').focus({ preventScroll: true }); }));
    const row = make('tr', {}, make('th', { scope: 'row' }, link));
    kinds.forEach(kind => {
      const one = d.combinations.find(c => c.kind === kind), cell = make('td');
      if (one) {
        const said = { won: 'Won', lost: 'Lost', waiting: 'Waiting', void: 'Didn’t count' }[one.status];
        const sign = one.status === 'won' || one.status === 'lost' ? drawBobble(DYED, 32, '', one.status === 'won') : make('span', { className: 'ring ' + one.status });
        cell.append(sign, make('span', { className: 'unseen', textContent: said }));
      }
      row.append(cell);
    });
    const settled = d.combinations.filter(c => c.status === 'won' || c.status === 'lost').length;
    row.append(make('td', { textContent: settled ? `${d.combinations.filter(c => c.status === 'won').length} of ${settled}` : '–' }));
    body.append(row);
  });
  return make('table', { className: 'calendar' }, make('thead', {}, head), body);
}

/* ------------------------------------------------------------- the record */

function drawTipsRecord() {
  const { tested, record } = tips, rate = one => one.won / one.settled, kinds = Object.keys(KINDS).filter(kind => tested.kinds[kind]?.settled);
  const { steady, long } = tested.kinds;
  if (steady?.expected && long?.expected) $('tips-title').textContent = `Expect steady combinations to win ${Math.round(10 * steady.expected)} times in 10, long shots once in ${Math.round(1 / long.expected)}`;
  $('tips-lead').textContent = `The bars show how often each kind won in tests on ${tested.days} match days since ${when(tested.since, { month: 'long', year: 'numeric' })}. The closer they end to the yellow marks, the more you can trust the percentages.`;
  $('tips-bands').replaceChildren(...kinds.map(kind => {
    const one = tested.kinds[kind], bar = make('div', { className: 'bar' }, make('i'), make('u'));
    bar.children[0].style.width = 100 * rate(one) + '%';
    bar.children[1].style.left = 100 * one.expected + '%';
    return make('div', { className: 'band' }, make('span', { textContent: KINDS[kind].short }), bar, make('strong', { textContent: percent(rate(one)) }));
  }), make('div', { className: 'key' }, make('span', {}, make('i'), 'Won'), make('span', {}, make('u'), 'What we said on average')));

  const { won, settled, waiting } = record.all, first = tips.recorded.at(-1), are = waiting === 1 ? 'is' : 'are';
  $('tips-real').textContent = !first ? 'Nothing has been recorded yet.'
    : settled ? `Since ${shortDay(first.day)}, ${won} of ${settled} won${waiting ? ` and ${waiting} ${are} still waiting` : ''}.`
    : waiting ? `${plural(waiting, 'combination')} ${are} waiting for matches, the first on ${shortDay(first.day)}.` : 'Nothing has been decided yet.';
  $('tips-tally').replaceChildren(...(settled ? Object.keys(KINDS).filter(kind => record.kinds[kind]?.settled).map(kind => {
    const one = record.kinds[kind];
    return make('div', {}, make('dt', { textContent: KINDS[kind].short }), make('dd', { textContent: `${one.won} of ${one.settled}, expected ${percent(one.expected)}` }));
  }) : []));
}
