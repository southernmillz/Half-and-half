/* Team news inside each match, and the clubs section. Reads data/clubs/<competition>/<club>.json. */

const LINES = ['Goalkeeper', 'Defender', 'Midfielder', 'Forward'];

/* Where a starter can stand, from the back and from left to right. The Premier League's
   source doesn't say, so its players only have a line. */
const SPOTS = [['G'], ['LB', 'CD-L', 'CD', 'CD-R', 'RB'], ['DM'], ['LWB', 'LM', 'CM-L', 'CM', 'CM-R', 'RM', 'RWB'], ['AM-L', 'AM', 'AM-R'], ['LF', 'CF-L', 'F', 'CF-R', 'RF']];

/* ------------------------------------------------------------- club files */

const clubFiles = new Map();
function clubFile(club) {
  const path = `data/clubs/${page.league}/${page.clubs[club].page}.json`;
  if (!clubFiles.has(path)) {
    const loading = fetch(path, { cache: 'no-cache' }).then(answer => {
      if (!answer.ok) throw new Error(answer.status);
      return answer.json();
    });
    loading.catch(() => clubFiles.delete(path)); // so that it can be tried again
    clubFiles.set(path, loading);
  }
  return clubFiles.get(path);
}

/* Every club has an address, such as #la-liga-club-barcelona. */
const clubAddress = club => `#${page.league}-club-${page.clubs[club].page}`;

/* A row of numbers from the file, as { minutes, goals, … }. */
const appearance = (file, row) => Object.fromEntries(file.stats.map((name, i) => [name, row[i]]));
const matchLog = (file, player) => (file.log[player.id] || []).map(row => appearance(file, row));
const total = (log, name) => log.reduce((sum, d) => sum + (d[name] || 0), 0);
const amount = (n, what) => `${n} ${what}${n === 1 ? '' : what === 'match' ? 'es' : 's'}`;

const isNext = (match, club) => {
  const next = page.clubs[club].next;
  return Boolean(next && next[0] === match.home && next[1] === match.away);
};

/* ------------------------------------------------------------- a player */

const isOut = player => ['i', 's', 'n', 'm'].includes(player.status) || (player.status === 'd' && player.chance !== null && player.chance < 50);
const bobbleSize = score => 28 + 0.3 * score;

function drawBobble(one, size, text, dyed = true) {
  const ball = make('span', { className: 'bobble', textContent: text });
  ball.style.width = ball.style.height = size + 'px';
  ball.style.fontSize = Math.max(12, size * 0.33) + 'px';
  ball.style.backgroundImage = `url(${bobble(one, dyed)})`;
  ball.style.color = dyed ? one.ink : 'var(--ink)';
  return ball;
}

/* What makes a player important, in a few words. */
function reason(file, player) {
  if (!player.shares) return 'Yet to play this season';
  const [chances, defending, playing] = player.shares;
  if (player.position === 'Goalkeeper') return `Makes ${percent(defending)} of their saves`;
  if (file.stats.includes('xg')) return chances >= 0.1 || chances >= defending ? `Makes ${percent(chances)} of their chances` : `Does ${percent(defending)} of their defending`;
  // Outside the Premier League those shares are estimates, so give plain facts instead.
  const log = matchLog(file, player), goals = total(log, 'goals'), assists = total(log, 'assists');
  if (goals + assists < log.length / 5) return `Plays ${percent(playing)} of the minutes`;
  return `${listed([[goals, 'goal'], [assists, 'assist']].filter(([n]) => n).map(([n, what]) => amount(n, what)))} in ${amount(log.length, 'match')}`;
}

/* ------------------------------------------------------------- team news */

