"""Deterministic redaction of personal data in user questions (FR/EN), applied before any
retrieval, LLM call, cache write or log line.

Covers what people realistically paste into a compliance tool: e-mail addresses, phone numbers,
IBANs (mod-97 checked), French social-security numbers (NIR, by structure: recall over precision),
card numbers (Luhn checked), IPv4 addresses, and names introduced by a title or "my name is /
je m'appelle". Checksums are used only where the pattern alone would hit ordinary numbers.
Known limit: a bare name with no cue ("Dupont asked for erasure") is not detected; an NER layer
(e.g. Presidio) can be added on top.
"""
from __future__ import annotations

import re

_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,4})?\b")
_NIR = re.compile(r"\b([12])[ ]?(\d{2})[ ]?(0[1-9]|1[0-2]|[2-9]\d)[ ]?(\d{2}|2[AB])[ ]?(\d{3})[ ]?(\d{3})(?:[ ]?(\d{2}))?\b")
_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
_PHONE = re.compile(
    r"(?<![\w(])(?:\+\d{1,3}[ .-]?(?:\(0\)[ .-]?)?\d{1,4}(?:[ .-]?\d{2,4}){2,5}"  # international
    r"|0[1-9](?:[ .-]?\d{2}){4})(?![\w)])"  # French national
)
_IPV4 = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
_NAME_WORD = r"[A-ZÀ-Ý][a-zà-ÿ'’-]+"  # capitalised: names must look like names
_NAME = re.compile(
    r"(?:\b(?i:M\.|Mme|Mlle|Monsieur|Madame|Mademoiselle|Mr\.?|Mrs\.?|Ms\.?|Dr\.?)[ ]+"
    r"|\b(?i:je m'appelle|je m’appelle|my name is|I am called)[ ]+)"
    rf"({_NAME_WORD}(?:[ ]+{_NAME_WORD})?)"
)


def _iban_ok(s: str) -> bool:
    s = s.replace(" ", "")
    if not 15 <= len(s) <= 34:
        return False
    digits = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(digits) % 97 == 1


def _luhn_ok(s: str) -> bool:
    digits = [int(c) for c in s if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def redact(text: str) -> tuple[str, list[str]]:
    """Return (redacted_text, sorted list of redacted categories)."""
    found: list[str] = []

    def sub(pattern: re.Pattern, label: str, check=None, group: int = 0) -> None:
        nonlocal text

        def repl(m: re.Match) -> str:
            if check and not check(m):
                return m.group(0)
            found.append(label)
            if group:
                start, end = m.span(group)
                s0 = m.start()
                whole = m.group(0)
                return whole[: start - s0] + f"[{label}]" + whole[end - s0 :]
            return f"[{label}]"

        text = pattern.sub(repl, text)

    # Order matters: structured numbers before the looser phone pattern.
    sub(_EMAIL, "EMAIL")
    sub(_IBAN, "IBAN", lambda m: _iban_ok(m.group(0)))
    # NIR: redacted on structure alone (sex digit, month, department) — a mistyped key must not leak it.
    sub(_NIR, "NIR")
    sub(_CARD, "CARD", lambda m: _luhn_ok(m.group(0)))
    sub(_IPV4, "IP")
    sub(_PHONE, "PHONE")
    sub(_NAME, "NAME", group=1)
    return text, sorted(set(found))
