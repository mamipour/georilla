// The flowchart version. The chart starts as Question -> Answer and grows one
// column per step. The page layout places the boxes, and the lines between them
// are redrawn every frame from where the boxes are, so they follow any movement.

import { animate } from '../vendor/anime/anime.esm.js';
import {
  PARTS, SLIDES, MISSING, WORLD, REAL, MIX, THOUGHT, CONCEPT, TRIAL, NOISE, VERDICT, LIMITS, LOOP, TODAY, QUESTION, QUERIES, SITES, MY_SITE, RESULTS_OF, FLOW_RUNS as RUNS,
} from './content.js';

// After the title: what people do today, on cards with the chart away, then the closed box again.
const TITLE = 0, NOW = 1, INOUT = 2;
const DECIDE = 3, QUERY = 4, LIST = 5, READ = 6, WRITE = 7, VARIES = 8, GAPS = 9, BRIDGE = 10;
// The simulation: where it stands, what it changes in the results, what it changes in a page.
const STAND = 11, FEED = 12, PAGES = 13;
// Back in the real world: the search engine decides what we changed by hand.
const SEO = 14;
// What in the simulation is real, and what is ours.
const BOTH = 15;
// The reasoning the engines keep hidden. It is about the real engines, so nothing of ours shows.
const THINK = 16;
// The two-sided test: the same question on the web as it is, and on the web with your change.
const TEST = 18;
// The same test with nothing changed on either side: what the noise looks like.
const SAME = 19;
const TRIALS = { [TEST]: TRIAL, [SAME]: NOISE };
// Reading the result: the three ways a test can end.
const RESULT = 20;
// Not every question ends in a product. The chart gives way to two questions in a chain.
const IDEA = 17;
// What the simulation cannot do, each limit numbered at its place on the chart.
const CHECK = 21;
// The whole loop, five stops and back. The chart gives way to it.
const ROUND = 22;
const LOOP_MS = 7000;
const LAST = Math.max(PAGES, SEO, BOTH, THINK, IDEA, TEST, SAME, RESULT, CHECK, ROUND);     // so steps can trade places
const WAVE_MS = 1500;
const TEST_WAVE_MS = 1150;
const SVG = 'http://www.w3.org/2000/svg';

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const stage = document.getElementById('stage');
const chart = document.getElementById('chart');
const lines = document.getElementById('lines');

function el(tag, className, html, parent) {
  const node = document.createElement(tag);
  node.className = className;
  if (html) node.innerHTML = html;
  parent.appendChild(node);
  return node;
}

// ─── The chart ───────────────────────────────────────────────────────────────

const columns = [];
function column(width, from, kicker, color, until = 99) {
  const outer = el('div', 'col', '', chart);
  outer.style.setProperty('--w', `${width}rem`);
  if (color) outer.style.setProperty('--accent', color);
  const inner = el('div', 'col-in', '', outer);
  const kick = el('div', 'kick', kicker, inner);
  const col = { outer, inner, kick, stack: el('div', 'stack', '', inner), from, until };
  columns.push(col);
  return col;
}

const color = PARTS.map((p) => p.color);
const cQuestion = column(10.5, TITLE, 'Question');
// The closed box of the first step. It gives way to the five columns behind it.
const cBox = column(9, TITLE, 'The chatbot', null, INOUT);
const cDecide = column(8.5, DECIDE, '1 \u00b7 decides', color[0]);
const cQuery = column(13.5, QUERY, '2 \u00b7 3 queries', color[1]);
const cList = column(10.8, LIST, '3 \u00b7 8 results', color[2]);
const cRead = column(10.8, READ, '4 \u00b7 2 opened', color[3]);
const cWrite = column(8.5, WRITE, '5 \u00b7 cites 2', color[4]);
const cAnswer = column(11.5, TITLE, 'Answer');

const nQuestion = el('div', 'node card', QUESTION, cQuestion.stack);
const nBox = el('div', 'node closed', '<b>?</b><span>What happens in here</span>', cBox.stack);
const nMemory = el('div', 'node lane', 'From memory', cDecide.inner);
const nSearch = el('div', 'node', 'Search the web', cDecide.stack);
const nQueries = QUERIES.map((q) => el('div', 'node query', q, cQuery.stack));
const nSites = SITES.map((site, k) => el('div', k === MY_SITE ? 'node chip me' : 'node chip', site, cList.stack));
// The listing we add to the results. It is placed first for the second search.
const nAdded = el('div', 'node chip me add', '+ added listing', cList.stack);
cList.stack.insertBefore(nAdded, nSites[RESULTS_OF[1][0]]);
const nRead = [0, 1].map(() => el('div', 'node chip read', '', cRead.stack));
const nWrite = el('div', 'node', 'Writes the answer', cWrite.stack);
const nAnswer = el('div', 'node card answer', '', cAnswer.stack);

// ─── The lines ───────────────────────────────────────────────────────────────

// `from` and `until` are the steps a line is shown on. `span` is when the moving dot
// crosses it, in sixths of the way from the question to the answer. A dashed line
// stands for "the rest, not opened up yet".
const edges = [];
function edge(a, b, { from, until = LAST, span, dash = false, memory = false, over = false, snip = false, when = null, down = false, back = false, arrow = false, tag = '' }) {
  const group = document.createElementNS(SVG, 'g');
  group.setAttribute('class', dash ? 'edge dash' : snip ? 'edge snip' : down ? 'edge hop' : arrow ? 'edge arrow' : 'edge');
  const path = document.createElementNS(SVG, 'path');
  const dot = document.createElementNS(SVG, 'circle');
  dot.setAttribute('r', '4');
  group.append(path, dot);
  lines.appendChild(group);
  // A line can carry a small label at its middle.
  const label = snip ? el('div', 'pill', 'snippet only', stage) : tag ? el('div', down ? 'pill side' : 'pill', tag, stage) : null;
  edges.push({ a, b, from, until, span, memory, over, when, down, back, label, group, path, dot, on: false, lit: true });
}

