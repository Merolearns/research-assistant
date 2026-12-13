"""Extractive synthesis: rank sentences from sources against a question and
assemble a cited report. Pure Python, no network access."""

import math
import re
from collections import Counter

STOPWORDS = set(
    """
a about above after again against all also am an and any are as at be because been before being
below between both but by can could did do does doing down during each few for from further had
has have having he her here hers him his how i if in into is it its itself just me more most my
no nor not of off on once only or other our out over own same she should so some such than that
the their them then there these they this those through to too under until up very was we were
what when where which while who whom why will with would you your yours yourself one two use
used using many much may might also however often within without via based new
always generally usually sometimes
""".split()
)

# Words that suggest a claim leans one way or the other. Crude on purpose.
NEGATIVE = {
    "not",
    "no",
    "never",
    "cannot",
    "unlikely",
    "fails",
    "fail",
    "decrease",
    "decreases",
    "decline",
    "declines",
    "worse",
    "lower",
    "less",
    "limited",
    "without",
    "lack",
    "lacks",
    "difficult",
    "harder",
    "risk",
    "risks",
}
POSITIVE = {
    "improves",
    "improve",
    "improved",
    "increase",
    "increases",
    "effective",
    "better",
    "higher",
    "more",
    "successfully",
    "outperform",
    "outperforms",
    "enables",
    "easier",
    "benefit",
    "benefits",
}

WORD_RE = re.compile(r"[a-z][a-z0-9\-]+")
NUMBER_RE = re.compile(r"\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b|\b\d+(?:\.\d+)?\b")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


def tokenize(text):
    return [
        w for w in WORD_RE.findall(text.lower()) if w not in STOPWORDS and len(w) > 2
    ]


def split_sentences(text):
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    return [s.strip() for s in SENTENCE_RE.split(text) if len(s.split()) >= 5]


