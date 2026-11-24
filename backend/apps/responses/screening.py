"""Deterministic privacy screening for free text (M3.10). An aid to human moderators only.

It looks for things that commonly identify people: email addresses, phone numbers,
ID-like numbers, links, social-media handles, self-identification phrases in English,
Filipino and Cebuano, titles followed by a name, and contextual details (positions,
sections, rooms, "the only ..."). It cannot recognize every name or every identifying
context, and a clean result does **not** mean the text is anonymous. Every public text
still needs a moderator's explicit approval (D-026).

Results hold finding codes, severities and character spans. Matched text is never stored
or logged: callers persist codes only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

HIGH = "HIGH"  # a direct identifier: approval is refused while one remains
MEDIUM = "MEDIUM"  # likely identifying: the moderator must acknowledge it
LOW = "LOW"  # contextual detail that may identify someone in a small group

_FLAGS = re.IGNORECASE | re.UNICODE
_RULES: list[tuple[str, str, re.Pattern]] = [
    ("EMAIL", HIGH, re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", _FLAGS)),
    (
        "URL",
        HIGH,
        re.compile(r"\b(https?://|www\.)\S+|\b[\w-]+\.(com|ph|net|org|io|me)\b\S*", _FLAGS),
    ),
    (
        "PHONE",
        HIGH,
        re.compile(r"(\+?63[\s-]?|\b0)9\d{2}[\s-]?\d{3}[\s-]?\d{4}\b|\b\d{3}[\s-]\d{4}\b", _FLAGS),
    ),
    (
        "ID_NUMBER",
        HIGH,
        re.compile(r"\b\d{2,4}-\d{3,7}\b|\bid\s*(no\.?|number|#)?\s*:?\s*\d{3,}", _FLAGS),
    ),
    ("LONG_NUMBER", HIGH, re.compile(r"\b\d{6,}\b")),
    ("SOCIAL_HANDLE", HIGH, re.compile(r"(?<![\w.])@[A-Za-z0-9_.]{3,}")),
    (
        "SELF_IDENTIFICATION",
        MEDIUM,
        re.compile(
            r"\b(my name is|i am called|call me|"
            r"ako si|ang pangalan ko|pangalan ko ay|ako ay si|akong ngalan|ang akong ngalan)\b",
            _FLAGS,
        ),
    ),
    (
        "NAMED_PERSON",
        MEDIUM,
        re.compile(
            # A title in any case, then a capitalized word.
            r"\b(?i:mr|ms|mrs|dr|prof|engr|atty|sir|ma'?am|maam|miss|kuya|ate|si)\.?\s+"
            r"[A-Z][a-z]{2,}",
            re.UNICODE,
        ),
    ),
    (
        "CONTEXTUAL_DETAIL",
        LOW,
        re.compile(
            r"\b(the only|only one|i'?m the|my (roommate|adviser|advisor|classmate|professor|"
            r"instructor|teacher|dean|boyfriend|girlfriend)|president|vice president|"
            r"secretary|treasurer|officer|section [a-z0-9]+|block [a-z0-9]+|room \d+|"
            r"dorm(itory)?|\d(st|nd|rd|th) year|year \d)\b",
            _FLAGS,
        ),
    ),
]


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    start: int
    end: int

    def as_dict(self) -> dict:
        return {"code": self.code, "severity": self.severity, "start": self.start, "end": self.end}


def screen(text: str) -> list[Finding]:
    findings: list[Finding] = []
    for code, severity, pattern in _RULES:
        for match in pattern.finditer(text or ""):
            findings.append(Finding(code, severity, match.start(), match.end()))
    findings.sort(key=lambda f: (f.start, f.code))
    return findings


def finding_codes(text: str) -> list[str]:
    """Distinct finding codes, for storage (never the matched text)."""
    return sorted({f.code for f in screen(text)})


def has_high_risk(text: str) -> bool:
    return any(f.severity == HIGH for f in screen(text))


def needs_acknowledgement(text: str) -> bool:
    return any(f.severity in (MEDIUM, LOW) for f in screen(text))
