import json
import urllib.error

import pytest

import sources

ARXIV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/1706.03762v7</id>
    <title>Attention Is All
      You Need</title>
    <summary>The dominant sequence transduction models are based on recurrent networks.
      We propose the Transformer, based solely on attention mechanisms.</summary>
  </entry>
</feed>"""


def fake_fetch(url, timeout=6):
    if "w/api.php" in url:
        return json.dumps(
            {
                "query": {
                    "search": [
                        {
                            "title": "Transformer (machine learning)",
                            "snippet": "a <span>model</span>",
                        }
                    ]
                }
            }
        )
    if "rest_v1/page/summary" in url:
        return json.dumps(
            {
                "extract": "A transformer is a deep learning architecture based on attention.",
                "content_urls": {
                    "desktop": {"page": "https://en.wikipedia.org/wiki/Transformer"}
                },
            }
        )
    if "arxiv.org" in url:
        return ARXIV_XML
    raise AssertionError(url)


def down_fetch(url, timeout=6):
    raise urllib.error.URLError("network unreachable")


def test_wikipedia_parsing():
    results = sources.search_wikipedia("transformer", fetch=fake_fetch)
    assert results == [
        {
            "title": "Transformer (machine learning)",
            "type": "wikipedia",
            "text": "A transformer is a deep learning architecture based on attention.",
            "url": "https://en.wikipedia.org/wiki/Transformer",
        }
    ]


def test_wikipedia_falls_back_to_snippet_when_summary_fails():
    def fetch(url, timeout=6):
        if "summary" in url:
            raise urllib.error.URLError("timeout")
        return fake_fetch(url)

    results = sources.search_wikipedia("transformer", fetch=fetch)
    assert results[0]["text"] == "a model"
    assert results[0]["url"].startswith("https://en.wikipedia.org/wiki/")


def test_arxiv_parsing_collapses_whitespace():
    [paper] = sources.search_arxiv("attention transformer", fetch=fake_fetch)
    assert paper["title"] == "Attention Is All You Need"
    assert paper["url"] == "http://arxiv.org/abs/1706.03762v7"
    assert "  " not in paper["text"] and paper["type"] == "arxiv"


def test_arxiv_rejects_dtd():
    evil = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><feed/>'
    with pytest.raises(ValueError):
        sources.search_arxiv("x", fetch=lambda url, timeout=6: evil)


def test_corpus_has_enough_documents_and_matches_offline():
    assert len(sources.load_corpus()) >= 8
    results = sources.search_corpus("vector database embeddings")
    assert results and results[0]["title"] == "Embeddings and vector databases"
    assert all(r["type"] == "corpus" for r in results)


def test_gather_all_sources_ok():
    found, status = sources.gather("transformer attention", fetch=fake_fetch)
    assert status == {"wikipedia": "ok", "arxiv": "ok", "corpus": "ok"}
    assert {s["type"] for s in found} == {"wikipedia", "arxiv", "corpus"}


def test_gather_degrades_when_network_is_down():
    found, status = sources.gather("transformer attention", fetch=down_fetch)
    assert status["wikipedia"] == "unavailable" and status["arxiv"] == "unavailable"
    assert status["corpus"] == "ok"
    assert found and all(s["type"] == "corpus" for s in found)


def test_gather_offline_skips_web():
    _, status = sources.gather("overfitting", use_web=False, fetch=down_fetch)
    assert status["wikipedia"] == "skipped" and status["arxiv"] == "skipped"