let runIndex = 0;
// On the step of the test, the run on show: one of TRIAL's, with the side it belongs to.
let testRun = null;
const testing = () => step === TEST || step === SAME;
const activeRun = () => (testing() && testRun ? testRun : RUNS[runIndex]);
const changedSide = () => step === TEST && testRun !== null && testRun.side === 'change';
// Whether what is ours in the simulation is in play: never on the step about the real engines'
// reasoning, and on the step of the test only on the side with the change.
// With nothing changed there is nothing of ours either.
const oursOn = () => step !== THINK && step !== IDEA && step !== ROUND && step !== SAME && (step !== TEST || changedSide());
// The two results on show. A run answered from memory opens none, so the two of the
// run before it stay in place, dimmed.
let shown = RUNS[0].opened;
const SUPPOSED = [MY_SITE, 2];
const opened = (slot) => () => nSites[shown[slot]];

edge(nQuestion, nBox, { from: TITLE, until: INOUT, span: [0, 3] });
edge(nBox, nAnswer, { from: TITLE, until: INOUT, span: [3, 6] });
edge(nQuestion, nMemory, { from: DECIDE, span: [0, 1], memory: true });
edge(nMemory, nAnswer, { from: DECIDE, span: [1, 6], memory: true, over: true });
edge(nQuestion, nSearch, { from: DECIDE, span: [0, 1] });
edge(nSearch, nAnswer, { from: DECIDE, until: DECIDE, span: [1, 6], dash: true });
nQueries.forEach((query, q) => {
  edge(nSearch, query, { from: QUERY, span: [1, 2] });
  edge(query, nAnswer, { from: QUERY, until: QUERY, span: [2, 6], dash: true });
  for (const k of RESULTS_OF[q]) edge(query, nSites[k], { from: LIST, span: [2, 3] });
});
edge(nQueries[1], nAdded, { from: FEED, span: [2, 3], when: () => oursOn() });
nSites.forEach((site) => edge(site, nAnswer, { from: LIST, until: LIST, span: [3, 6], dash: true }));
nRead.forEach((read, slot) => {
  edge(opened(slot), read, { from: READ, span: [3, 4] });
  edge(read, nAnswer, { from: READ, until: READ, span: [4, 6], dash: true });
  edge(read, nWrite, { from: WRITE, span: [4, 5] });
});
// A result it did not open can still be cited, from its snippet alone.
const cut = () => activeRun().snippet;
edge(() => nSites[cut()[0] ?? 0], nWrite, { from: WRITE, span: [3, 5], snip: true, when: () => cut().length > 0 });
edge(nWrite, nAnswer, { from: WRITE, span: [5, 6] });

// Two questions in a chain, on the step about aiming for a concept. They take the chart's place.
const chain = el('div', '', '', stage);
chain.id = 'chain';
const chainNode = (row, className, k, html) => {
  const item = el('div', `item ${className}`, `<div class="k">${k || '&nbsp;'}</div>`, row);
  return el('div', 'node card', html, item);
};
const chainOne = el('div', 'row one', '', chain);
const chainTwo = el('div', 'row two', '', chain);
const nAsk1 = chainNode(chainOne, 'q', CONCEPT.first.k, CONCEPT.first.question);
const nSay1 = chainNode(chainOne, 'a answer', 'Answer', `${CONCEPT.first.answer}<div class="src"><span class="none">${CONCEPT.first.sources}</span></div>`);
const nAsk2 = chainNode(chainTwo, 'q', '', CONCEPT.second.question);
const nSay2 = chainNode(chainTwo, 'a answer', 'Answer',
  `${CONCEPT.second.answer}<div class="src">${CONCEPT.second.sources.map((site, i) => `<span class="${i === 0 ? 'me' : ''}">${site}</span>`).join('')}</div>`);
edge(nAsk1, nSay1, { from: IDEA, until: IDEA, span: [0, 2] });
// The line to the next question starts at the concept itself.
edge(nSay1.querySelector('mark'), nAsk2, { from: IDEA, until: IDEA, span: [2, 4], down: true, tag: CONCEPT.hop });
edge(nAsk2, nSay2, { from: IDEA, until: IDEA, span: [4, 6] });

// What people do today: six cards, with the chart away.
const now = el('div', '', '', stage);
now.id = 'now';
now.innerHTML = `<div class="grid">${TODAY.cards.map((c, i) => `<div class="card" style="--i:${i}">
    <i class="num">${i + 1}</i><b>${c.title}</b>
    <div class="say yes"><em>${TODAY.labels[0]}</em><span>${c.yes}</span></div>
    <div class="say no"><em>${TODAY.labels[1]}</em><span>${c.no}</span></div></div>`).join('')}</div>
  <p class="note">${TODAY.note}</p>`;

// The loop: five stops in a row, and a line from the last back to the first.
const round = el('div', '', '', stage);
round.id = 'round';
const roundRow = el('div', 'row', '', round);
const nStops = LOOP.stops.map((stop, i) => {
  const item = el('div', `item ${stop.tone}`, `<div class="k">${stop.k}</div>`, roundRow);
  return el('div', 'node card', `<i class="num">${i + 1}</i><b>${stop.title}</b><span>${stop.text}</span>`, item);
});
el('p', 'note', LOOP.note, round);
nStops.slice(1).forEach((stop, i) => edge(nStops[i], stop, { from: ROUND, until: ROUND, span: [i, i + 1], arrow: true }));
edge(nStops.at(-1), nStops[0], { from: ROUND, until: ROUND, span: [4, 6], back: true, arrow: true, tag: LOOP.back });

// The red lines of the "three ways to be missing" step.
{
  const defs = document.createElementNS(SVG, 'defs');
  const marker = (id) => `<marker id="${id}" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="5" markerHeight="5"><circle cx="5" cy="5" r="4"/></marker>`;
  const arrow = '<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 1L9 5L0 9z"/></marker>';
  defs.innerHTML = marker('stop') + marker('tip') + arrow;
  lines.appendChild(defs);
}
const redPaths = MISSING.map(() => {
  const path = document.createElementNS(SVG, 'path');
  path.setAttribute('class', 'red');
  lines.appendChild(path);
  return path;
});

