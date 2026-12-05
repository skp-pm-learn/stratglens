"""Deterministic parsing of the agent's final markdown report into structured
Findings, NewsSignals, and Sources.

The report is prose, so this is a best-effort heuristic: split on markdown
headings, classify each section (overlaps / whitespace / position / news), and
turn its bullet (or paragraph) lines into structured rows, attaching any URLs in
the line as evidence. Pure and unit-tested; the agent run never depends on it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.guardrails.checks import extract_urls

_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*$")
_BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$")


@dataclass
class ParsedReport:
    findings: list[dict] = field(default_factory=list)
    news: list[dict] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)


def _classify(header: str) -> tuple[str | None, bool]:
    """Return (finding_type, is_news) for a section header."""
    h = header.lower()
    is_news = "news" in h or "signal" in h
    if "overlap" in h:
        return "overlap", is_news
    if "whitespace" in h or "opportunit" in h or "gap" in h:
        return "whitespace", is_news
    if "position" in h or "positioning" in h:
        return "position", is_news
    return None, is_news


def _split_sections(markdown: str) -> list[tuple[str, list[str]]]:
    sections: list[tuple[str, list[str]]] = []
    current_header = ""
    current_body: list[str] = []
    for line in markdown.splitlines():
        m = _HEADING_RE.match(line)
        if m:
            if current_header or current_body:
                sections.append((current_header, current_body))
            current_header = m.group(1)
            current_body = []
        else:
            current_body.append(line)
    if current_header or current_body:
        sections.append((current_header, current_body))
    return sections


def _lines(body: list[str], include_paragraphs: bool) -> list[str]:
    out: list[str] = []
    for raw in body:
        bm = _BULLET_RE.match(raw)
        if bm:
            out.append(bm.group(1).strip())
        elif include_paragraphs and raw.strip():
            out.append(raw.strip())
    return out


def _clean(text: str) -> str:
    return text.strip().rstrip(".").strip()


def parse_report(markdown: str | None) -> ParsedReport:
    parsed = ParsedReport()
    if not markdown:
        return parsed
    parsed.sources = sorted(set(extract_urls(markdown)))

    for header, body in _split_sections(markdown):
        ftype, is_news = _classify(header)
        if not (ftype or is_news):
            continue
        # Position sections are often prose paragraphs, not bullets.
        include_paragraphs = ftype == "position" or is_news
        for line in _lines(body, include_paragraphs):
            urls = extract_urls(line)
            statement = _clean(line)
            if not statement:
                continue
            if is_news:
                parsed.news.append(
                    {"headline": statement, "url": urls[0] if urls else None}
                )
            elif ftype:
                parsed.findings.append(
                    {"type": ftype, "statement": statement, "evidence": urls}
                )
    return parsed