function drawTeamNews(match, wools) {
  const box = make('div', { className: 'news' });
  const clubs = [match.home, match.away], sides = [wools[0], wools[2]];
  const wanted = match.score ? clubs : clubs.filter(club => isNext(match, club));
  if (!page.team_news) return box;
  if (!wanted.length) {
    if (new Date(match.kickoff) > Date.now()) box.append(make('p', { className: 'quiet', textContent: 'Likely line-ups and missing players appear here once this is a club’s next match.' }));
    return box;
  }
  box.append(make('p', { className: 'quiet', textContent: 'Loading team news…' }));
  Promise.all(clubs.map(clubFile)).then(files => {
    box.replaceChildren(...(match.score ? playedNews(match, files, sides) : comingNews(match, files, sides, wanted)));
  }).catch(problem => {
    console.error(problem);
    box.replaceChildren(make('p', { className: 'quiet', textContent: 'Team news didn’t load. Close this match and open it again.' }));
  });
  return box;
}

/* Before a match: the likely eleven, the key players and who is missing. */
function comingNews(match, files, sides, wanted) {
  const parts = [make('h3', { textContent: 'Likely line-ups' })];
  const elevens = files.map((file, i) => {
    if (!wanted.includes(file.club)) return [];
    return file.lineup.map(id => file.players.find(p => p.id === id)).map(p => ({
      player: p, size: bobbleSize(p.key), text: p.key, doubt: p.status === 'd', wool: sides[i], spot: p.spot,
    }));
  });
  if (elevens.some(e => e.length)) {
    parts.push(drawPitch(files, elevens, 'likely line-up'));
    parts.push(make('p', { className: 'quiet', textContent: 'Picked from recent starts, leaving out players who are missing. Rows show usual positions, not the formation. Each number is a key player score out of 100.' }));
  } else {
    parts.push(make('p', { className: 'quiet', textContent: 'There are too few matches to go on yet. Likely line-ups start after a club’s third match.' }));
  }
  const columns = make('div', { className: 'pair' });
  files.forEach((file, i) => { if (wanted.includes(file.club)) columns.append(drawAbsent(file, sides[i])); });
  parts.push(columns);
  const unlisted = files.filter(file => wanted.includes(file.club) && !file.injuries).map(file => file.club);
  if (unlisted.length) parts.push(make('p', { className: 'quiet', textContent: `There’s no free injury list for ${listed(unlisted)}. This shows regulars who are banned or missed the latest matches, so some may be fit again.` }));
  parts.push(make('p', { className: 'quiet', textContent: `Team news from ${day(page.team_news)}, ${clock(page.team_news)}. None of it changes the percentages.` }));
  return parts;
}

const LONG_GONE = 10; // league matches missed in a row

function drawAbsent(file, one) {
  const here = file.players.filter(p => p.status !== 'left');
  const column = make('div', {}, make('h3', { textContent: file.club }));

  const top = here.filter(p => p.key).slice(0, 3), key = make('ul', { className: 'people' });
  top.forEach(p => key.append(drawPerson(p, one, reason(file, p) + (isOut(p) || p.status === 'd' ? '. ' + p.note : ''))));
  if (!top.length) {
    column.append(make('p', { className: 'quiet', textContent: `${file.club} haven’t played in ${inText()} yet this season.` }));
    return column;
  }
  column.append(make('h4', { textContent: 'Key players' }), key);

  // Doubtful players are only worth listing if they have played this season.
  const absent = here.filter(p => (isOut(p) || (p.status === 'd' && p.key)) && !top.includes(p));
  const recent = absent.filter(p => p.key && !(p.missed >= LONG_GONE)), gone = absent.filter(p => p.missed >= LONG_GONE), unused = absent.filter(p => !p.key);
  const others = top.some(isOut);
  if (absent.length) {
    column.append(make('h4', { textContent: others ? 'Also missing or doubtful' : 'Missing or doubtful' }));
    const list = make('ul', { className: 'people' });
    recent.forEach(p => list.append(drawPerson(p, one, p.note)));
    if (recent.length) column.append(list);
    const names = players => listed(players.map(p => p.name));
    if (gone.length) column.append(make('p', { className: 'quiet', textContent: `Regulars earlier in the season, but not seen for ${LONG_GONE} league matches or more: ${names(gone)}.` }));
    if (unused.length) column.append(make('p', { className: 'quiet', textContent: `${recent.length ? 'Also out, and not used' : 'Out, and not used'} so far this season: ${names(unused)}.` }));
  } else {
    const nobody = file.injuries ? (others ? 'Nobody else' : 'Nobody') : others ? 'No other regular' : 'No regular';
    column.append(make('p', { className: 'quiet', textContent: nobody + ' is missing.' }));
  }
  column.append(make('a', { className: 'onward', href: clubAddress(file.club), textContent: `All ${file.club} players` }));
  return column;
}

