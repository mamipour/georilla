# Webinar slides: the flowchart

The webinar's slides as one interactive page, `flow.html`. It starts as Question → Answer and
grows one column per step, with one example question, and invented brands and sites.

## Open it

Double-click `flow.html`, or open it in Chrome. It needs no server and no network.

## Keys

| Key | What it does |
| --- | --- |
| Right, Down, Space, Enter, Page Down | Next step |
| Left, Up, Backspace, Page Up | Previous step |
| 1 to 5 | Jump to that one of the five steps of the answer |
| Home, End | First step, last step |
| F | Full screen |

The dots at the bottom also jump to a step. The step is kept in the address (`#3`), so a reload
comes back to the same place.

## The twenty-three steps

| # | What is on screen |
| --- | --- |
| 0 | Title, with Question → a closed box → Answer |
| 1 | What people do today: six cards with the chart away, each with what is true about it and what is missing |
| 2 | The closed box again: a question goes in, an answer comes out, what happens in between |
| 3 | The box opens: answer from memory, or search the web |
| 4 | The three searches the chatbot writes |
| 5 | The eight results that come back, with three listings as the chatbot sees them: title, address, age, snippet |
| 6 | The two results it opens |
| 7 | The answer it writes, and which sources it cites: two pages it read, and one from its snippet alone |
| 8 | The same question run five times, with a count of the runs that cite you |
| 9 | The three ways to be missing, each tied to its place in the chart |
| 10 | The what-if: one question per way of being missing, and the answer turned into a "?" |
| 11 | Where the simulation stands: a yellow frame around the results and around each opened page |
| 12 | Changing the results: a listing is added, and your snippet is rewritten |
| 13 | Changing a page: your own, one that does not exist yet, or someone else's with you in it |
| 14 | Why SEO still matters: a green band for the search engine between the queries and the results, and the three things it decides |
| 15 | What is real and what is ours: green bands and labels for the real model, search and pages, yellow frames for what we change |
| 16 | The chain of thought: three "why?" labels at the decisions whose reasoning is hidden, what the engines give instead, an example and the advice |
| 17 | Aim for a concept: the chart gives way to two questions in a chain, a problem question whose answer names no product but passes on a concept, and the question about the concept, whose answer cites you. It uses a second example, personalized books for children |
| 18 | A fair test: the chart runs the question on the web as it is and on the web with your change, in turn, and two rows of runs count how often each side cites you |
| 19 | The noise: the same test with nothing changed on either side, two rows that still differ, and three points on what a test needs before it gives a verdict |
| 20 | Reading a result: three ranges drawn against a line of zero, one per verdict (supported, inconclusive, not supported), with what each means |
| 21 | The limits: four numbered cards on what the simulation cannot do, with the same numbers at the parts of the chart they are about |
| 22 | The loop: the chart gives way to five stops in a row (observe, find the gap, simulate, ship, verify) with a line from the last back to the first, and a dot that keeps going round |

On each step the newest column is joined to the answer by dotted lines, which stand for the part
not opened yet. A dot travels along every line from the question to the answer.

## Change it

| File | What is in it |
| --- | --- |
| `src/content.js` | The words of the steps, and the example brands and sites |
| `src/flow.js` | The columns, lines and steps, and the example cards under the chart |
| `flow.css` | The sizes, boxes and lines |

After changing anything in `src/`, run `./build.sh` to rebuild `flow.bundle.js`. It uses the
esbuild that the frontend already has installed. A change to `flow.css` needs no rebuild.

## Borrowed code

`vendor/` holds Anime.js 5.1.0, under the MIT licence. Its licence file is next to it.