// The yellow parts are ours in the simulation: a frame around the results list and one
// around each opened page, tied by a line to the card that explains it.
function shape(tag, className) {
  const node = document.createElementNS(SVG, tag);
  node.setAttribute('class', className);
  lines.appendChild(node);
  return node;
}
const frameList = shape('rect', 'frame');
const frameRead = nRead.map(() => shape('rect', 'frame'));
const linkRead = shape('path', 'link');      // joins the two opened pages into one group
const ties = [0, 1, 2].map(() => shape('path', 'tie'));
// The search engine: a band between the chatbot's queries and the results, which every line crosses.
const gate = shape('rect', 'gate');
const gateLabel = el('div', 'gate-label', REAL.gate, stage);
// The live web: a band between the results and the pages it opens.
const gateWeb = shape('rect', 'gate');
const gateWebLabel = el('div', 'gate-label after', MIX.labels.pages, stage);
// The model's own steps carry a label on the step that says what is real.
const modelNodes = [nSearch, nWrite];
const modelLabels = modelNodes.map(() => el('div', 'real-pill', MIX.labels.model, stage));
// The three decisions whose reasons stay hidden: to search, what to open, what to cite.
const whyLabels = THOUGHT.whys.map((why) => el('div', 'why-pill', why, stage));

// The numbers of the limits, each at the part of the chart it is about.
const limitMarks = LIMITS.cards.map((_, i) => el('div', 'num-pill', String(i + 1), stage));

// ─── Words above and below the chart ─────────────────────────────────────────

const head = document.getElementById('head');
const strip = document.getElementById('strip');
const heads = [];
const strips = [];

function addHead(step, className, html) { heads[step] = el('section', className, html, head); }
function addStrip(step, className, html) { strips[step] = el('section', className, html, strip); return strips[step]; }

const s = SLIDES;
addHead(TITLE, 'title', `<div class="kicker">${s.title.kicker}</div><h1>${s.title.h1}</h1><h2>${s.title.h2}</h2><p>${s.title.p}</p>`);
addHead(NOW, 'part', `<div><div class="kicker">${TODAY.kicker}</div><h2>${TODAY.h2}</h2></div><div>${TODAY.body.map((p) => `<p>${p}</p>`).join('')}</div>`);
heads[NOW].style.setProperty('--accent', 'var(--ink)');
addHead(INOUT, 'part', `<div><div class="kicker">${s.inout.kicker}</div><h2>${s.inout.h2}</h2></div><div><p>${s.inout.p}</p></div>`);
heads[INOUT].style.setProperty('--accent', 'var(--ink)');
PARTS.forEach((part, i) => {
  addHead(DECIDE + i, 'part',
    `<div><div class="kicker">Step ${i + 1} of 5</div><h2>${part.title}</h2></div><div>${part.body.map((p) => `<p>${p}</p>`).join('')}</div>`);
  heads[DECIDE + i].style.setProperty('--accent', part.color);
});
addHead(VARIES, 'part', `<div><div class="kicker">And then</div><h2>${s.varies.h2}</h2></div><div><p>${s.varies.p}</p></div>`);
addHead(GAPS, 'part', `<div><div class="kicker">Where you drop out</div><h2>${s.missing.h2}</h2></div><div><p>Each one stops your page at a different place, and each one needs a different fix.</p></div>`);
addHead(BRIDGE, 'part', `<div><div class="kicker">What if</div><h2>${s.bridge.h2}</h2></div><div><p>${s.bridge.p}</p></div>`);

addStrip(DECIDE, 'boxes', `
  <div class="box"><div class="k">Run A</div><b>Answered from memory</b><span>0 searches</span><em class="no">Your site is never looked at</em></div>
  <div class="box"><div class="k">Run B</div><b>Searched the web</b><span>3 searches</span><em class="ok">Goes on to step 2</em></div>`);
addStrip(QUERY, 'boxes', `
  <div class="box"><div class="k">The person typed</div><b class="plain">${QUESTION}</b></div>
  <div class="box wide"><div class="k">The chatbot searched for</div>${QUERIES.map((q, i) => `<div class="line"><i>${i + 1}</i>${q}</div>`).join('')}</div>`);
addStrip(LIST, 'hits', `
  <div class="hit"><div class="t">Best accounting tools for bakeries, tested</div><div class="u">shopreviews.example \u203a accounting<span class="age">4 months ago</span></div>
    <div class="s">We tested nine tools with three bakery owners. For recipe costing the clear pick was\u2026</div></div>
  <div class="hit mine"><div class="t">Ovenledger: accounting for food businesses <span class="tag">yours</span></div><div class="u">ovenledger.example \u203a bakeries<span class="age">3 years ago</span></div>
    <div class="s">Home \u00b7 Pricing \u00b7 Blog \u00b7 Sign in. Ovenledger helps you grow. Start your free trial\u2026</div></div>
  <div class="hit"><div class="t">Which bookkeeping app do you use?</div><div class="u">bakersforum.example \u203a threads \u203a 4821<span class="age">last year</span></div>
    <div class="s">Switched to Doughcount last year, the ingredient costing saves me hours every week\u2026</div></div>`);
addStrip(READ, 'stats', `
  <div class="stat"><b>8</b><span>results came back</span></div>
  <div class="stat"><b>2</b><span>were opened and read</span></div>
  <div class="stat"><b>6</b><span>it knows only from their snippets, yours among them</span></div>`);