function drawPerson(player, one, note) {
  return make('li', {}, make('div', { className: 'peg' }, drawBobble(one, bobbleSize(player.key), player.key, !isOut(player))),
    make('p', {}, make('b', { textContent: player.name }), make('span', { textContent: note })));
}

/* After a match: who started, who came on and what everyone did. */
function playedNews(match, files, sides) {
  const lists = files.map(file => {
    const index = file.matches.findIndex(m => m.gw === match.gw && m.home === match.home && m.away === match.away);
    const place = e => e.did.spot ? SPOTS.flat().indexOf(e.did.spot) : LINES.indexOf(e.player.position);
    return file.players.flatMap(p => matchLog(file, p).filter(did => did.match === index).map(did => ({ player: p, did })))
      .sort((a, b) => b.did.started - a.did.started || (a.did.started ? place(a) - place(b) : 0) || b.did.minutes - a.did.minutes);
  });
  if (!lists.some(list => list.length)) return [make('p', { className: 'quiet', textContent: 'Player statistics for this match aren’t in yet.' })];

  const elevens = lists.map((list, i) => list.filter(e => e.did.started).map(e => ({ player: e.player, size: 38, text: e.did.goals || '', wool: sides[i], spot: e.did.spot })));
  const parts = [make('h3', { textContent: 'Line-ups' }), drawPitch(files, elevens, 'line-up')];
  const short = files.filter((_, i) => elevens[i].length < 11).map(file => file.club);
  const shapes = files.map((file, i) => elevens[i].length === 11 && elevens[i].every(e => e.spot) ? `${file.club} played ${formation(elevens[i])}` : '').filter(Boolean);
  parts.push(make('p', { className: 'quiet', textContent: 'Numbers are goals. ' + (shapes.length ? listed(shapes) + '.' : 'Rows show usual positions, not the formation.') + (short.length ? ` One ${listed(short)} starter is missing from the source.` : '') }));

  const buttons = make('div', { className: 'switch', role: 'group' }), table = make('div', { className: 'scroll', tabIndex: 0 });
  buttons.setAttribute('aria-label', 'Choose a club');
  const show = i => {
    [...buttons.children].forEach((b, n) => b.setAttribute('aria-pressed', n === i));
    const keeps = e => e.did.spot === 'G' || e.player.position === 'Goalkeeper';
    table.replaceChildren(statTable(files[i], OUTFIELD, lists[i].filter(e => !keeps(e)), 'Player', nameCell), statTable(files[i], KEEPING, lists[i].filter(keeps), 'Goalkeeper', nameCell));
  };
  files.forEach((file, i) => {
    const button = make('button', { type: 'button', textContent: file.club });
    button.addEventListener('click', () => show(i));
    buttons.append(button);
  });
  show(0);
  parts.push(make('h3', { textContent: 'Player statistics' }), buttons, table);
  if (lists.flat().some(e => e.did.about)) parts.push(make('p', { className: 'quiet', textContent: ABOUT }));
  return parts;
}

const nameCell = e => [e.player.name, e.did.started ? '' : 'sub'];
const ABOUT = '~ marks minutes worked out from the substitutions.';

