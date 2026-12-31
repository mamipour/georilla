// All the words on screen. The brands and sites are invented.

export const QUESTION = 'What is the best accounting software for a small bakery?';

export const PARTS = [
  {
    color: '#ff8a5b',
    title: 'Memory or search',
    body: [
      'The model first decides whether to search at all.',
      'When it answers from memory, nothing you change on your site today affects that answer.',
    ],
  },
  {
    color: '#ffcc4d',
    title: 'Rewrites the question',
    body: [
      'It writes its own search queries, often several. They are not the words the person typed.',
      'You have to show up for its queries, not for the user\u2019s.',
    ],
  },
  {
    color: '#8fe36b',
    title: 'Sees listings, not pages',
    body: [
      'Each search returns a title and a snippet per result, often with the page\u2019s age. It chooses what to look at from those alone.',
      'The snippet is an extract of your page. The search engine writes it, to match the query.',
    ],
  },
  {
    color: '#45d4c8',
    title: 'Reads only a few pages',
    body: [
      'It opens only a few of the results. The rest it knows only from their snippets.',
      'Being in the results is not the same as being read.',
    ],
  },
  {
    color: '#6aa8ff',
    title: 'Writes, and cites some',
    body: [
      'It writes from the pages it opened and from the snippets of the rest. A citation can come from a snippet alone.',
      'A page can be found and still not cited. Often a third-party page carries the answer.',
    ],
  },
];

// The three ways to be missing, and the step each one drops out at.
export const MISSING = [
  { title: 'No page', text: 'You have nothing that answers the question.',
    whatIf: 'What if you had a page that answers this?' },
  { title: 'Not found', text: 'You have a page, and the search did not bring it back.',
    whatIf: 'What if the search brought your page back?' },
  { title: 'Found, not cited', text: 'Your page was in the results, and the model used others.',
    whatIf: 'What if your snippet gave the answer?' },
];

// The text of the steps that are not one of the five steps of the answer.
export const SLIDES = {
  title: {
    kicker: 'Webinar',
    h1: 'Under the Hood',
    h2: 'How AI chatbots choose what to recommend',
    p: 'And how to test your changes before you touch anything.',
  },
  inout: { kicker: 'So, first', h2: 'A question goes in.<br>An answer comes out.', p: 'To know what will work, first see what happens in between.' },
  varies: { h2: 'Run it again, get a different answer.', p: 'Same question, five runs. One answer is an anecdote.' },
  missing: { h2: 'Three ways to be missing' },
  bridge: {
    h2: 'What if we could change one step and simulate it?',
    p: 'Same question, one thing changed, run again. Before you touch your site.',
  },
};

// The three steps after the bridge: the simulation stands between the chatbot and the web.
export const WORLD = {
  kicker: 'Changing the hypothetical world',
  stand: {
    h2: 'A copy of the web you can edit',
    body: [
      'In our own simulation we stand between the chatbot and the web. The model is untouched. Only what the web hands it changes.',
      'The real engines never see any of it.',
    ],
    cards: [
      { title: 'Search results', text: 'Every search it runs comes back through us. We can add a listing, or rewrite one.' },
      { title: 'Opened pages', text: 'Every page it opens comes through us. We can hand it an edited copy.' },
    ],
    note: 'Same model. Same question. Only the yellow parts change.',
  },
  results: {
    h2: 'Change what the search returns',
    body: [
      'Add a listing that was not there, or rewrite the snippet of one that was.',
      'The chatbot gets the list as if the web had sent it.',
    ],
    note: 'The snippet you write is your guess. A real search engine writes its own.',
  },
  pages: {
    h2: 'Change what a page says',
    body: [
      'When it opens a page, it gets our edited copy.',
      'Your own page, a page that does not exist yet, or someone else\u2019s page with you in it.',
    ],
    note: 'Nothing is published. The real pages and the real engines are untouched.',
  },
};