addStrip(WRITE, 'boxes', `
  <div class="box wide"><div class="k">The answer</div><div class="ans">For a small bakery, <b>Doughcount</b> is a strong pick because it handles
    ingredient costing <sup>[1]</sup><sup>[3]</sup>. <b>Crumbtally</b> is cheaper for a single shop <sup>[5]</sup>.
    <b class="me">Ovenledger</b> is another option.</div></div>
  <div class="box"><div class="k">Sources</div>
    <div class="line"><i>1</i><span>shopreviews.example</span><em class="ok">cited, page read</em></div>
    <div class="line"><i>2</i><span class="me">ovenledger.example</span><em class="no">found, not cited</em></div>
    <div class="line"><i>3</i><span>bakersforum.example</span><em class="ok">cited, page read</em></div>
    <div class="line"><i>5</i><span>crumbtally.example</span><em class="ok">cited, snippet only</em></div></div>`);
const world = (key) => `<div><div class="kicker">${WORLD.kicker}</div><h2>${WORLD[key].h2}</h2></div><div>${WORLD[key].body.map((p) => `<p>${p}</p>`).join('')}</div>`;
addHead(STAND, 'part ours', world('stand'));
addHead(FEED, 'part ours', world('results'));
addHead(PAGES, 'part ours', world('pages'));

// Each card of these three steps is tied to a frame in the chart.
const worldCards = {};
function addWorld(step, cards, note) {
  const section = addStrip(step, 'world', `<div class="row">${cards.join('')}</div><p class="note">${note}</p>`);
  worldCards[step] = [...section.querySelectorAll('.card')];
}
addWorld(STAND, WORLD.stand.cards.map((c) => `<div class="card"><b>${c.title}</b><span>${c.text}</span></div>`), WORLD.stand.note);
addWorld(FEED, [
  `<div class="card hit"><div class="k">Not found \u2192 add your listing</div>
    <div class="t">Ingredient costing for bakeries <span class="tag">added</span></div>
    <div class="u">ovenledger.example \u203a features \u203a ingredient-costing</div>
    <div class="s new">Ovenledger works out the cost of every recipe and batch, and posts it to your books\u2026</div></div>`,
  `<div class="card hit"><div class="k">Found, not cited \u2192 rewrite your snippet</div>
    <div class="t">Ovenledger: accounting for food businesses <span class="tag">edited</span></div>
    <div class="u">ovenledger.example \u203a bakeries</div>
    <div class="s old">Home \u00b7 Pricing \u00b7 Blog \u00b7 Sign in. Ovenledger helps you\u2026</div>
    <div class="s new">For a small bakery, Ovenledger costs each recipe by ingredient\u2026</div></div>`,
], WORLD.results.note);
addWorld(PAGES, [
  `<div class="card page"><div class="k">Your page, edited</div>
    <div class="u">ovenledger.example \u203a bakeries</div>
    <div class="l">Home \u00b7 Pricing \u00b7 Blog \u00b7 Sign in</div>
    <div class="l plus">Ovenledger costs every recipe by ingredient, for bakeries.</div></div>`,
  `<div class="card page"><div class="k">A page that does not exist yet</div>
    <div class="u">ovenledger.example \u203a answers \u203a bakery-accounting</div>
    <div class="l plus">Accounting software for a small bakery</div>
    <div class="l plus">Cost each recipe and batch, then post it to your books.</div></div>`,
  `<div class="card page"><div class="k">Someone else\u2019s page, with you in it</div>
    <div class="u">bakersforum.example \u203a threads \u203a 4821</div>
    <div class="l">Switched to Doughcount last year\u2026</div>
    <div class="l plus">We use Ovenledger for batch costing, it posts straight to the books.</div></div>`,
], WORLD.pages.note);

addHead(SEO, 'part', `<div><div class="kicker">${REAL.kicker}</div><h2>${REAL.h2}</h2></div><div>${REAL.body.map((p) => `<p>${p}</p>`).join('')}</div>`);
heads[SEO].style.setProperty('--accent', color[2]);
addHead(BOTH, 'part', `<div><div class="kicker">${MIX.kicker}</div><h2>${MIX.h2}</h2></div><div>${MIX.body.map((p) => `<p>${p}</p>`).join('')}</div>`);
heads[BOTH].style.setProperty('--accent', 'var(--ink)');
{
  const card = (side, name) => `<div class="card is-${name}"><div class="k">${side.k}</div>${side.rows.map(([what, how]) => `<div class="li"><b>${what}</b><span>${how}</span></div>`).join('')}</div>`;
  addStrip(BOTH, 'both', `<div class="row">${card(MIX.real, 'real')}${card(MIX.ours, 'ours')}</div><p class="note">${MIX.note}</p>`);
}
addHead(THINK, 'part', `<div><div class="kicker">${THOUGHT.kicker}</div><h2>${THOUGHT.h2}</h2></div><div>${THOUGHT.body.map((p) => `<p>${p}</p>`).join('')}</div>`);
heads[THINK].style.setProperty('--accent', 'var(--why)');
addStrip(THINK, 'real think', `
  <div class="row">${THOUGHT.cards.map((c) => `<div class="card"><div class="k">${c.k}</div><b>${c.title}</b><span>${c.text}</span></div>`).join('')}</div>
  <p class="note">${THOUGHT.note}</p>`);
addHead(IDEA, 'part', `<div><div class="kicker">${CONCEPT.kicker}</div><h2>${CONCEPT.h2}</h2></div><div>${CONCEPT.body.map((p) => `<p>${p}</p>`).join('')}</div>`);
heads[IDEA].style.setProperty('--accent', 'var(--idea)');
addStrip(IDEA, 'real idea', `
  <div class="row">${CONCEPT.cards.map((c) => `<div class="card"><div class="k">${c.k}</div><b>${c.title}</b><span>${c.text}</span></div>`).join('')}</div>
  <p class="note">${CONCEPT.note}</p>`);
addStrip(SEO, 'real', `
  <div class="row">${REAL.cards.map((c) => `<div class="card"><div class="k">${c.k}</div><b>${c.title}</b><span>${c.text}</span></div>`).join('')}</div>
  <p class="note">${REAL.note}</p>`);

