/* Small tools shared by the other scripts. */

const PREMIER_LEAGUE = 'premier-league';
const pages = {}; // competition -> everything in its file, such as data/la-liga.json, once it has loaded
let page;         // the one on show
const inText = () => /^(premier|champions|bundesliga)/.test(page.league) ? 'the ' + page.name : page.name; // the Bundesliga, but La Liga

const $ = id => document.getElementById(id);
const make = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const icon = path => {
  const box = make('span');
  box.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`;
  return box.firstChild;
};

const percent = v => (v > 0 && v < 0.005 ? 'under 1%' : Math.round(100 * v) + '%');
const hasTime = time => time.length > 10; // some matches only have a date so far
const when = (time, options) => new Intl.DateTimeFormat('en-GB', options).format(new Date(hasTime(time) ? time : time + 'T12:00'));
const day = time => when(time, { weekday: 'long', day: 'numeric', month: 'long' });
const clock = time => when(time, { hour: '2-digit', minute: '2-digit' });
const shortDay = time => when(time, { day: 'numeric', month: 'long' });
const listed = names => names.length > 1 ? names.slice(0, -1).join(', ') + ' and ' + names.at(-1) : names[0] || '';
const place = n => n + (n % 100 > 10 && n % 100 < 14 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th');
const scoreline = pair => pair[0] + '–' + pair[1];
const outcome = ([home, away]) => home > away ? 0 : home < away ? 2 : 1; // home win, draw, away win
