"""Finds the figures in a sentence, and leaves out the numbers that are really labels.

"North had 1,180 orders in Q3 2025, up 6%" states two figures: 1180 and 6%. The 3 in Q3 and the
year 2025 name a period. Treating them as figures would make every answer look invented.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

SCALES = {
    "k": 1e3,
    "thousand": 1e3,
    "m": 1e6,
    "mn": 1e6,
    "million": 1e6,
    "b": 1e9,
    "bn": 1e9,
    "billion": 1e9,
}

LABELS = re.compile(
    r"""
      \b\d{4}-\d{2}-\d{2}\b                       # 2025-09-30
    | \b\d{4}[-\s]?Q[1-4]\b                       # 2025-Q3
    | \bQ[1-4](?:[\s,-]*(?:of\s+)?(?:19|20)\d{2})?\b   # Q3, Q3 2025
    | \b(?:in|for|since|during|of|by|from|until|year|FY)\s*(?:19|20)\d{2}\b
    | \b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(?:\d{1,2}(?:st|nd|rd|th)?,?\s+)?(?:19|20)\d{2}\b
    | \b\d+(?:st|nd|rd|th)\b                      # 2nd quarter
    | ^\s*\d+[.)]\s                               # numbered list
    """,
    re.VERBOSE | re.IGNORECASE | re.MULTILINE,
)

FIGURE = re.compile(
    r"""
    (?<![\w.,])
    (?P<open>\()?                                  # accountants write negatives as (120)
    (?P<sign>[-\u2212])?
    [$\u00a3\u20ac]?\s?
    (?P<sign2>[-\u2212])?
    (?P<number>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)
    (?:\s?(?P<scale>thousand|million|billion|mn|bn|k|m|b)\b)?
    (?P<percent>\s?%|\s?per\s?cent\b|\s?percent\b)?
    (?P<close>\))?
    (?![\d])
    """,
    re.VERBOSE | re.IGNORECASE,
)


@dataclass(frozen=True)
class Figure:
    value: float
    percent: bool
    text: str
    start: int
    end: int
    #: Half of the last written digit. "1.2k" could be anything from 1150 to 1250.
    slack: float = 0.0

    def matches(self, expected: float, tolerance: float = 0.0) -> bool:
        """True when this figure states `expected`, allowing for how it was rounded when written."""
        allowed = max(self.slack, tolerance * abs(expected), 1e-9 * max(1.0, abs(expected)))
        return abs(self.value - expected) <= allowed


def find_figures(text: str) -> list[Figure]:
    blanked = LABELS.sub(lambda m: "\x00" * len(m.group()), text)
    figures = []
    for match in FIGURE.finditer(blanked):
        digits = match["number"].replace(",", "")
        scale = SCALES[match["scale"].lower()] if match["scale"] else 1.0
        negative = bool(match["sign"] or match["sign2"] or (match["open"] and match["close"]))
        decimals = len(digits.partition(".")[2])
        # A plain whole number is exact. A decimal or scaled one was rounded to its last digit.
        slack = 0.5 * 10**-decimals * scale if decimals or scale > 1 else 0.0
        start = match.start("number")
        end = max(match.end("number"), match.end("scale"), match.end("percent"))
        figures.append(
            Figure(
                value=(-1 if negative else 1) * float(digits) * scale,
                percent=bool(match["percent"]),
                text=text[start:end],
                start=start,
                end=end,
                slack=slack * (1 + 1e-9),
            )
        )
    return figures