addHead(CHECK, 'part', `<div><div class="kicker">${LIMITS.kicker}</div><h2>${LIMITS.h2}</h2></div><div>${LIMITS.body.map((p) => `<p>${p}</p>`).join('')}</div>`);
heads[CHECK].style.setProperty('--accent', 'var(--ink)');
addStrip(CHECK, 'real limits', `
  <div class="row">${LIMITS.cards.map((c, i) => `<div class="card"><i class="num">${i + 1}</i><b>${c.title}</b><span>${c.text}</span></div>`).join('')}</div>
  <p class="note">${LIMITS.note}</p>`);

addHead(ROUND, 'part', `<div><div class="kicker">${LOOP.kicker}</div><h2>${LOOP.h2}</h2></div><div>${LOOP.body.map((p) => `<p>${p}</p>`).join('')}</div>`);
heads[ROUND].style.setProperty('--accent', 'var(--ink)');

const tally = addStrip(VARIES, 'tally', '');

addHead(TEST, 'part', `<div><div class="kicker">${TRIAL.kicker}</div><h2>${TRIAL.h2}</h2></div><div>${TRIAL.body.map((p) => `<p>${p}</p>`).join('')}</div>`);
heads[TEST].style.setProperty('--accent', 'var(--ink)');
addHead(SAME, 'part', `<div><div class="kicker">${NOISE.kicker}</div><h2>${NOISE.h2}</h2></div><div>${NOISE.body.map((p) => `<p>${p}</p>`).join('')}</div>`);
heads[SAME].style.setProperty('--accent', 'var(--ink)');
const duels = { [TEST]: addStrip(TEST, 'duel', ''), [SAME]: addStrip(SAME, 'duel same', '') };
let testDone = {};
// Two rows of runs, one per side. The side that is running is marked.
function showDuel(which) {
  const trial = TRIALS[which];
  const names = Object.keys(trial.sides);
  const yours = (run) => cites(run).includes(MY_SITE);
  const finished = (testDone[names.at(-1)] ?? 0) >= trial.sides[names.at(-1)].runs.length;
  const row = (side) => {
    const { name, runs } = trial.sides[side];
    const done = testDone[side] ?? 0;
    const boxes = runs.map((run, i) => `<i class="${i < done ? (yours(run) ? 'yes' : 'no') : ''}">${i + 1}</i>`).join('');
    const sum = done === runs.length ? `cited you in <b>${runs.filter(yours).length} of ${runs.length}</b>` : '';
    const live = testRun !== null && testRun.side === side && !finished;
    return `<div class="side ${side}${live ? ' live' : ''}"><div class="name">${name}</div><div class="boxes">${boxes}</div><div class="sum">${sum}</div></div>`;
  };
  const cards = trial.cards
    ? `<div class="row">${trial.cards.map((c) => `<div class="card"><b>${c.title}</b><span>${c.text}</span></div>`).join('')}</div>`
    : '';
  duels[which].innerHTML = `${names.map(row).join('')}${cards}<p class="note">${trial.note}</p>`;
}
showDuel(TEST);
showDuel(SAME);

addHead(RESULT, 'part', `<div><div class="kicker">${VERDICT.kicker}</div><h2>${VERDICT.h2}</h2></div><div>${VERDICT.body.map((p) => `<p>${p}</p>`).join('')}</div>`);
heads[RESULT].style.setProperty('--accent', 'var(--ink)');
addStrip(RESULT, 'verdict', `
  <div class="scale">${VERDICT.scale.map((word) => `<span>${word}</span>`).join('')}</div>
  ${VERDICT.rows.map((r, i) => {
    const [low, high] = r.range;
    // The range grows out of the dot, so the dot is where it starts from.
    const origin = ((r.dot - low) / (high - low)) * 100;
    return `<div class="name ${r.tone}">${r.name}<span>${r.act}</span></div>
      <div class="axis ${r.tone}" style="--i:${i}">
        <i class="range" style="left:${low}%;width:${high - low}%;transform-origin:${origin}% 50%"></i>
        <i class="dot" style="left:${r.dot}%"></i>
      </div>
      <div class="what"><b>${r.title}</b><span>${r.text}</span></div>`;
  }).join('')}
  <p class="note">${VERDICT.note}</p>`);
const gapCards = [];
{
  const box = addStrip(GAPS, 'gaps', '');
  for (const m of MISSING) gapCards.push(el('div', 'card', `<b>${m.title}</b><span>${m.text}</span>`, box));
}
addStrip(BRIDGE, 'ifs', `
  <div class="row">${MISSING.map((m) => `<div class="card"><div class="k">${m.title}</div><b>${m.whatIf}</b></div>`).join('')}</div>
  <p class="then">Change one thing. Run it again. See if the answer moves.</p>`);

const cites = (run) => [...run.opened, ...run.snippet];

function showTally(done) {
  const yours = (run) => cites(run).includes(MY_SITE);
  const boxes = RUNS.map((run, i) => `<i class="${i < done ? (yours(run) ? 'yes' : 'no') : ''}">${i + 1}</i>`).join('');
  const cited = RUNS.slice(0, done).filter(yours).length;
  const sum = done === RUNS.length ? `Cited you in ${cited} of ${RUNS.length} runs` : '\u00a0';
  tally.innerHTML = `<div class="row">${boxes}</div><div class="sum">${sum}</div>`;
}

// ─── State ───────────────────────────────────────────────────────────────────

let step = -1;
const wave = { v: 0 };
let waveAnimation = null;

// One dot per line travels from the question to the answer.
function runWave(delay = 0, duration = WAVE_MS, loop = false) {
  if (waveAnimation) waveAnimation.cancel();
  wave.v = 0;
  waveAnimation = animate(wave, { v: [0, 1], duration, delay, ease: loop ? 'linear' : 'inOutSine', loop });
}

function showAnswer() {
  const run = activeRun();
  const cited = step >= VARIES || step === WRITE;
  let sources = '';
  if (run.memory) sources = '<div class="src"><span class="none">from memory, no sources</span></div>';
  else if (cited) {
    sources = `<div class="src">${cites(run).map((k) => `<span class="${k === MY_SITE ? 'me' : ''}">${SITES[k]}</span>`).join('')}</div>`;
  }
  // The last step asks the question the next part answers.
  const asking = step >= BRIDGE && step !== THINK && !testing();
  nAnswer.classList.toggle('closed', asking);
  nAnswer.innerHTML = asking ? '<b>?</b><span>Does the answer move</span>' : `${run.text}${sources}`;
}

