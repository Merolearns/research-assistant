"""Source gathering: Wikipedia, arXiv and a bundled offline corpus.

Every fetcher takes a `fetch` callable so tests can swap out the network.
A failing source is reported as unavailable; the others still run."""

import json
import math
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from engine import _terms as terms
from engine import tokenize

TIMEOUT = 6
USER_AGENT = "ResearchAssistant/1.0 (portfolio demo; stdlib urllib)"
CORPUS_PATH = Path(__file__).parent / "data" / "corpus.json"
ATOM = "{http://www.w3.org/2005/Atom}"


def fetch_url(url, timeout=TIMEOUT):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def search_wikipedia(question, fetch=fetch_url, limit=3):
    params = urllib.parse.urlencode(
        {
            "action": "query",
            "list": "search",
            "srsearch": question,
            "srlimit": limit,
            "format": "json",
        }
    )
    data = json.loads(fetch(f"https://en.wikipedia.org/w/api.php?{params}"))
    results = []
    for hit in data.get("query", {}).get("search", []):
        title = hit["title"]
        slug = urllib.parse.quote(title.replace(" ", "_"), safe="")
        try:
            summary = json.loads(
                fetch(f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}")
            )
            text = summary.get("extract", "")
            url = summary.get("content_urls", {}).get("desktop", {}).get("page", "")
        except Exception:
            # Fall back to the search snippet, stripped of its highlight markup.
            text = re.sub(r"<[^>]+>", "", hit.get("snippet", ""))
            url = ""
        if text:
            results.append(
                {
                    "title": title,
                    "type": "wikipedia",
                    "text": text,
                    "url": url or f"https://en.wikipedia.org/wiki/{slug}",
                }
            )
    return results


def search_arxiv(question, fetch=fetch_url, limit=3):
    terms = tokenize(question)[:6] or [question]
    query = " AND ".join(f"all:{t}" for t in terms)
    params = urllib.parse.urlencode(
        {"search_query": query, "start": 0, "max_results": limit}
    )
    body = fetch(f"https://export.arxiv.org/api/query?{params}")
    # arXiv Atom never carries a DTD; refusing one blocks entity-expansion tricks
    # without pulling in defusedxml.
    if "<!DOCTYPE" in body or "<!ENTITY" in body:
        raise ValueError("unexpected DTD in arXiv response")
    root = ET.fromstring(body)
    results = []
    for entry in root.findall(f"{ATOM}entry"):
        title = " ".join((entry.findtext(f"{ATOM}title") or "").split())
        abstract = " ".join((entry.findtext(f"{ATOM}summary") or "").split())
        url = (entry.findtext(f"{ATOM}id") or "").strip()
        if title and abstract:
            results.append(
                {"title": title, "url": url, "type": "arxiv", "text": abstract}
            )
    return results


def load_corpus():
    return json.loads(CORPUS_PATH.read_text(encoding="utf-8"))


def search_corpus(question, limit=3):
    # IDF-weighted distinct question terms, title matches counted double, so a
    # rare term like "overfitting" beats common ones like "learning".
    q = terms(question)
    docs = load_corpus()
    doc_terms = [terms(d["title"] + " " + d["text"]) for d in docs]
    idf = {
        t: math.log(1 + len(docs) / (1 + sum(t in dt for dt in doc_terms))) for t in q
    }
    scored = []
    for doc, dt in zip(docs, doc_terms):
        title = terms(doc["title"])
        hits = sum(idf[t] * (3 if t in title else 1) for t in q & dt)
        if hits:
            scored.append((hits, doc))
    scored.sort(key=lambda pair: -pair[0])
    return [{**doc, "type": "corpus"} for _, doc in scored[:limit]]


def gather(question, use_web=True, fetch=fetch_url):
    """Return (sources, status). status maps source name to
    'ok', 'no results', 'unavailable' or 'skipped'."""
    sources, status = [], {}
    fetchers = [
        ("wikipedia", lambda: search_wikipedia(question, fetch)),
        ("arxiv", lambda: search_arxiv(question, fetch)),
    ]
    for name, run in fetchers:
        if not use_web:
            status[name] = "skipped"
            continue
        try:
            found = run()
        except Exception:
            status[name] = "unavailable"
            continue
        sources += found
        status[name] = "ok" if found else "no results"
    found = search_corpus(question)
    sources += found
    status["corpus"] = "ok" if found else "no results"
    return sources, status