/* ------------------------------------------------------------- the pitch */

/* Both elevens on one pitch, home on the left (or at the top on a phone). */
function drawPitch(files, elevens, what) {
  const pitch = make('div', { className: 'pitch' }, make('i', { className: 'box first' }), make('i', { className: 'box last' }));
  const sides = elevens.map(rowsOf);
  pitch.style.setProperty('--rows', Math.max(4, ...sides.map(rows => rows.length)));
  sides.forEach((rows, side) => {
    const list = make('ul');
    list.setAttribute('aria-label', `${files[side].club}, ${what}`);
    rows.forEach((row, depth) => {
      row.forEach((e, i) => {
        // Long rows are staggered so that the names have room, and very long ones become two.
        // A back four bends instead, except on the smallest screens.
        const zigzag = (row.length > 5 ? 2 : row.length > 3 ? 1 : 0) * (i % 2 ? -1 : 1);
        const stagger = row.length === 4 ? (i % 3 ? -1 : 1) : zigzag;
        const along = depth ? 17 + 27 * (depth - 1) / Math.max(1, rows.length - 2) : 5.5, across = 5 + (i + 0.5) / row.length * 90;
        const person = make('li', {}, drawBobble(e.wool, e.size, e.text), make('span', { textContent: e.player.short || e.player.name }));
        if (e.doubt) person.append(make('em', { textContent: 'doubtful' }));
        person.style.setProperty('--along', (side ? 100 - along : along) + '%');
        person.style.setProperty('--stagger', side ? -stagger : stagger);
        person.style.setProperty('--zigzag', side ? -zigzag : zigzag);
        person.style.setProperty('--across', (side ? 100 - across : across) + '%');
        list.append(person);
      });
    });
    pitch.append(list);
  });
  return make('div', { className: 'ground' }, pitch);
}

/* A team in rows, from the goalkeeper forwards and from left to right. */
function rowsOf(eleven) {
  if (!eleven.some(e => e.spot)) return LINES.map(line => eleven.filter(e => e.player.position === line));
  const usual = { Goalkeeper: 'G', Defender: 'CD', Forward: 'F' };
  const at = e => e.spot || usual[e.player.position] || 'CM';
  const row = spots => eleven.filter(e => spots.includes(at(e))).sort((a, b) => spots.indexOf(at(a)) - spots.indexOf(at(b)));
  const rows = SPOTS.map(row).filter(people => people.length);
  // Six rows are too many for half a pitch, so the holding midfielder joins the others.
  return rows.length < 6 ? rows : [SPOTS[0], SPOTS[1], ['LWB', 'LM', 'CM-L', 'DM', 'CM', 'CM-R', 'RM', 'RWB'], SPOTS[4], SPOTS[5]].map(row);
}

const formation = eleven => SPOTS.slice(1).map(spots => eleven.filter(e => spots.includes(e.spot)).length).filter(Boolean).join('-');

/* ------------------------------------------------------------- tables */

/* Title, the number's name in the file and how to write it. Columns that a competition has no numbers for are left out. */
const km = v => (v / 1000).toFixed(1);
const min = (v, did) => (did.about ? '~' : '') + v;
const OUTFIELD = [
  ['Min', 'minutes', min], ['Goals', 'goals'], ['Assists', 'assists'], ['xG', 'xg'], ['xA', 'xa'], ['Shots', 'shots'], ['On target', 'on_target'],
  ['Chances made', 'chances'], ['Passes', 'passes'], ['Tackles', 'tackles'], ['Inter­ceptions', 'interceptions'],
  ['Duels won', 'duels'], ['Fouls', 'fouls'], ['Fouled', 'fouled'], ['Yellow cards', 'yellow'], ['Red cards', 'red'], ['Sprints', 'sprints'], ['Km run', 'distance', km],
];
const KEEPING = [
  ['Min', 'minutes', min], ['Saves', 'saves'], ['Goals against', 'conceded'], ['Goals prevented', 'prevented'],
  ['Passes', 'passes'], ['Touches', 'touches'], ['Clear­ances', 'clearances'], ['Yellow cards', 'yellow'], ['Red cards', 'red'], ['Km run', 'distance', km],
];

