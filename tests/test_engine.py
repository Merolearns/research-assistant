import engine

SOURCES = [
    {
        "title": "A",
        "url": "https://a.example",
        "type": "wikipedia",
        "text": "The transformer architecture was introduced in 2017 by researchers at Google. "
        "It relies on self-attention instead of recurrence. Cats are popular household pets.",
    },
    {
        "title": "B",
        "url": "https://b.example",
        "type": "arxiv",
        "text": "The transformer architecture was first described in 2018 according to this summary. "
        "Self-attention lets every token attend to every other token in the sequence.",
    },
    {
        "title": "C",
        "url": "javascript:alert(1)",
        "type": "corpus",
        "text": "Gardening requires patience and good soil in the spring months.",
    },
]


def test_split_sentences_drops_fragments():
    text = "First real sentence is here now. Short one. Second real sentence follows right here."
    assert engine.split_sentences(text) == [
        "First real sentence is here now.",
        "Second real sentence follows right here.",
    ]


def test_ranking_prefers_relevant_sentences():
    ranked = engine.rank_sentences(
        "When was the transformer architecture introduced?", SOURCES
    )
    assert "transformer" in ranked[0]["text"].lower()
    off_topic = [c for c in ranked if "Gardening" in c["text"]][0]
    assert off_topic["score"] == 0


def test_report_findings_have_valid_citations():
    report = engine.synthesize("transformer self-attention", SOURCES)
    assert report["findings"]
    for f in report["findings"]:
        assert 1 <= f["cite"] <= len(SOURCES)
        assert f["text"] in SOURCES[f["cite"] - 1]["text"]
    assert [s["n"] for s in report["sources"]] == [1, 2, 3]
    assert "[1]" in report["summary"] or "[2]" in report["summary"]


def test_numeric_disagreement_is_flagged():
    report = engine.synthesize(
        "When was the transformer architecture introduced?", SOURCES
    )
    kinds = [c["kind"] for c in report["conflicts"]]
    assert "numbers differ" in kinds
    assert report["conflicts"][0]["cites"] == [1, 2]


def test_stance_difference_is_flagged():
    sources = [
        {
            "title": "X",
            "type": "corpus",
            "text": "Deep learning models generally need large labelled datasets for training.",
        },
        {
            "title": "Y",
            "type": "corpus",
            "text": "With transfer learning, deep learning models do not need large labelled datasets for training.",
        },
    ]
    report = engine.synthesize(
        "Do deep learning models need large labelled datasets?", sources
    )
    assert any(c["kind"] == "stance differs" for c in report["conflicts"])


def test_agreement_detected_between_sources():
    sources = [
        {
            "title": "X",
            "type": "corpus",
            "text": "Dropout randomly disables neural units during training to reduce overfitting.",
        },
        {
            "title": "Y",
            "type": "corpus",
            "text": "Randomly disabling neural units during training, known as dropout, reduces overfitting.",
        },
    ]
    report = engine.synthesize("What is dropout?", sources)
    assert report["agree"] and report["agree"][0]["cites"] == [1, 2]
    assert not report["conflicts"]


def test_unsafe_urls_are_dropped():
    report = engine.synthesize("transformer", SOURCES)
    assert report["sources"][2]["url"] == ""
    assert report["sources"][0]["url"] == "https://a.example"


def test_no_sources_gives_honest_summary():
    report = engine.synthesize("anything at all", [])
    assert report["findings"] == [] and report["sources"] == []
    assert "None of the gathered sources" in report["summary"]


def test_markdown_export_contains_all_sections():
    md = engine.to_markdown(
        engine.synthesize("transformer self-attention", SOURCES), "2026-01-01"
    )
    for heading in (
        "## Summary",
        "## Key findings",
        "## Where sources agree",
        "## Where sources conflict or differ (heuristic)",
        "## Sources",
    ):
        assert heading in md
    assert "1. A (wikipedia) https://a.example" in md