// Everything on screen follows from the step and the run.
function apply() {
  const run = activeRun();
  if (run.opened.length) shown = run.opened;
  // From the step about pages on, the chart supposes it opens yours, next to the forum thread.
  const think = step === THINK;
  const supposed = step >= PAGES && !think && !testing();
  if (supposed) shown = SUPPOSED;
  // On the step about the search engine only the way to the results is lit.
  const seo = step === SEO;
  const both = step === BOTH;
  // On the step about a concept the chart steps aside for the two questions.
  const idea = step === IDEA;
  const loop = step === ROUND;
  const today = step === NOW;
  const aside = idea || loop || today;
  now.classList.toggle('on', today);
  chart.classList.toggle('away', aside);
  chain.classList.toggle('on', idea);
  round.classList.toggle('on', loop);
  // Both must be true or false and nothing else: classList.toggle flips on undefined.
  const running = step === VARIES || testing();       // the steps that play run after run
  const memoryRun = running && run.memory === true;
  const searchRun = running && !memoryRun;

  document.body.dataset.step = String(step);
  for (const col of columns) col.outer.classList.toggle('on', step >= col.from && step <= col.until);
  // While the rest is still closed, the answer stands apart so the dashed lines have room.
  cAnswer.outer.classList.toggle('far', step >= DECIDE && step <= READ);
  heads.forEach((h, i) => h.classList.toggle('on', i === step));
  strips.forEach((st, i) => st.classList.toggle('on', i === step));

  const fade = (node, dim) => node.classList.toggle('dim', dim);
  fade(nMemory, searchRun || seo);
  for (const node of [nSearch, ...nQueries]) fade(node, memoryRun);
  for (const node of [nWrite, ...nRead]) fade(node, memoryRun || seo);
  nSites.forEach((site, k) => {
    const picked = step >= READ && (supposed ? SUPPOSED : run.opened).includes(k);
    const used = step >= WRITE && run.snippet.includes(k);        // cited from its snippet
    const asked = step >= BRIDGE && !think && !testing() && k === MY_SITE;      // the one we would change
    site.classList.toggle('picked', picked);
    site.classList.toggle('ask', asked);
    fade(site, memoryRun || (!seo && step >= READ && !picked && !used && !asked));
    site.classList.toggle('flag', step === GAPS && k === MY_SITE);
  });
  nRead.forEach((read, slot) => {
    const k = shown[slot];
    read.textContent = SITES[k];
    read.classList.toggle('me', k === MY_SITE);
  });
  showAnswer();
  cWrite.kick.textContent = `5 \u00b7 cites ${cites(run).length}`;
  cList.kick.textContent = `3 \u00b7 ${step >= FEED && oursOn() ? 9 : 8} results`;

  // What is ours in the simulation. A frame is faint on the step about the other one.
  nAdded.classList.toggle('on', step >= FEED && !think && step !== SAME);
  // On the side without the change the added listing keeps its place, empty, so the list stays still.
  nAdded.classList.toggle('hole', step === TEST && !changedSide());
  const mark = (node, on, faint) => { node.classList.toggle('on', on); node.classList.toggle('faint', on && faint); };
  mark(frameList, step >= STAND && oursOn(), step === PAGES || seo);
  for (const frame of [...frameRead, linkRead]) mark(frame, step >= STAND && oursOn(), step === FEED || seo);
  // Room for the search engine before the results, and for the live web before the opened pages.
  chart.classList.toggle('tight', both);
  cList.outer.classList.toggle('apart', seo || both);
  cRead.outer.classList.toggle('apart', both);
  gate.classList.toggle('on', seo || both);
  gateLabel.classList.toggle('on', seo || both);
  if (seo || both) gateLabel.textContent = both ? MIX.labels.search : REAL.gate;
  gateWeb.classList.toggle('on', both);
  gateWebLabel.classList.toggle('on', both);
  for (const label of modelLabels) label.classList.toggle('on', both);
  for (const label of whyLabels) label.classList.toggle('on', think);
  for (const mark of limitMarks) mark.classList.toggle('on', step === CHECK);
  ties.forEach((tie, i) => tie.classList.toggle('on', i < (worldCards[step]?.length ?? 0)));

  for (const e of edges) {
    e.on = step >= e.from && step <= e.until && (!e.when || e.when()) && (!aside || e.from === step);
    e.lit = !(e.memory ? searchRun : memoryRun) && !(seo && (e.memory || e.span[0] >= 3));
    e.group.classList.toggle('on', e.on);
    e.group.classList.toggle('dim', !e.lit);
    if (e.label) e.label.classList.toggle('on', e.on && e.lit);
  }
  for (const path of redPaths) path.classList.toggle('on', step === GAPS);
}

// On the "it varies" step the same question is run five times.
let runTimer = null;
const pending = [];
function later(fn, ms) { pending.push(setTimeout(fn, ms)); }
function stopRuns() {
  clearInterval(runTimer);
  runTimer = null;
  while (pending.length) clearTimeout(pending.pop());
  stage.classList.remove('swap');
}
function startRuns() {
  stopRuns();
  let done = 0;
  showTally(0);
  const next = () => {
    if (done >= RUNS.length) return stopRuns();
    stage.classList.add('swap');
    later(() => {
      runIndex = done;
      apply();
      stage.classList.remove('swap');
      runWave();
    }, 220);
    later(() => { done += 1; showTally(done); }, 220 + WAVE_MS);
  };
  later(() => { next(); runTimer = setInterval(next, 2300); }, 500);
}