def _stem(word):
    # Light suffix folding so "models" matches "model". Not a real stemmer.
    # Trailing "e" is folded too, so "reduce", "reduces" and "reduced" all match.
    for suffix in ("ing", "es", "ed", "e", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def _terms(text):
    return {_stem(w) for w in tokenize(text)}


def rank_sentences(question, sources):
    """Return candidate sentences sorted by relevance to the question.

    Score = sum of IDF weights of question terms present in the sentence,
    lightly normalised by sentence length so long sentences do not win by size.
    """
    candidates = []
    for idx, src in enumerate(sources):
        for pos, sent in enumerate(split_sentences(src.get("text", ""))):
            candidates.append(
                {"source": idx, "pos": pos, "text": sent, "terms": _terms(sent)}
            )
    if not candidates:
        return []

    # Document frequency is counted per source, not per sentence: a term that
    # every source mentions says little about which sentence answers the question.
    doc_freq = Counter()
    for src in sources:
        doc_freq.update(_terms(src.get("text", "")))
    n = len(sources)
    q_terms = _terms(question)

    for c in candidates:
        overlap = q_terms & c["terms"]
        weight = sum(math.log(1 + n / doc_freq[t]) for t in overlap)
        c["score"] = weight / math.sqrt(max(len(c["terms"]), 4)) if overlap else 0.0
        # Small bonus for opening sentences, which usually define the topic.
        if overlap and c["pos"] == 0:
            c["score"] *= 1.15
    candidates.sort(key=lambda c: (-c["score"], c["source"], c["pos"]))
    return candidates


def select_sentences(ranked, limit=6, per_source=3):
    """Pick top sentences while spreading picks across sources."""
    picked, per = [], Counter()
    for c in ranked:
        if c["score"] <= 0 or len(picked) >= limit:
            break
        if per[c["source"]] >= per_source:
            continue
        if any(_jaccard(c["terms"], p["terms"]) > 0.6 for p in picked):
            continue  # near-duplicate
        picked.append(c)
        per[c["source"]] += 1
    return picked


def _jaccard(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def _numbers(text):
    return {n.replace(",", "") for n in NUMBER_RE.findall(text)}


NEGATION = {"not", "no", "never", "cannot"}


def _stance(text):
    """(negated, trend): whether the sentence negates, and its net
    positive-minus-negative trend word count (negations excluded)."""
    words = set(WORD_RE.findall(text.lower()))
    return bool(words & NEGATION), len(words & POSITIVE) - len(
        words & (NEGATIVE - NEGATION)
    )


def compare_sentences(question, picked_and_ranked):
    """Find related sentence pairs from different sources.

    Returns (agree, conflicts). Two sentences are "related" when they share at
    least two question terms (or all of a one-term question), or three other
    content terms. Numeric disagreement, one-sided negation and opposite trend
    words flag a possible conflict. This is a heuristic.
    """
    q_terms = _terms(question)
    min_q = min(2, len(q_terms))
    pool = [c for c in picked_and_ranked if c["score"] > 0][:20]
    agree, conflicts, seen = [], [], set()
    for i, a in enumerate(pool):
        for b in pool[i + 1 :]:
            if a["source"] == b["source"]:
                continue
            common = a["terms"] & b["terms"]
            shared = common - q_terms
            if len(common & q_terms) < min_q and len(shared) < 3:
                continue
            key = tuple(sorted((a["source"], b["source"])))
            if key in seen:
                continue  # pool is sorted by score, so the first pair is the strongest
            # Show readable words, not stems.
            words = set(tokenize(a["text"])) & set(tokenize(b["text"]))
            topic = ", ".join(sorted(words, key=lambda w: (_stem(w) in q_terms, w))[:4])
            cites = [a["source"] + 1, b["source"] + 1]
            na, nb = _numbers(a["text"]), _numbers(b["text"])
            (neg_a, sa), (neg_b, sb) = _stance(a["text"]), _stance(b["text"])
            if na and nb and not (na & nb):
                kind = "numbers differ"
                detail = (
                    f"[{cites[0]}] mentions {', '.join(sorted(na))}; "
                    f"[{cites[1]}] mentions {', '.join(sorted(nb))}"
                )
            elif len(common) >= 4 and neg_a != neg_b:
                kind = "stance differs"
                neg, pos = (cites[0], cites[1]) if neg_a else (cites[1], cites[0])
                detail = f"[{neg}] negates a claim that [{pos}] states"
            elif len(common) >= 4 and sa * sb < 0:
                kind = "stance differs"
                detail = (
                    f"[{cites[0]}] leans {'positive' if sa > 0 else 'negative'}, "
                    f"[{cites[1]}] leans {'positive' if sb > 0 else 'negative'}"
                )
            elif len(words) >= 3:
                seen.add(key)
                agree.append({"topic": topic, "cites": cites})
                continue
            else:
                continue
            seen.add(key)
            conflicts.append(
                {
                    "kind": kind,
                    "detail": detail,
                    "topic": topic,
                    "cites": cites,
                    "a": a["text"],
                    "b": b["text"],
                }
            )
    return agree[:5], conflicts[:5]


def synthesize(question, sources):
    """Build a report dict from a question and a list of source dicts
    ({title, url, type, text})."""
    ranked = rank_sentences(question, sources)
    picked = select_sentences(ranked)
    agree, conflicts = compare_sentences(question, ranked)

    if picked:
        lead = sorted(picked[:3], key=lambda c: (c["source"], c["pos"]))
        summary = " ".join(f"{c['text']} [{c['source'] + 1}]" for c in lead)
    else:
        summary = (
            "None of the gathered sources contained sentences matching the question."
        )

    findings = [{"text": c["text"], "cite": c["source"] + 1} for c in picked]

    best = {}
    for c in ranked:
        if c["score"] > 0 and c["source"] not in best:
            best[c["source"]] = c["text"]
    source_list = []
    for idx, src in enumerate(sources):
        snippet = (
            best.get(idx)
            or (split_sentences(src.get("text", "")) or [src.get("text", "")])[0]
        )
        source_list.append(
            {
                "n": idx + 1,
                "title": src.get("title", "Untitled"),
                # Only web links are rendered as hrefs; anything else is dropped.
                "url": url
                if (url := src.get("url", "")).startswith(("http://", "https://"))
                else "",
                "type": src.get("type", "unknown"),
                "snippet": snippet[:400],
            }
        )

    return {
        "question": question,
        "summary": summary,
        "findings": findings,
        "agree": agree,
        "conflicts": conflicts,
        "sources": source_list,
    }


def to_markdown(report, created_at=None):
    lines = [f"# {report['question']}", ""]
    if created_at:
        lines += [
            f"_Generated {created_at} by Research Assistant (extractive, not generative)._",
            "",
        ]
    lines += ["## Summary", "", report["summary"], "", "## Key findings", ""]
    lines += [f"- {f['text']} [{f['cite']}]" for f in report["findings"]] or [
        "- No findings."
    ]
    lines += ["", "## Where sources agree", ""]
    lines += [
        f"- Sources {' and '.join(f'[{n}]' for n in a['cites'])} both cover: {a['topic']}"
        for a in report["agree"]
    ] or ["- No overlapping claims detected."]
    lines += ["", "## Where sources conflict or differ (heuristic)", ""]
    lines += [
        f"- {c['kind']} on {c['topic']}: {c['detail']}" for c in report["conflicts"]
    ] or ["- No conflicts detected by the heuristic."]
    lines += ["", "## Sources", ""]
    for s in report["sources"]:
        lines.append(f"{s['n']}. {s['title']} ({s['type']}) {s['url']}".rstrip())
        lines.append(f"   > {s['snippet']}")
    return "\n".join(lines) + "\n"
