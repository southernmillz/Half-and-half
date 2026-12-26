/* Draws a forecast as a knitted half-and-half scarf.
   A scarf is always 100 stitches long, one for each percentage point. */

const STITCHES = 100;
const FRINGE = 3; // stitches of fringe at each end

/* Lettering, drawn stitch by stitch. '#' is a stitch in the lettering colour. */
const LETTERS = {
  A: ' ### /#   #/#   #/#####/#   #/#   #/#   #', B: '#### /#   #/#   #/#### /#   #/#   #/#### ',
  C: ' ####/#    /#    /#    /#    /#    / ####', D: '#### /#   #/#   #/#   #/#   #/#   #/#### ',
  E: '####/#   /#   /### /#   /#   /####', F: '####/#   /#   /### /#   /#   /#   ',
  G: ' ####/#    /#    /#  ##/#   #/#   #/ ####', H: '#   #/#   #/#   #/#####/#   #/#   #/#   #',
  I: '#/#/#/#/#/#/#', J: '   #/   #/   #/   #/   #/#  #/ ## ',
  K: '#   #/#  # /# #  /##   /# #  /#  # /#   #', L: '#   /#   /#   /#   /#   /#   /####',
  M: '#   #/## ##/# # #/# # #/#   #/#   #/#   #', N: '#   #/##  #/# # #/#  ##/#   #/#   #/#   #',
  O: ' ### /#   #/#   #/#   #/#   #/#   #/ ### ', P: '#### /#   #/#   #/#### /#    /#    /#    ',
  Q: ' ### /#   #/#   #/#   #/# # #/#  # / ## #', R: '#### /#   #/#   #/#### /# #  /#  # /#   #',
  S: ' ####/#    /#    / ### /    #/    #/#### ', T: '#####/  #  /  #  /  #  /  #  /  #  /  #  ',
  U: '#   #/#   #/#   #/#   #/#   #/#   #/ ### ', V: '#   #/#   #/#   #/#   #/#   #/ # # /  #  ',
  W: '#   #/#   #/#   #/# # #/# # #/## ##/#   #', X: '#   #/#   #/ # # /  #  / # # /#   #/#   #',
  Y: '#   #/#   #/ # # /  #  /  #  /  #  /  #  ', Z: '#####/    #/   # /  #  / #   /#    /#####',
  ' ': '  /  /  /  /  /  /  ',
};
const SMALL_LETTERS = {
  A: ' # /# #/###/# #/# #', B: '## /# #/## /# #/## ', C: ' ##/#  /#  /#  / ##', D: '## /# #/# #/# #/## ',
  E: '###/#  /## /#  /###', F: '###/#  /## /#  /#  ', G: ' ##/#  /# #/# #/ ##', H: '# #/# #/###/# #/# #',
  I: '#/#/#/#/#', J: '  #/  #/  #/# #/ # ', K: '# #/# #/## /# #/# #', L: '#  /#  /#  /#  /###',
  M: '# #/###/###/# #/# #', N: '## /# #/# #/# #/# #', O: ' # /# #/# #/# #/ # ', P: '## /# #/## /#  /#  ',
  Q: ' # /# #/# #/ # /  #', R: '## /# #/## /# #/# #', S: ' ##/#  / # /  #/## ', T: '###/ # / # / # / # ',
  U: '# #/# #/# #/# #/###', V: '# #/# #/# #/ # / # ', W: '# #/# #/###/###/# #', X: '# #/# #/ # /# #/# #',
  Y: '# #/# #/ # / # / # ', Z: '###/  #/ # /#  /###',
};

/* ------------------------------------------------------------- colours */

