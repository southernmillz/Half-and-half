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
const TICK = 'M5 12.5l4.6 4.6L19 7.5', CROSS = 'M6.5 6.5l11 11M17.5 6.5l-11 11';
const DYED = { base: '#0a5a31', stripe: '#ffc93c', ink: '#ffffff' };
const FIRST_DAYS = 8;

let tips = null, tipScarves = [];
let lineupTips = null, lineupScarves = [];

const allDays = () => [...tips.practice].reverse().concat([...tips.recorded].reverse()); // oldest first
const isPractice = one => !one.made;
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
    showDay(dayFromAddress() || tips.shown || startDay());
    if (arriving) scrollTo(0, 0);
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
      openLineupTips();
      showDay(dayFromAddress() || startDay());
      if (arriving) scrollTo(0, 0);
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
  drawLineupTips();
  showDay(tips.shown);
}

/* ------------------------------------------------------------- one day */

function showDay(iso) {
  const one = allDays().find(d => d.day === iso);
  $('day').closest('.week').hidden = !one;
  if (!one) {
    $('combinations').replaceChildren(make('p', { className: 'wait', textContent: `The first combinations appear ${tips.days_ahead} days before the next match day.` }));
    return;
  }
  tips.shown = iso;
  $('day').value = iso;
  const at = allDays().indexOf(one);
  $('day-before').disabled = at === 0;
  $('day-after').disabled = at === allDays().length - 1;
  $('day-note').textContent = dayNote(one);

  tipScarves = [];
  const several = new Set(one.combinations.flatMap(c => c.picks.map(p => p.league))).size > 1; // then each pick says its competition
  const inOrder = Object.keys(KINDS).flatMap(kind => one.combinations.filter(c => c.kind === kind));
  const box = make('div', { className: 'tips' }, ...inOrder.map((c, i) => drawTip(c, i, several)));
  $('combinations').replaceChildren(...(isPractice(one) ? [make('p', {
    className: 'practice-note',
    textContent: 'Practice day. These were worked out afterwards, using only the forecasts from before that day. They don’t count in the real record.',
  })] : []), box);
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
  const count = state => picks.filter(p => p.status === state).length, only = picks.length === 1;
  const badge = (word, path) => { const b = make('b', {}); b.append(icon(path), word); return b; };
  if (status === 'won') line.append(badge('Won', TICK), count('void') ? `${plural(count('right'), 'pick')} right, and ${count('void')} didn’t count` : only ? '' : 'Every pick was right');
  else if (status === 'lost') line.append(badge('Lost', CROSS), only ? '' : `${count('wrong')} of ${plural(picks.length, 'pick')} ${count('wrong') === 1 ? 'was' : 'were'} wrong` + (count('waiting') ? `, ${count('waiting')} still to play` : ''));
  else if (status === 'void') line.append(`Doesn’t count, because the ${only ? 'match was' : 'matches were'} moved`);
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

/* ------------------------------------------------------------- the scarves */

/* Before the matches, the coloured part is the chance that every pick is right.
   Afterwards each patch is one pick, and wrong ones lose their dye. */
function sewTips() {
  [...tipScarves, ...lineupScarves].forEach(({ canvas, clubs = tips.clubs, combination: { chance, status, picks } }) => {
    const settled = status === 'won' || status === 'lost' || status === 'void';
    const length = settled ? STITCHES : Math.max(1, Math.round(100 * chance));
    const parts = picks.map((p, i) => {
      const home = clubs[p.home], away = clubs[p.away], [homeWool, , awayWool] = matchWool(home, away);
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

/* ------------------------------------------------------------- once the line-ups are out */

/* One tip for each match, made from the confirmed line-ups. Reads data/lineups/tips.json.
   The rest of the page does without it if it doesn't load. */
function openLineupTips() {
  fetch('data/lineups/tips.json', { cache: 'no-cache' })
    .then(answer => { if (!answer.ok) throw new Error(answer.status); return answer.json(); })
    .then(data => {
      lineupTips = data;
      $('lineup-tips').hidden = false;
      drawLineupTips();
      sewTips();
    })
    .catch(problem => console.warn('The tips from line-ups are left out.', problem));
}

function drawLineupTips() {
  if (!lineupTips) return;
  const { record, next, tips: every } = lineupTips;
  const { won, settled, expected } = record;
  $('lineup-lead').textContent = 'One tip for each match, worked out again from the confirmed line-ups 20 to 30 minutes before kick-off, and never changed after that. '
    + (settled ? `So far ${won} of ${settled} won, and we expected ${percent(expected)}.` : 'None has been decided yet.');
  const newest = every.length ? new Date(every[0].kickoff).toDateString() : null;
  const shown = every.filter(t => new Date(t.kickoff).toDateString() === newest);
  lineupScarves = [];
  $('lineup-days').replaceChildren(
    ...(shown.length ? [make('h3', { textContent: day(shown[0].kickoff) }), make('div', { className: 'tips' }, ...shown.map(drawLineupTip))] : []),
    ...(next ? [make('p', { className: 'quiet', textContent: `Next kick-off: ${day(next)} at ${clock(next)}. Its tip appears here once both line-ups are out.` })] : []));
}

function drawLineupTip(t) {
  const canvas = make('canvas'), combination = { chance: t.chance, status: { right: 'won', wrong: 'lost' }[t.status] || t.status, picks: [t] };
  canvas.setAttribute('aria-hidden', 'true');
  lineupScarves.push({ canvas, combination, clubs: lineupTips.clubs });
  const now = Math.round(100 * t.chance), before = Math.round(100 * t.before);
  const moved = now === before ? 'The line-ups didn’t change this chance.' : `It was ${before}% before the line-ups.`;
  const missing = [t.home, t.away].flatMap((club, i) => t.without[i].length ? [`${club} start without ${listed(t.without[i])}.`] : []);
  return make('article', { className: 'tip ' + combination.status },
    make('header', {},
      make('div', {}, make('h3', { textContent: PICKS[t.pick](t) }),
        make('p', { textContent: `${t.home} ${t.score ? scoreline(t.score) : 'v'} ${t.away}, ${clock(t.kickoff)}, ${lineupTips.leagues[t.league]}` })),
      make('strong', { textContent: percent(t.chance) })),
    make('div', { className: 'scarf' }, canvas),
    drawVerdict(combination),
    make('p', { className: 'why', textContent: [moved, ...missing].join(' ') }));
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