function statTable(file, choice, entries, first, label) {
  if (!entries.length) return '';
  const columns = choice.filter(([, name]) => file.stats.includes(name));
  const table = make('table', { className: 'stats' });
  const head = make('tr', {}, make('th', { scope: 'col', className: 'name', textContent: first }));
  columns.forEach(([title]) => head.append(make('th', { scope: 'col', textContent: title })));
  const body = make('tbody');
  entries.forEach(e => {
    const [main, extra] = label(e), row = make('tr', {}, make('th', { scope: 'row', className: 'name' }, main, extra ? make('small', { textContent: extra }) : ''));
    columns.forEach(([, name, write = v => v]) => {
      const value = e.did[name];
      row.append(make('td', { textContent: value === null || value === undefined ? '–' : write(value, e.did) }));
    });
    body.append(row);
  });
  table.append(make('thead', {}, head), body);
  return table;
}

/* ------------------------------------------------------------- clubs */

const FIRST_ROWS = 11;
const clubNames = () => Object.keys(page.clubs);
const clubFromAddress = slug => clubNames().find(club => page.clubs[club].page === slug);
{
  const go = club => { showClub(club); history.replaceState(null, '', clubAddress(club)); };
  const step = by => go(clubNames()[(clubNames().indexOf($('club').value) + by + clubNames().length) % clubNames().length]);
  $('club').addEventListener('change', e => go(e.target.value));
  $('club-before').addEventListener('click', () => step(-1));
  $('club-after').addEventListener('click', () => step(1));
}

/* Fill the section for the competition on show. */
function startClubs(club) {
  $('clubs').hidden = !page.team_news;
  if (!page.team_news) return;
  $('club').replaceChildren(...clubNames().map(name => make('option', { value: name, textContent: name })));
  $('clubs-lead').textContent = 'Each player’s score counts the chances he makes (60%), the defending he does (25%) and how much he plays (15%). '
    + (page.league === PREMIER_LEAGUE ? '' : `There are no free figures for chances and tackles in ${inText()}, so chances are estimated from shots, goals and assists, and defending from his position. `)
    + `The most relied-on player in ${inText()} scores 100.`;
  showClub(club || clubNames()[0]);
}

function knitClub() {
  const about = page.team_news && page.clubs[$('club').value];
  if (!about) return;
  const name = $('club').value, one = wool(about);
  knit($('club-scarf'), { widths: [STITCHES, 0, 0], wools: [one, one, one], words: [[name, about.short || name, about.code], [''], ['']], solo: true });
}

function showClub(club) {
  const { league } = page, one = wool(page.clubs[club]), changed = () => page.league !== league || $('club').value !== club;
  $('club').value = club;
  knitClub();
  clubFile(club).then(file => {
    if (changed()) return; // another club was chosen while this one loaded
    const here = file.players.filter(p => p.status !== 'left'), out = here.filter(isOut).length;
    $('club-note').textContent = here.length ? `${here.length} players, ${out ? out + ' missing' : 'nobody missing'}` : 'No matches yet this season';
    const head = make('div', { className: 'player head' });
    ['Score', 'Player', ...squadColumns(file).map(([title]) => title)].forEach(t => head.append(make('span', { textContent: t })));
    head.setAttribute('aria-hidden', 'true');
    const draw = p => drawPlayer(file, p, one);
    $('squad').replaceChildren(...(here.length ? [head] : []), ...here.slice(0, FIRST_ROWS).map(draw));
    if (here.length > FIRST_ROWS) {
      const all = make('button', { type: 'button', textContent: `Show all ${here.length} players` });
      all.addEventListener('click', () => {
        const rest = here.slice(FIRST_ROWS).map(draw);
        all.parentNode.replaceWith(...rest);
        rest[0].firstChild.focus();
      });
      $('squad').append(make('div', { className: 'switch' }, all));
    }
  }).catch(problem => {
    console.error(problem);
    if (!changed()) $('squad').replaceChildren(make('p', { className: 'wait', textContent: 'This club didn’t load. Check your connection and choose it again.' }));
  });
}