// On the step of the test the two sides take turns: a run as it is, then a run with the change.
function startTest() {
  stopRuns();
  const which = step;
  const { sides } = TRIALS[which];
  const names = Object.keys(sides);
  testRun = null;
  testDone = {};
  showDuel(which);
  const order = sides[names[0]].runs.flatMap((_, i) => names.map((side) => [side, i]));
  let turn = 0;
  const next = () => {
    if (turn >= order.length) return stopRuns();
    const [side, i] = order[turn];
    turn += 1;
    stage.classList.add('swap');
    later(() => {
      testRun = { ...sides[side].runs[i], side };
      apply();
      showDuel(which);
      stage.classList.remove('swap');
      runWave(0, TEST_WAVE_MS);
    }, 220);
    later(() => { testDone[side] = i + 1; showDuel(which); }, 220 + TEST_WAVE_MS);
  };
  later(() => { next(); runTimer = setInterval(next, 1900); }, 500);
}

const nav = document.getElementById('nav');
const dots = [];
for (let i = 0; i <= LAST; i++) {
  const dot = document.createElement('button');
  dot.type = 'button';
  dot.tabIndex = -1;       // the keys move the slides, so a dot must never keep the focus
  dot.setAttribute('aria-label', `Step ${i + 1}`);
  dot.addEventListener('click', () => { dot.blur(); go(i); });
  nav.appendChild(dot);
  dots.push(dot);
}

function go(next) {
  next = clamp(next, 0, LAST);
  if (next === step) return;
  step = next;
  history.replaceState(null, '', `#${step}`);
  dots.forEach((dot, i) => dot.classList.toggle('on', i === step));
  stopRuns();
  runIndex = 0;
  testRun = null;
  apply();
  if (step === VARIES) startRuns();
  else if (testing()) startTest();
  else if (step === ROUND) runWave(1200, LOOP_MS, true);
  else runWave(1000);
}

let lastKey = 0;
window.addEventListener('keydown', (event) => {
  if (event.metaKey || event.ctrlKey || event.altKey) return;
  // A held key, or a clicker that sends the same press twice, moves one step only.
  if (event.repeat || event.timeStamp - lastKey < 90) return event.preventDefault();
  lastKey = event.timeStamp;
  const key = event.key;
  if (['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter'].includes(key)) go(step + 1);
  else if (['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace'].includes(key)) go(step - 1);
  else if (key === 'Home') go(0);
  else if (key === 'End') go(LAST);
  else if (key >= '1' && key <= '5') go(DECIDE + Number(key) - 1);
  else if (key === 'f' || key === 'F') {
    if (document.fullscreenElement) document.exitFullscreen();
    else document.documentElement.requestFullscreen();
  } else return;
  event.preventDefault();
});

// Sizes follow the window, so a new window size (full screen) is shown at once
// and does not play the columns' opening again.
let resizing = 0;
window.addEventListener('resize', () => {
  document.body.classList.add('still');
  clearTimeout(resizing);
  resizing = setTimeout(() => document.body.classList.remove('still'), 150);
});

// ─── Drawing the lines ───────────────────────────────────────────────────────

const boxes = new Map();
let originX = 0, originY = 0;
function box(node) {
  let b = boxes.get(node);
  if (!b) {
    const r = node.getBoundingClientRect();
    b = { l: r.left - originX, r: r.right - originX, t: r.top - originY, b: r.bottom - originY };
    b.cx = (b.l + b.r) / 2;
    b.cy = (b.t + b.b) / 2;
    boxes.set(node, b);
  }
  return b;
}
const resolve = (end) => (typeof end === 'function' ? end() : end);

