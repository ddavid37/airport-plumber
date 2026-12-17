"""Output guardrail: every number in an answer should trace to a tool result.

Deterministic check, run after the LLM answers. It cannot prove an answer is
right, but it flags figures the model may have computed or invented.
"""

from __future__ import annotations

import re

# Thousands may be grouped with commas or (narrow) spaces: 21,021,153 / 194 552.
NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:[,\u00a0\u202f\u2009 ]\d{3})+|\d+)(\.\d+)?\s*(million|M|k|K)?(?![\w])")
MULTIPLIER = {"million": 1e6, "M": 1e6, "k": 1e3, "K": 1e3}


def numbers(text: str) -> list[tuple[str, float, int]]:
    """(as written, value, decimals) for each number in the text."""
    out = []
    for m in NUMBER.finditer(text):
        whole, frac, suffix = m.group(1), m.group(2) or "", m.group(3)
        value = float(re.sub(r"[,\u00a0\u202f\u2009 ]", "", whole) + frac) * MULTIPLIER.get(suffix or "", 1)
        decimals = len(frac) - 1 if frac else 0
        out.append((m.group(0).strip(), value, decimals))
    return out


def checked_numbers(answer: str) -> int:
    """How many numbers in `answer` the check below compares against the evidence."""
    return sum(1 for _, v, d in numbers(answer) if not (v <= 31 and d == 0) and not (1990 <= v <= 2060 and d == 0))


def unverified_numbers(answer: str, evidence: list[str]) -> list[str]:
    """Numbers in `answer` that do not match (up to rounding) any number in `evidence`."""
    known = [v for text in evidence for _, v, _ in numbers(text)]
    flagged = []
    for written, value, decimals in numbers(answer):
        if value <= 31 and decimals == 0:
            continue  # small counts, list numbers, days, lead times: too ambiguous to check
        if 1990 <= value <= 2060 and decimals == 0:
            continue  # years
        scale = 10 ** -decimals
        has_suffix = written[-1:] in "MKk" or written.endswith("million")
        tol = 0.05 * value if has_suffix else 0.5 * scale + 1e-9
        if not any(abs(value - k) <= tol for k in known):
            flagged.append(written)
    return list(dict.fromkeys(flagged))
