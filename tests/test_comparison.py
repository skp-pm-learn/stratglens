from app.comparison import parse_report

SAMPLE = """# StratGlens Report

## Executive summary
- Acme leads on analytics.

## Capability overlaps
- Both match SQL analytics (https://acme.com/sql).
- Dashboards overlap (https://globex.com/dash).

## Whitespace & opportunities
- No offline-first mobile sync across the set.

## Market position
Acme is positioned as an enterprise warehouse (https://acme.com/about).
Globex targets SMB fitness (https://globex.com).

## News signals & roadmap impact
- Acme raised Series C (https://news.example/acme) - expect enterprise push.
"""


def test_parse_report_classifies_sections():
    parsed = parse_report(SAMPLE)
    by_type = {}
    for f in parsed.findings:
        by_type.setdefault(f["type"], []).append(f)

    assert len(by_type.get("overlap", [])) == 2
    assert len(by_type.get("whitespace", [])) == 1
    assert len(by_type.get("position", [])) == 2
    assert len(parsed.news) == 1

    # evidence URLs captured
    overlap_urls = {u for f in by_type["overlap"] for u in f["evidence"]}
    assert "https://acme.com/sql" in overlap_urls
    assert parsed.news[0]["url"] == "https://news.example/acme"

    # distinct sources across the whole report
    assert len(parsed.sources) == 5


def test_parse_report_empty():
    parsed = parse_report("")
    assert parsed.findings == [] and parsed.news == [] and parsed.sources == []