function frame() {
  // Read every position first, then write every line, so the page is laid out once.
  boxes.clear();
  const origin = stage.getBoundingClientRect();
  originX = origin.left;
  originY = origin.top;
  const drawn = [];
  for (const e of edges) {
    if (!e.on) continue;
    const a = box(resolve(e.a));
    const b = box(resolve(e.b));
    let d;
    if (e.back) {
      // Up from the last stop, across above the row, and down into the first.
      const y = Math.min(a.t, b.t) - 62;
      const r = 18;
      d = `M${a.cx} ${a.t}L${a.cx} ${y + r}Q${a.cx} ${y} ${a.cx - r} ${y}L${b.cx + r} ${y}Q${b.cx} ${y} ${b.cx} ${y + r}L${b.cx} ${b.t}`;
    } else if (e.down) {
      // From the box of the word, right under the word, down to the top of the next box.
      const x = clamp(a.cx, b.l + 24, b.r - 24);
      const top = box(resolve(e.a).closest('.node')).b;      // the word's own box
      const mid = (top + b.t) / 2;
      d = `M${a.cx} ${top}C${a.cx} ${mid} ${x} ${mid} ${x} ${b.t}`;
    } else if (e.over) {
      const r = Math.min(16, Math.max(0, b.t - a.cy));
      d = `M${a.r} ${a.cy}L${b.cx - r} ${a.cy}Q${b.cx} ${a.cy} ${b.cx} ${a.cy + r}L${b.cx} ${b.t}`;
    } else {
      const bend = Math.max(12, (b.l - a.r) * 0.5);
      d = `M${a.r} ${a.cy}C${a.r + bend} ${a.cy} ${b.l - bend} ${b.cy} ${b.l} ${b.cy}`;
    }
    drawn.push([e, d]);
  }
  const red = [];
  if (step === GAPS) {
    const list = box(cList.stack);
    const bottom = box(nSites[nSites.length - 1]).b;
    const mine = box(nSites[MY_SITE]);
    gapCards.forEach((card, i) => {
      const c = box(card);
      if (i < 2) {
        const x = list.l + (list.r - list.l) * (i === 0 ? 0.3 : 0.7);
        const mid = (c.t + bottom) / 2;
        red.push(`M${c.cx} ${c.t}L${c.cx} ${mid}L${x} ${mid}L${x} ${bottom + 4}`);
      } else {
        const lane = c.t - (c.t - bottom) * 0.22;
        const gap = mine.r + (box(nRead[0]).l - mine.r) * 0.5;
        red.push(`M${c.cx} ${c.t}L${c.cx} ${lane}L${gap} ${lane}L${gap} ${mine.cy}L${mine.r + 4} ${mine.cy}`);
      }
    });
  }

  // The frames, and the line from each card under the chart to the frame it explains.
  const cards = worldCards[step];
  const shapes = [];
  if (step >= STAND) {
    const pad = 7;
    const first = box(cList.stack.firstElementChild);
    const last = box(cList.stack.lastElementChild);
    const list = { l: first.l - pad, r: first.r + pad, t: first.t - pad, b: last.b + pad };
    shapes.push([frameList, list]);
    const reads = nRead.map((read) => { const r = box(read); return { l: r.l - pad, r: r.r + pad, t: r.t - pad, b: r.b + pad }; });
    reads.forEach((r, i) => shapes.push([frameRead[i], r]));
    const lower = reads[reads.length - 1];
    shapes.push([linkRead, `M${lower.l + 16} ${reads[0].b}L${lower.l + 16} ${lower.t}`]);
    (cards ?? []).forEach((card, i) => {
      const c = box(card);
      // On the first of the three steps each card has its own frame. After it, all go to one.
      const target = step === PAGES || (step === STAND && i === 1) ? lower : list;
      const x = (target.l + target.r) / 2;
      const bus = (c.t + list.b) / 2;
      shapes.push([ties[i], `M${c.cx} ${c.t}L${c.cx} ${bus}L${x} ${bus}L${x} ${target.b + 5}`]);
    });
  }
  if (step === SEO || step === BOTH) {
    const first = box(cList.stack.firstElementChild);
    const last = box(cList.stack.lastElementChild);
    const from = Math.max(...nQueries.map((query) => box(query).r));
    const room = first.l - 7 - from;
    const band = { l: from + room * 0.24, r: first.l - 7 - room * 0.24, t: first.t - 7, b: last.b + 7 };
    shapes.push([gate, band]);
    // The label stands beside the band's top, in the empty corner above the first query.
    gateLabel.style.left = `${band.l - 9}px`;
    gateLabel.style.top = `${band.t + 3}px`;
    if (step === BOTH) {
      const start = first.r + 7;
      const gap = Math.min(...nRead.map((read) => box(read).l)) - 7 - start;
      const web = { l: start + gap * 0.24, r: start + gap * 0.76, t: band.t, b: band.b };
      shapes.push([gateWeb, web]);
      // Its label stands on the other side, above the first opened page.
      gateWebLabel.style.left = `${web.r + 9}px`;
      gateWebLabel.style.top = `${web.t + 3}px`;
      modelNodes.forEach((node, i) => {
        const b = box(node);
        modelLabels[i].style.left = `${b.cx}px`;
        modelLabels[i].style.top = `${b.b + 8}px`;
      });
    }
  }
  if (step === THINK) {
    // Each question stands at the decision it is about.
    const at = [box(nSearch), box(nRead[0]), box(nWrite)];
    const place = (label, x, y) => { label.style.left = `${x}px`; label.style.top = `${y}px`; };
    place(whyLabels[0], at[0].cx, at[0].b + 8);
    place(whyLabels[1], at[1].cx, at[1].t - 34);
    place(whyLabels[2], at[2].cx, at[2].b + 8);
  }
  if (step === CHECK) {
    // The model's own step, your listing, the added listing and the answer.
    // On a box the number sits on a top corner. A listing is too thin for that, so it sits inside, at the end.
    const corner = (b, x) => [x, b.t];
    const inside = (b) => [b.r - 16, b.cy];
    const search = box(nSearch);
    const answer = box(nAnswer);
    const at = [corner(search, search.r), inside(box(nSites[MY_SITE])), inside(box(nAdded)), corner(answer, answer.l)];
    at.forEach(([x, y], i) => {
      limitMarks[i].style.left = `${x}px`;
      limitMarks[i].style.top = `${y}px`;
    });
  }
  for (const [node, to] of shapes) {
    if (typeof to === 'string') node.setAttribute('d', to);
    else {
      node.setAttribute('x', to.l);
      node.setAttribute('y', to.t);
      node.setAttribute('width', to.r - to.l);
      node.setAttribute('height', to.b - to.t);
    }
  }

  for (const [e, d] of drawn) {
    e.path.setAttribute('d', d);
    if (e.label) {
      const mid = e.path.getPointAtLength(e.path.getTotalLength() / 2);
      e.label.style.left = `${mid.x}px`;
      e.label.style.top = `${mid.y}px`;
    }
  }
  red.forEach((d, i) => redPaths[i].setAttribute('d', d));

  const moving = wave.v > 0 && wave.v < 1;
  for (const e of edges) {
    const local = moving && e.on && e.lit ? (wave.v * 6 - e.span[0]) / (e.span[1] - e.span[0]) : -1;
    if (local > 0 && local < 1) {
      const p = e.path.getPointAtLength(local * e.path.getTotalLength());
      e.dot.setAttribute('cx', p.x);
      e.dot.setAttribute('cy', p.y);
      e.dot.style.opacity = String(Math.min(1, 4 * local, 4 * (1 - local)));
    } else {
      e.dot.style.opacity = '0';
    }
  }
  nAnswer.classList.toggle('lit', wave.v > 0.93 && wave.v < 1);
  nSay2.classList.toggle('lit', step === IDEA && wave.v > 0.93 && wave.v < 1);
  // On the loop each stop lights up as the dot reaches it.
  const turn = wave.v * 6;
  nStops.forEach((stop, i) => stop.classList.toggle('lit', step === ROUND && moving && (Math.abs(turn - i) < 0.3 || (i === 0 && turn > 5.7))));
  requestAnimationFrame(frame);
}

// A page opened on a step shows that step at once, without playing the way there.
const wanted = Number(location.hash.slice(1));
document.body.classList.add('still');
go(Number.isInteger(wanted) ? wanted : TITLE);
requestAnimationFrame(() => requestAnimationFrame(() => document.body.classList.remove('still')));
requestAnimationFrame(frame);
