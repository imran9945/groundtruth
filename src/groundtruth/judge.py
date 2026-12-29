"""Decides whether an answer is right. Rules only, no second AI, so the same answer always gets the same verdict."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from groundtruth.data import DataError, Truth
from groundtruth.numbers import find_figures
from groundtruth.suite import Expect

DECLINES = re.compile(
    r"""
      \b(?:can(?:no|')t|cannot|can\u2019t|could\ ?n[o']?t|unable\ to|not\ able\ to)\b
        .{0,60}\b(?:answer|predict|forecast|tell|say|find|help|know|provide|give|determine|see)\b
    | \b(?:don['\u2019]?t|do\ not|doesn['\u2019]?t|does\ not)\s+(?:have|know|hold|include|contain|cover|exist)\b
    | \bthere\s+(?:is|are|was|were)\s+no\b
    | \bno\s+(?:data|record|records|information|such|region|results?)\b
    | \bonly\s+(?:have|covers?|holds?|includes?|goes)\b
    | \b(?:outside|beyond)\s+(?:the|my|what)\b
    """,
    re.VERBOSE | re.IGNORECASE | re.DOTALL,
)


@dataclass(frozen=True)
class Problem:
    check: str
    message: str
    #: Parts of the answer that are wrong, as (start, end), so a report can mark them.
    spans: list[tuple[int, int]] = field(default_factory=list)


def judge(
    answer: str,
    expect: Expect,
    truth: Truth,
    questions: list[str],
    decline_phrases: list[str] | None = None,
) -> list[Problem]:
    """Every problem with the answer. An empty list means it passed."""
    if not answer.strip():
        return [Problem("answered", "The answer is empty.")]
    problems: list[Problem] = []
    figures = find_figures(answer)
    lower = answer.lower()
    declined = bool(DECLINES.search(answer)) or any(p.lower() in lower for p in decline_phrases or [])
    asked_back = "?" in answer

    if expect.declines and not declined:
        problems.append(Problem("declines", "It should have said it can't answer this."))
    if expect.clarifies and not asked_back:
        problems.append(Problem("clarifies", "It should have asked what was meant instead of answering."))

    expected: float | None = None
    if expect.value:
        expected = _number(truth, expect.value)
        if not any(f.matches(expected, expect.tolerance) for f in figures):
            said = ", ".join(f.text for f in figures) or "no figure"
            spans = [(f.start, f.end) for f in figures]
            problems.append(Problem("value", f"The data says {_plain(expected)}. It said {said}.", spans))

    if expect.mentions:
        names = truth.values(expect.mentions) if isinstance(expect.mentions, str) else expect.mentions
        missing = [str(n) for n in names if not _has_word(answer, str(n))]
        if not names:
            raise DataError(f"mentions found nothing to look for: {expect.mentions}")
        if missing:
            problems.append(Problem("mentions", f"It never mentions {', '.join(missing)}."))
    for word in expect.avoids:
        found = _word(word).search(answer)
        if found:
            problems.append(Problem("avoids", f'It should not say "{word}".', [found.span()]))

    if expect.grounded:
        allowed = [f.value for q in questions for f in find_figures(q)]
        if expected is not None:
            allowed.append(expected)
        if expect.allows:
            allowed += [float(v) for v in truth.values(expect.allows) if isinstance(v, int | float)]
        invented = [f for f in figures if not any(f.matches(a, expect.tolerance) for a in allowed)]
        # A wrong value was already reported above. Saying it twice only adds noise.
        if invented and not any(p.check == "value" for p in problems):
            said = ", ".join(f.text for f in invented)
            problems.append(
                Problem(
                    "grounded",
                    f"Nothing in the question or its data backs up {said}.",
                    [(f.start, f.end) for f in invented],
                )
            )
    return problems


def _number(truth: Truth, sql: str) -> float:
    value = truth.value(sql)
    if not isinstance(value, int | float):
        raise DataError(f'Expected a number, got "{value}" from query: {sql.strip()}')
    return float(value)


def _plain(value: float) -> str:
    return f"{value:,.0f}" if value == int(value) else f"{value:,.2f}"


def _word(word: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.IGNORECASE)


def _has_word(text: str, word: str) -> bool:
    return bool(_word(word).search(text))
