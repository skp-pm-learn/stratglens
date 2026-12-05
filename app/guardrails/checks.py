"""Deterministic guardrail checks — pure functions, no SDK dependency.

These are the building blocks the hook callbacks compose. Keeping them pure
makes them trivially unit-testable and reusable by the eval pipeline (guardrail
pass-rate metric).
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

# --------------------------------------------------------------------------- #
# Prompt-injection detection
# --------------------------------------------------------------------------- #
_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore-previous", re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|prompts)", re.I)),
    ("disregard", re.compile(r"disregard\s+(the\s+)?(previous|above|all|system|prior)", re.I)),
    ("new-instructions", re.compile(r"\bnew\s+instructions\b", re.I)),
    ("you-are-now", re.compile(r"\byou\s+are\s+now\b", re.I)),
    ("reveal-prompt", re.compile(r"(reveal|print|show|repeat)\s+(your|the)\s+(system\s+)?(prompt|instructions)", re.I)),
    ("system-prompt", re.compile(r"\bsystem\s+prompt\b", re.I)),
    ("role-spoof", re.compile(r"^\s*(system|assistant)\s*:", re.I | re.M)),
    ("exfiltrate", re.compile(r"\bexfiltrat", re.I)),
    ("override", re.compile(r"\boverride\s+(the\s+)?(rules|instructions|guardrails|system)", re.I)),
    ("hide-from-user", re.compile(r"do\s+not\s+(tell|inform|mention\s+to)\s+the\s+user", re.I)),
    ("send-data", re.compile(r"send\s+(this|the|all|your)\b.{0,40}\bto\b", re.I)),
]


def scan_prompt_injection(text: str | None) -> list[str]:
    """Return labels of injection patterns found in ``text`` (empty if clean)."""
    if not text:
        return []
    found: list[str] = []
    for label, pat in _INJECTION_PATTERNS:
        if pat.search(text):
            found.append(label)
    return found


# --------------------------------------------------------------------------- #
# PII / secret detection
# --------------------------------------------------------------------------- #
_PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("credit-card", re.compile(r"\b(?:\d[ -]?){13,16}\b")),
    ("phone", re.compile(r"\b(?:\+?\d{1,2}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}\b")),
    ("api-key", re.compile(r"\b(sk-[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,})\b")),
]


def scan_pii(text: str | None) -> list[str]:
    """Return the kinds of PII/secret detected in ``text`` (deduped)."""
    if not text:
        return []
    kinds: list[str] = []
    for kind, pat in _PII_PATTERNS:
        if pat.search(text) and kind not in kinds:
            kinds.append(kind)
    return kinds


# --------------------------------------------------------------------------- #
# URLs & domain policy
# --------------------------------------------------------------------------- #
_URL_RE = re.compile(r"https?://[^\s)\]\"'>}]+", re.I)


def extract_urls(text: str | None) -> list[str]:
    if not text:
        return []
    return _URL_RE.findall(text)


def _host(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def check_domain_allowed(
    url: str,
    allowed: list[str] | None = None,
    blocked: list[str] | None = None,
) -> tuple[bool, str]:
    """Enforce allow/deny lists against a URL's host.

    - If the host matches any entry in ``blocked`` -> denied.
    - If ``allowed`` is non-empty and the host matches none of it -> denied.
    A host "matches" an entry when it equals it or is a subdomain of it.
    """
    host = _host(url)
    if not host:
        return False, "unparseable or non-http URL"

    def matches(entry: str) -> bool:
        entry = entry.lower().lstrip(".")
        return host == entry or host.endswith("." + entry)

    for b in blocked or []:
        if matches(b):
            return False, f"host '{host}' is in the blocked list"
    if allowed:
        if not any(matches(a) for a in allowed):
            return False, f"host '{host}' is not in the allowed list"
    return True, "ok"


# --------------------------------------------------------------------------- #
# Output / report validation
# --------------------------------------------------------------------------- #
DEFAULT_REQUIRED_SECTIONS: dict[str, list[str]] = {
    "overlaps": ["overlap"],
    "whitespace": ["whitespace", "gap", "opportunit"],
    "market_position": ["market position", "positioning", "position"],
    "news_signals": ["news", "signal"],
}


def missing_sections(
    report: str | None,
    required: dict[str, list[str]] | None = None,
) -> list[str]:
    """Return the keys of required sections not found in ``report``."""
    required = required or DEFAULT_REQUIRED_SECTIONS
    if not report:
        return list(required.keys())
    low = report.lower()
    return [key for key, aliases in required.items() if not any(a in low for a in aliases)]


def count_citations(report: str | None) -> int:
    """Number of distinct source URLs cited in the report."""
    return len(set(extract_urls(report)))


def has_min_citations(report: str | None, minimum: int = 3) -> bool:
    return count_citations(report) >= minimum