const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
const mix = (a, b, t) => a.map((v, i) => Math.round(v + (b[i] - v) * t));
const css = c => `rgb(${c.join(' ')})`;
const luminance = c => {
  const [r, g, b] = c.map(v => (v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a, b) => {
  const [x, y] = [luminance(rgb(a)), luminance(rgb(b))].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
};
const distance = (a, b) => {
  const [p, q] = [rgb(a), rgb(b)], red = (p[0] + q[0]) / 2;
  return Math.sqrt((2 + red / 256) * (p[0] - q[0]) ** 2 + 4 * (p[1] - q[1]) ** 2 + (2 + (255 - red) / 256) * (p[2] - q[2]) ** 2);
};

/* Whether the page is showing its dark colours. */
const isNight = () => {
  const theme = document.documentElement.dataset.theme;
  return theme ? theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
};

const DRAW_WOOL = { base: '#8b8f93', stripe: '#c9ccce', ink: '#ffffff' };

function wool(club) {
  const ink = club.ink || (contrast(club.base, club.stripe) >= 3 ? club.stripe
    : contrast(club.base, '#ffffff') > contrast(club.base, '#101010') ? '#ffffff' : '#101010');
  return { base: club.base, stripe: club.stripe, ink };
}

/* When both clubs play in the same colour, the away side is knitted in reverse. */
function matchWool(home, away) {
  const reversed = { base: away.stripe, stripe: away.base };
  const clash = distance(home.base, away.base) < 190;
  return [wool(home), DRAW_WOOL, wool(clash && distance(home.base, away.stripe) > 190 ? reversed : away)];
}

/* ------------------------------------------------------------- numbers */

/* Whole percentages that always add up to 100. */
function wholePercents(p) {
  const total = p[0] + p[1] + p[2];
  const exact = p.map(v => 100 * v / total);
  const whole = exact.map(Math.floor);
  const order = [0, 1, 2].sort((a, b) => (exact[b] - whole[b]) - (exact[a] - whole[a]));
  const missing = 100 - (whole[0] + whole[1] + whole[2]);
  for (let i = 0; i < missing; i++) whole[order[i]]++;
  return whole;
}

/* ------------------------------------------------------------- pattern */

/* Only A to Z can be knitted, so É becomes E and Bodø becomes Bodo. */
const plain = text => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/ø/g, 'o').replace(/ß/g, 'ss').replace(/ı/g, 'i').toUpperCase();

function spell(text, font) {
  const glyphs = [...plain(text)].map(ch => font[ch]).filter(Boolean).map(g => g.split('/'));
  if (!glyphs.length) return [];
  return glyphs[0].map((_, row) => glyphs.map(g => g[row]).join(' '));
}

/* The largest lettering that fits in a run of stitches. */
function lettering(words, space) {
  for (const word of words) {
    const rows = spell(word, LETTERS);
    if (rows.length && rows[0].length <= space - 4) return rows;
  }
  const rows = spell(words[words.length - 1], SMALL_LETTERS);
  return rows.length && rows[0].length <= space - 2 ? rows : [];
}

/* One colour per stitch: pattern[row][column]. */
function pattern(parts, rows) {
  const cells = Array.from({ length: rows }, () => []);
  for (const { width, wool, other, words, bars } of parts) {
    const start = cells[0].length;
    // The bars at the outer end of a scarf.
    const before = width >= 14 && (bars === 'left' || bars === 'both') ? 6 : 0;
    const after = width >= 14 && (bars === 'right' || bars === 'both') ? 6 : 0;
    const room = width - before - after, text = lettering(words, room);
    const left = before + Math.floor((room - (text[0] || '').length) / 2);
    const top = Math.floor((rows - text.length) / 2);
    const isBar = n => n === 1 || n === 2 || n === 4;
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < width; c++) {
        const { base, stripe, ink } = other && c >= width / 2 ? other : wool;
        let colour = base;
        if (r === 1 || r === rows - 2) colour = stripe;
        if ((before && isBar(c)) || (after && isBar(width - 1 - c))) colour = stripe;
        if (text[r - top] && text[r - top][c - left] === '#') colour = ink;
        cells[r][start + c] = colour;
      }
    }
  }
  return cells;
}

/* ------------------------------------------------------------- drawing */

const sprites = new Map();

/* One knitted stitch: a V made of two loops, with dark gaps between. */
function stitch(colour, shade, w, h) {
  const key = colour + shade + '/' + w + '/' + h;
  if (sprites.has(key)) return sprites.get(key);
  const c = rgb(colour), dark = luminance(c) < 0.03;
  const yarn = mix(c, dark ? [255, 255, 255] : [0, 0, 0], (dark ? 0.09 : 0) + shade * (luminance(c) > 0.6 ? 0.011 : 0.022));
  const gap = mix(c, [0, 0, 0], dark ? 0.7 : luminance(c) > 0.8 ? 0.2 : 0.34);
  const canvas = document.createElement('canvas');
  canvas.width = w; canvas.height = Math.ceil(h * 1.3);
  const x = canvas.getContext('2d');
  if (w < 5) {
    x.fillStyle = css(mix(yarn, gap, 0.15)); x.fillRect(0, 0, w, h);
  } else {
    x.fillStyle = css(gap); x.fillRect(0, 0, w, h);
    for (const side of [-1, 1]) {
      x.save();
      x.translate(w / 2 + side * w * 0.235, h * 0.56);
      x.rotate(side * 0.42);
      x.beginPath(); x.ellipse(0, 0, w * 0.215, h * 0.66, 0, 0, 7);
      x.fillStyle = css(yarn); x.fill();
      x.beginPath(); x.ellipse(-w * 0.05, -h * 0.08, w * 0.07, h * 0.42, 0, 0, 7);
      x.fillStyle = css(mix(yarn, [255, 255, 255], 0.2)); x.fill();
      x.restore();
    }
  }
  sprites.set(key, canvas);
  return canvas;
}

const noise = (a, b) => { const v = Math.sin(a * 127.1 + b * 311.7) * 43758.5453; return v - Math.floor(v); };

/* Wool that has lost its dye, for whatever did not happen. */
const undyed = () => isNight() ? { base: '#2a2a2a', stripe: '#363636', ink: '#757575' } : { base: '#f1f1f0', stripe: '#e2e2e1', ink: '#c9c9c8' };

