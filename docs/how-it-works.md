# How GeoRilla works

## 1. Adding a project

You give a name, a website and, if you like, a description.

1. The project is saved under your account.
2. An empty description is filled in with your home page's title.
3. An empty default world is created: "the web as it is". Questions asked later use it unless
   you test a change.
4. The project's home page opens. It shows your site's icon and suggests adding questions or
   using Discover.

No model is called, the site is not crawled, no questions are created and nothing is scheduled.
Only your home page is fetched, for its title and icon.

### Defaults

| Setting | Value |
| --- | --- |
| Runs per question, per engine, per observation | 5 |
| Daily observation schedule | off |
| Observation runs allowed per day | 200 |

### What counts as "you"

An answer mentions you when it uses your brand name or one of your other names. A citation is
yours when it points at your website or one of your other domains. Other names and domains are
added under **Settings → Brand**. Changing them measures stored observations again. The website
itself cannot be changed from the app.

### Code

- `backend/app/api/projects.py`: create and update
- `backend/app/services/site_info.py`: the title and icon
- `frontend/src/features/projects/ProjectSettings.tsx`: brand names and domains

## 2. What you sell (Discover page)

You list your offerings: the products or services you sell.

There are two ways to add them:

- **Suggest from my site:** one model call, made only when you click. The app reads the text of
  your home page (that page only, up to 8,000 characters) and your description, and proposes up
  to 8 offerings.
- **Add offering:** you type one yourself.

### What an offering holds

| Field | Meaning |
| --- | --- |
| Name | What you call it |
| Summary | One sentence on what it is and who it is for |
| Customer words | Everyday names for this kind of thing, such as "bread flour" |
| Pages | Pages on your site about it |

### Worth knowing

- Suggestions go straight into the list, with no accept step. Edit or remove wrong ones: later
  steps are built on them.
- A suggestion whose name is already in the list is skipped.
- Suggested offerings have no pages. Add them yourself: it affects whether a pathway later says
  "No page" or "Not found".
- Customer words sort questions into three kinds: **direct** (names you), **adjacent** (names
  your kind of product) and **indirect** (names neither).
- The suggestion fails if the home page cannot be read and the description is empty.

### Code

- `backend/app/discover/generate.py`: the model call and reading the home page
- `backend/app/discover/jobs.py`: saving what it proposes
- `frontend/src/features/discover/DiscoverPage.tsx`: the screen

## 3. Finding questions (Discover page)

You click **Find questions**. It runs in the background worker and usually takes a minute or two.

### What it does

1. Writes 12 questions from your home page, description and offerings. At most two may name you.
   One model call.
2. For each offering (up to 8), works out 3 customer needs: the problem a person has before they
   know your kind of product is the answer. One model call per offering.
3. Writes 2 questions for each need. These name neither you nor your kind of product.
4. Skips repeats. A question close in meaning to one the project already has is left out,
   including ones you rejected earlier.

For a bread flour seller, a need might be "my homemade bread comes out dense", with the question
"Why doesn't my bread rise properly?"

### What you get

- Questions marked as **candidates**. None is tracked until you accept it.
- **Needs**, each linked to the offering it came from. Pathways are built on this link later.

### Worth knowing

- With one offering it takes 2 model calls; with 8, it takes 9.
- With no offerings you get only the 12 general questions and no needs, so no pathways.

### Engine searches are not candidates

The searches a real engine runs while answering are stored and listed on each question's page.
They are the engine's own wording for a lookup, so they are not proposed as questions. **Add as
a question** keeps one you want to track, and it shares the need of the question it was searched
for. Candidates that earlier versions made from searches are still stored but no longer listed.

### Code

- `backend/app/discover/generate.py`: the model calls
- `backend/app/discover/jobs.py`: saving questions and needs
- `backend/app/discover/similar.py`: recognising repeats
- `backend/app/discover/searches.py`: engine searches

## 4. Reviewing the candidates (Discover page)

You decide which questions to track, under **Candidates**. No model is called.

Each candidate shows the question, where it came from, how direct it is and, if it was written
for a need, that need.

| You do | What happens |
| --- | --- |
| **Accept** | It moves to **Questions**, keeps its need, and can be observed and used in experiments |
| **Reject** | It goes to **Rejected** and is not proposed again, even reworded |
| **Put back** | A rejected question returns to the candidates |

Click the list to use the keyboard: J and K move, A accepts, R rejects. **Reject all shown**
clears a whole group after a second click. The page has no "accept all".

### Worth knowing

- Accepting asks nothing. No engine is called until you observe or switch on the daily schedule.
- Each accepted question costs money every time it is observed. With 5 runs on 3 engines,
  10 questions make 150 runs, against a daily limit of 200.
- An experiment needs at least five questions for a verdict.

### After accepting (Questions page)

- **Edit:** earlier answers stay counted under the new wording.
- **Remove:** one click, no confirmation. The question and its answers are kept, and it can be
  brought back with **Put back** under **Removed**, below the table. Putting back is refused if
  the same question has been added again.

### Code

- `backend/app/services/discover.py`: accept, reject and put back
- `backend/app/services/experiments.py`: edit, remove and restore
- `frontend/src/features/discover/DiscoverPage.tsx`: the review screen
- `frontend/src/features/experiments/QuestionsPage.tsx`: the question list