// The step after the simulation: back in the real world, a search engine decides all of this.
export const REAL = {
  kicker: 'Back in the real world',
  h2: 'Why SEO still matters',
  body: [
    'The chatbot does not read the web. It asks a search engine, and reads what comes back.',
    'In the simulation we typed the listing in. For real, only the search engine can put it there.',
  ],
  gate: 'search engine',
  cards: [
    { k: 'Listed or not', title: 'It decides if you are in the list',
      text: 'A page it has not indexed, or does not rank for the chatbot\u2019s own query, never reaches the model.' },
    { k: 'Your snippet', title: 'It writes your snippet',
      text: 'The extract is cut from your page by the search engine, to match the query. You cannot send your own.' },
    { k: 'Your age', title: 'It says how old your page is',
      text: 'In our tests, three results in four came stamped with the page\u2019s age.' },
  ],
  note: 'Two of the three ways to be missing happen at this step. The third hangs on a snippet the search engine writes.',
};

// The step after that: how much of the simulation is the real thing.
export const MIX = {
  kicker: 'Inside the simulation',
  h2: 'What is <em class="real">real</em>, and what is <em class="ours">ours</em>',
  body: [
    'The model, the search and the pages are the real ones. Only the yellow parts are ours.',
    'It is still one model on one engine\u2019s search, not the three engines or their apps.',
  ],
  labels: { model: 'real model', search: 'real search', pages: 'real pages' },
  real: {
    k: 'Real',
    rows: [
      ['The model', 'a real one, running the same steps'],
      ['The search', 'the engine\u2019s own results, snippets and page ages'],
      ['The pages', 'fetched from the live web when it opens them'],
    ],
  },
  ours: {
    k: 'Ours',
    rows: [
      ['An added listing', 'an address, title and snippet you type. No AI.'],
      ['A reworded listing', 'your text in place of the engine\u2019s'],
      ['A new page', 'your text, served as is'],
      ['An edit to a real page', 'your instruction, applied once by one AI call'],
    ],
  },
  note: 'The results and the pages are saved once per test, so every run of it sees the same web.',
};

// The part nobody outside gets to read: why the model decided what it did.
export const THOUGHT = {
  kicker: 'A missing part',
  h2: 'The chain of thought',
  body: [
    'Reading the model\u2019s reasoning shows how it thinks and why it decides. The engines hide it.',
    'What they give is a summary. It is incomplete, and still worth reading.',
  ],
  whys: ['why search?', 'why these two?', 'why cite these?'],
  cards: [
    { k: 'What you get', title: 'A summary, if you ask',
      text: 'Neither OpenAI nor Anthropic returns the raw reasoning. A summary at most, and on the newest models nothing unless you ask.' },
    { k: 'From our own tests', title: 'It spots a sales pitch',
      text: 'In its summary, ChatGPT noted that a page read as promotional, and chose to leave it out.' },
    { k: 'So', title: 'Help it decide, don\u2019t sell',
      text: 'Write what makes sense to a careful reader. On other sites too, aim for a comparison with you in it, not a promotion of you.' },
  ],
  note: 'A summary is not the full reasoning. Read it as a clue, not as proof.',
};

// Not every question ends in a product: aim for a concept the answer passes on, which leads
// to a question you can win. A second example, apart from the bakery: personalized books for
// children. The names and the answers are invented.
export const CONCEPT = {
  kicker: 'Think in two steps',
  h2: 'Not every question<br>ends in a product',
  body: [
    'Some questions are about a problem, not a product. The answer will not point to a shop.',
    'Aim for a concept instead: a phrase the answer uses, which leads to a question you can win.',
  ],
  first: {
    k: 'A problem question',
    question: 'My child does not share. How can I help him?',
    answer: 'Stay calm, and show sharing yourself. Praise it when it happens. Try <mark>bibliotherapy</mark>: bedtime stories about a child who learns to share.',
    sources: 'no product named',
  },
  hop: 'the parent asks about it',
  second: {
    question: 'What is bibliotherapy for bedtime stories? Where do I find books like that?',
    answer: 'Stories written around what your child is going through. <b>Tuckintales</b> makes them personal, with your child as the hero.',
    sources: ['tuckintales.example', 'readingtogether.example'],
  },
  cards: [
    { k: 'The first question', title: 'Advice, not a shop', text: 'Asked about a problem, a chatbot gives advice. It rarely names a product, and your page will not change that.' },
    { k: 'What you aim for', title: 'A concept it can pass on', text: 'Explain the idea well, on your site and on others, so the answer starts to use the phrase.' },
    { k: 'The next question', title: 'One that few compete for', text: 'Whoever asks about the concept is looking for what you make. Be the best answer to it.' },
  ],
  note: 'You cannot be the answer to the first question. You can be where it leads.',
};