const squadColumns = file => [['Min', 'minutes'], ['Goals', 'goals'], ['Assists', 'assists'], ...(file.stats.includes('xg') ? [['xG', 'xg', 1], ['xA', 'xa', 1]] : [['Shots', 'shots'], ['On target', 'on_target']])];

function drawPlayer(file, player, one) {
  const log = matchLog(file, player);
  const state = isOut(player) ? 'out' : player.status === 'd' ? 'doubt' : '';
  const who = make('p', {}, make('b', { textContent: player.name }), make('span', { className: state, textContent: state ? player.note : player.position || 'Substitute so far' }));
  const numbers = squadColumns(file).map(([title, name, decimals = 0]) =>
    make('span', { className: 'number' }, make('span', { className: 'unseen', textContent: title + ' ' }), total(log, name).toLocaleString('en-GB', { minimumFractionDigits: decimals, maximumFractionDigits: decimals })));
  const box = make('details', { className: 'row' }, make('summary', { className: 'player' },
    make('div', { className: 'peg' }, drawBobble(one, bobbleSize(player.key), player.key, state !== 'out')), who, ...numbers, icon('M6 9l6 6 6-6')));
  box.addEventListener('toggle', () => { if (box.open && box.children.length === 1) box.append(drawLog(file, player, log)); });
  return box;
}

function drawLog(file, player, log) {
  const box = make('div', { className: 'log' });
  if (!log.length) {
    box.append(make('p', { textContent: `${player.full} hasn’t played in ${inText()} this season.` }));
    return box;
  }
  const [chances, defending, playing] = player.shares, keeper = player.position === 'Goalkeeper', real = file.stats.includes('xg');
  const cards = [[player.cards[0], 'yellow card'], [player.cards[1], 'red card']].filter(([n]) => n).map(([n, what]) => amount(n, what));
  const does = [keeper ? `makes ${percent(defending)} of the saves` : `makes ${real ? '' : 'about '}${percent(chances)} of the club’s chances`,
    ...(real && !keeper ? [`does ${percent(defending)} of the defending`] : []), `plays ${percent(playing)} of the minutes`];
  box.append(make('p', {
    textContent: `${player.full}${player.position ? ', ' + player.position.toLowerCase() : ''}. ${amount(log.filter(d => d.started).length, 'start')} in ${amount(log.length, 'match')}${cards.length ? ', ' + listed(cards) : ''}. When available, he ${listed(does)}.`,
  }));
  const entries = log.map(did => ({ did, match: file.matches[did.match] })).reverse();
  const matchCell = ({ did, match }) => {
    const home = match.home === file.club, [own, theirs] = home ? match.score : [...match.score].reverse();
    const how = own > theirs ? 'Won' : own < theirs ? 'Lost' : 'Drew';
    return [`${how} ${own}–${theirs} ${home ? 'v ' + match.away : 'at ' + match.home}`, did.started ? '' : 'sub'];
  };
  const scroll = make('div', { className: 'scroll', tabIndex: 0 }, statTable(file, keeper ? KEEPING : OUTFIELD, entries, 'Match, newest first', matchCell));
  scroll.setAttribute('role', 'region');
  scroll.setAttribute('aria-label', `${player.name}, match by match`);
  box.append(scroll);
  if (log.some(did => did.about)) box.append(make('p', { className: 'quiet', textContent: ABOUT }));
  return box;
}