/* A match: home win, draw and away win. `came` is the part that came true
   (0, 1 or 2), or null before the match. The other parts lose their dye.
   `solo` draws one club's scarf from end to end. */
function knit(canvas, { widths, wools, words, came = null, solo = false }) {
  sew(canvas, widths.map((width, i) => ({
    width, words: words[i], wool: came === null || i === came ? wools[i] : undyed(),
    bars: solo ? 'both' : ['left', null, 'right'][i],
  })));
}

/* Draw a scarf sewn from parts. Each has a width in stitches, its wool, the words
   that may be knitted into it and where it has bars. A part with `other` wool
   changes to it halfway along. */
function sew(canvas, parts) {
  const width = canvas.clientWidth;
  if (!width) return;
  parts = parts.filter(part => part.width > 0);
  const scale = Math.min(window.devicePixelRatio || 1, 3);
  // Stitches are drawn at a whole number of pixels, then the browser fits the width.
  const w = Math.max(2, Math.ceil(width * scale / (STITCHES + 2 * FRINGE)));
  const small = w / scale < 5;
  const h = Math.max(2, Math.round(w * (small ? 0.94 : 0.82)));
  const rows = small ? 15 : 13;

  const cells = pattern(parts, rows);
  const left = w * FRINGE;
  canvas.width = w * (STITCHES + 2 * FRINGE);
  canvas.height = rows * h + Math.ceil(h * 0.3);
  const x = canvas.getContext('2d');

  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < STITCHES; c++) {
      x.drawImage(stitch(cells[r][c], Math.floor(noise(r, c) * 5), w, h), left + c * w, r * h);
    }
  }

  // Seams, where one part is sewn to the next.
  x.fillStyle = 'rgb(0 0 0 / .38)';
  let seam = 0;
  for (const part of parts.slice(0, -1)) {
    seam += part.width;
    x.fillRect(left + seam * w - Math.ceil(w * 0.07), 0, Math.max(1, Math.round(w * 0.14)), rows * h);
  }

  // Fringe.
  x.lineCap = 'round';
  for (const end of [0, 1]) {
    const edge = end ? left + STITCHES * w : left, out = end ? 1 : -1;
    const one = end ? parts.at(-1).other || parts.at(-1).wool : parts[0].wool;
    for (let r = 0; r < rows; r++) {
      const c = rgb(r % 3 === 1 ? one.stripe : one.base), dark = luminance(c) < 0.03;
      const colour = dark ? mix(c, [255, 255, 255], 0.13) : mix(c, [0, 0, 0], luminance(c) > 0.8 ? 0.14 : 0.06);
      const y = (r + 0.5) * h, reach = w * (FRINGE - 1 + noise(r, end + 7) * 0.7);
      x.strokeStyle = css(colour);
      x.lineWidth = Math.max(1, h * 0.46);
      x.beginPath(); x.moveTo(edge, y);
      x.quadraticCurveTo(edge + out * reach * 0.6, y, edge + out * reach, y + (noise(r, end) - 0.5) * h * 0.9);
      x.stroke();
    }
  }
}

/* ------------------------------------------------------------- bobbles */

/* A bobble, like the ones on football hats, as an image address. Its tips are in
   the club's second colour. Players who will not play are left undyed. */
const bobbles = new Map();
function bobble(one, dyed = true) {
  const night = isNight(), { base, stripe } = dyed ? one : night ? { base: '#3a3a3a', stripe: '#5c5c5c' } : { base: '#e3e3e1', stripe: '#bdbdba' };
  const key = base + stripe;
  if (bobbles.has(key)) return bobbles.get(key);
  const size = 128, middle = size / 2, canvas = document.createElement('canvas');
  canvas.width = canvas.height = size;
  const x = canvas.getContext('2d'), inner = rgb(base), outer = rgb(stripe);
  x.lineCap = 'round';
  const strands = 520;
  for (let i = 0; i < strands; i++) {
    const angle = i / strands * Math.PI * 2 * 21 + noise(i, 1), reach = middle * (0.8 + 0.19 * noise(i, 2));
    const cos = Math.cos(angle), sin = Math.sin(angle), light = (-cos - sin) * 0.09 + (noise(i, 3) - 0.5) * 0.24;
    const tint = c => css(light > 0 ? mix(c, [255, 255, 255], light) : mix(c, [0, 0, 0], -light));
    x.lineWidth = 3.4;
    x.strokeStyle = tint(outer);
    x.beginPath(); x.moveTo(middle, middle); x.lineTo(middle + cos * reach, middle + sin * reach); x.stroke();
    const core = reach * (0.76 + 0.08 * noise(i, 4));
    x.strokeStyle = tint(inner);
    x.beginPath(); x.moveTo(middle, middle); x.lineTo(middle + cos * core, middle + sin * core); x.stroke();
  }
  bobbles.set(key, canvas.toDataURL());
  return bobbles.get(key);
}