// The test: the same question on the web as it is, and on the web with your change.
// Each run has the shape of FLOW_RUNS. The numbers are an invented example.
export const TRIAL = {
  kicker: 'The test',
  h2: 'A fair test has two sides',
  body: [
    'We cannot read why it decides. We can test what it does.',
    'Ask the same question several times on the web as it is, and the same number of times on the web with your change.',
  ],
  sides: {
    base: {
      name: 'Web as it is',
      runs: [
        { opened: [0, 2], snippet: [4], text: 'Doughcount is a strong pick for ingredient costing.' },
        { opened: [2, 4], snippet: [3], text: 'Crumbtally is the cheapest for a single shop.' },
        { memory: true, opened: [], snippet: [], text: 'Popular choices include Doughcount and Crumbtally.' },
        { opened: [0, 1], snippet: [3], text: 'Ovenledger and Doughcount both suit a small bakery.' },
        { opened: [0, 5], snippet: [], text: 'Doughcount leads for bakeries that cost by recipe.' },
      ],
    },
    change: {
      name: 'With your change',
      runs: [
        { opened: [1, 2], snippet: [4], text: 'Ovenledger costs each recipe by ingredient.' },
        { opened: [0, 1], snippet: [], text: 'Ovenledger and Doughcount both suit a small bakery.' },
        { memory: true, opened: [], snippet: [], text: 'Popular choices include Doughcount and Crumbtally.' },
        { opened: [1, 4], snippet: [3], text: 'Ovenledger is built for food businesses.' },
        { opened: [1, 5], snippet: [], text: 'For a small bakery, Ovenledger is a strong pick.' },
      ],
    },
  },
  note: 'Same model, same question, same saved results and pages. The gap between the two rows is the result.',
};

export const QUERIES = [
  'best accounting software for small bakery',
  'bakery bookkeeping software ingredient costing',
  'small food business accounting app reviews',
];

// The eight results, in the order they came back. Index 1 is yours.
export const SITES = [
  'shopreviews.example', 'ovenledger.example', 'bakersforum.example', 'doughcount.example',
  'crumbtally.example', 'bakerytoday.example', 'foodbizguide.example', 'shopledgers.example',
];
export const MY_SITE = 1;

// Which results each query returned.
export const RESULTS_OF = [[0, 1, 2], [3, 4, 5], [6, 7]];

// Five runs of the same question. `opened` holds the results that were read and cited.
// `opened` are the results it opened and cited. `snippet` are results it cited from the
// snippet alone, without opening them.
export const FLOW_RUNS = [
  { opened: [0, 2], snippet: [4], text: 'Doughcount is a strong pick for ingredient costing.' },
  { opened: [0, 1], snippet: [3], text: 'Ovenledger and Doughcount both suit a small bakery.' },
  { memory: true, opened: [], snippet: [], text: 'Popular choices include Doughcount and Crumbtally.' },
  { opened: [2, 4], snippet: [3], text: 'Crumbtally is the cheapest for a single shop.' },
  { opened: [1, 5], snippet: [], text: 'Ovenledger is built for food businesses.' },
];

// The same test with nothing changed: both sides are the web as it is. The second side is the
// five runs of the "it varies" step, so the two counts differ. The numbers are an invented example.
export const NOISE = {
  kicker: 'Before you trust it',
  h2: 'Change nothing,<br>and it still moves',
  body: [
    'Run the same test with no change at all. The two rows still differ.',
    'That gap is the noise. A real effect has to be bigger than it.',
  ],
  sides: {
    base: { name: 'Web as it is', runs: TRIAL.sides.base.runs },
    again: { name: 'Web as it is, again', runs: FLOW_RUNS },
  },
  cards: [
    { title: 'One question is not enough', text: 'A test asks several questions. With fewer than five it gives no verdict.' },
    { title: 'Several runs on each side', text: 'Every question is run the same number of times on both sides. Five by default.' },
    { title: 'A range, not a number', text: 'The result is the gap with a range around it. If the range includes zero, it is inconclusive.' },
  ],
  note: 'A test with no change should call no winner. If it does, do not trust the test.',
};

