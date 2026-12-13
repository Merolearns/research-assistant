# Research Assistant

A small Flask app that answers a research question by pulling text from several sources and building a cited report out of their own sentences.

It is **extractive, not generative**. There is no language model and no API key. Every sentence in a report is copied from a source and tagged with a citation number, so you can always check where it came from. It cannot paraphrase, reason across sources, or write new text.

## What it does

- **Sources**: Wikipedia (search API plus page summaries), arXiv (Atom API), and a bundled offline corpus of 11 short reference notes on AI and data topics. Live sources use stdlib `urllib` with a 6 second timeout. If one fails, the report marks it unavailable and uses the rest, so the app still works with no network.
- **Synthesis** (`engine.py`): splits sources into sentences, scores each by IDF-weighted overlap with the question, and picks the top ones while spreading picks across sources. The report has:
  - Summary: the three strongest sentences, cited
  - Key findings: up to six cited sentences
  - Where sources agree: sentence pairs from different sources that share key terms
  - Where sources conflict or differ: related pairs whose numbers differ, or whose positive and negative stance words point opposite ways. This is a heuristic and is labelled as one in the UI.
  - Sources: title, link, type and the most relevant snippet
- **Accounts**: sign up, log in, log out. Passwords are hashed with PBKDF2-SHA256. Every report query is scoped to the logged-in user. All forms carry a CSRF token.
- **Reports**: saved in SQLite, with history, reopen, delete and Markdown export.
- **Dashboard**: report and source counts, recent reports, a source-mix bar chart drawn as inline SVG on the server, and example questions.
- **UI**: one CSS file, light and dark themes, responsive, no external assets.

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py          # http://127.0.0.1:5007
```

On first start the app creates a demo account, `demo@example.com` / `demo1234`, with two reports built from the offline corpus.

Settings (environment variables):

| Variable              | Default              | Purpose                                                       |
| --------------------- | -------------------- | ------------------------------------------------------------- |
| `RESEARCH_SECRET_KEY` | `dev-only-change-me` | Session signing key. Set a real one anywhere but your laptop. |
| `RESEARCH_DB`         | `research.db`        | SQLite file path                                              |
| `PORT`                | `5007`               | Dev server port                                               |

## Tests

```bash
.venv/bin/python -m pytest -q
```

The tests never touch the network: source tests feed canned Wikipedia JSON and arXiv XML through an injected fetch function, and app tests use a fetch that always fails, which also exercises the unavailable-source path.

## Example

Question: _How does retrieval-augmented generation reduce hallucination in large language models?_

With only the offline corpus, the key findings come from the retrieval-augmented generation note, including "Grounding answers in retrieved text reduces hallucination and lets the system cite its sources. [1]", and from the large language model note ("Large language models can summarise, translate, answer questions and write code. [2]"). Each source appears under Sources with its most relevant snippet. The demo account includes this report.

## Architecture

```
app.py      Flask routes, auth, CSRF, dashboard chart, demo seeding
sources.py  Wikipedia, arXiv and corpus fetchers; gather() with graceful failure
engine.py   Sentence splitting, scoring, selection, agree/conflict heuristics, Markdown
store.py    SQLite users and reports, all report queries scoped by user_id
data/corpus.json   Offline reference notes
templates/, static/   Jinja templates, one stylesheet, one small script
deploy/     docker-compose (127.0.0.1:5005 -> 5007), Caddy snippet, smoke test
```

`engine.py` has no network or Flask imports, so it can be tested and reused on its own.

## Deploy

See [deploy/README.md](deploy/README.md). The container runs gunicorn on port 5007, Compose publishes it on `127.0.0.1:5005`, and Caddy terminates HTTPS in front. `/healthz` returns `{"status": "ok"}`.

## Limitations

- Extractive only. The summary is stitched-together source sentences, not a written answer, and can read choppy.
- Relevance is keyword-based. Synonyms and paraphrases are missed; a question worded differently from the sources may return weak findings.
- The agree and conflict sections are heuristics. They catch differing numbers and opposite stance words between related sentences, which produces false positives (two correct facts about different years) and misses real disagreements phrased neutrally.
- Wikipedia summaries and arXiv abstracts are short, so live sources contribute only a few sentences each.
- The offline corpus is 11 short notes written for this demo. It is a fallback, not an authority; its notes link to the Wikipedia article on each topic for further reading.
- Research requests run synchronously, so a slow source can hold a request for up to about 6 seconds per call.
- No rate limiting, email verification or password reset.