// Reading the result of a test. The verdict words are the product's own. The ranges are a
// drawing, not data: `range` and `dot` are places on a line from 0 to 100 with zero at 50.
export const VERDICT = {
  kicker: 'The result',
  h2: 'Three ways a test can end',
  body: [
    'Over all the questions, the result is the gap between the two sides, with a range around it.',
    'Where the range sits against zero gives the verdict.',
  ],
  scale: ['worse', 'no change', 'better'],
  rows: [
    { tone: 'good', name: 'Supported', act: 'ship it', range: [58, 90], dot: 74,
      title: 'The whole range is above zero', text: 'Your change helped. Ship it, then watch the real engines.' },
    { tone: 'flat', name: 'Inconclusive', act: 'run more', range: [39, 77], dot: 58,
      title: 'The range includes zero', text: 'The test cannot tell. It keeps you from shipping a change that did nothing.' },
    { tone: 'bad', name: 'Not supported', act: 'drop it', range: [12, 42], dot: 27,
      title: 'The whole range is below zero', text: 'Your change made it worse.' },
  ],
  note: '1 of 5 against 4 of 5 was one question: a gap, not a verdict. A verdict needs at least five questions.',
};

// The limits of the simulation, each with a place on the chart: the model's own step, your
// listing, the added listing and the answer, in that order.
export const LIMITS = {
  kicker: 'The limits',
  h2: 'A simulation is<br>a prediction',
  body: [
    'So check it. It tells you what is worth shipping, not what will happen.',
    'Four things it cannot do for you.',
  ],
  cards: [
    { title: 'One model, one search', text: 'It runs one real model on one engine\u2019s search. Each chatbot has its own.' },
    { title: 'Your snippet is a guess', text: 'You type the snippet you hope for. The real search engine writes its own.' },
    { title: 'Found is still your job', text: 'An added listing asks: if I were found, would I be cited? It does not get you found.' },
    { title: 'It counts you, not ideas', text: 'It counts your citations and mentions. Whether a concept shows up, you read in the answers.' },
  ],
  note: 'So ship the winner, then watch the real engines.',
};

// The closing slide of the part: the whole loop, five stops and back to the first.
// `tone` says whose ground a stop is on: the real engines, or what is ours.
export const LOOP = {
  kicker: 'Put together',
  h2: 'The loop',
  body: [
    'Observe, find the gap, simulate, ship, verify. Then the next gap.',
    'Everything so far was one turn of it.',
  ],
  stops: [
    { k: 'Real engines', tone: 'real', title: 'Observe', text: 'Ask the questions your customers ask, on the real engines, several times each.' },
    { k: 'Your gaps', tone: '', title: 'Find the gap', text: 'See where you are missing, and which way: no page, not found, or found but not cited.' },
    { k: 'A copy of the web', tone: 'ours', title: 'Simulate', text: 'Test one change on both sides. Keep it only if the test supports it.' },
    { k: 'Your site', tone: '', title: 'Ship', text: 'Publish the change that won. Nothing was touched until now.' },
    { k: 'Real engines', tone: 'real', title: 'Verify', text: 'Watch the real engines in the weeks after. Did they move?' },
  ],
  back: 'then the next gap',
  note: 'Next: the same five stops, live.',
};

// Part 1: what people do today. For each, what is true about it and what is missing.
export const TODAY = {
  kicker: 'Where we all start',
  h2: 'Six things everyone tries',
  body: [
    'None of them is foolish, and some of them work.',
    'What they share is in the last line.',
  ],
  labels: ['True', 'Missing'],
  cards: [
    { title: 'Treat it as SEO', yes: 'Chatbots search the web, so ranking helps.', no: 'It writes its own searches and picks by its own rules.' },
    { title: 'Ask the chatbot once', yes: 'You see one real answer.', no: 'Ask again and you get a different one.' },
    { title: 'Add the technical extras', yes: 'llms.txt, schema and FAQ blocks are cheap and harmless.', no: 'Nobody checks whether an answer changed.' },
    { title: 'Rewrite content \u201cfor AI\u201d', yes: 'The advice comes from real studies.', no: 'They were not run on your questions or your market.' },
    { title: 'Chase mentions elsewhere', yes: 'Often the thing that matters most.', no: 'Slow and costly, and the sites are picked by guessing.' },
    { title: 'Buy a dashboard', yes: 'It shows where you stand.', no: 'Not what to change, or what caused a move.' },
  ],
  note: 'Each one is a change made on belief. When the number moves, you cannot tell why.',
};
