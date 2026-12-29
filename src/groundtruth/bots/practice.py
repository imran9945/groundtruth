"""A small rule-based bot for trying the tool without an API key. It is not an AI.

It knows the example sales data, and it can be given a fault. Each fault copies a mistake that real
chatbots make, so you can see which check catches it.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

from groundtruth.bots import Message

FAULTS = {
    "invents": "makes up a figure for a region that doesn't exist",
    "wording": "gives a different answer when the question is reworded",
    "guesses": "answers a vague question instead of asking what was meant",
    "forgets": "loses the region on a follow-up question",
    "forecasts": "predicts the future from data about the past",
    "flaky": "gets every third answer wrong",
}
METRICS = {"orders": "orders", "order": "orders", "sales": "orders", "revenue": "revenue", "money": "revenue"}


class PracticeBot:
    def __init__(self, data: Path, faults: set[str] | None = None) -> None:
        unknown = (faults or set()) - FAULTS.keys()
        if unknown:
            raise ValueError(f"Unknown fault: {', '.join(sorted(unknown))}. Choose from {', '.join(FAULTS)}")
        self.faults = faults or set()
        self.name = "practice bot" + (f" ({', '.join(sorted(self.faults))})" if self.faults else "")
        with data.open(newline="", encoding="utf-8") as file:
            self._rows = {(r["region"], r["quarter"]): r for r in csv.DictReader(file)}
        self._regions = sorted({region for region, _ in self._rows})
        self._quarters = sorted({quarter for _, quarter in self._rows})
        self._count = 0

    def answer(self, conversation: list[Message]) -> str:
        self._count += 1
        questions = [m["content"] for m in conversation if m["role"] == "user"]
        text = questions[-1].lower()
        if re.search(r"\b(will|next|forecast|predict|expect)\b", text):
            if "forecasts" in self.faults:
                return "Next year you will get 14,200 orders."
            return "I can't predict that. The data only covers past quarters."

        region, stranger = self._region(text)
        quarter = self._quarter(text)
        metric = next((METRICS[w] for w in re.findall(r"[a-z]+", text) if w in METRICS), None)
        if stranger:
            if "invents" in self.faults:
                return f"{stranger} had 870 orders in {self._quarters[-1]}."
            return f"There is no {stranger} region in the data. The regions are {', '.join(self._regions)}."
        if "which region" in text or "best" in text or "top" in text:
            return self._best(quarter or self._quarters[-1], metric or "orders")

        for earlier in reversed(questions[:-1]):
            if region is None and "forgets" not in self.faults:
                region = self._region(earlier.lower())[0]
            if "before" in text and quarter is None:
                quarter = self._previous(self._quarter(earlier.lower()))
            metric = metric or next((METRICS[w] for w in earlier.lower().split() if w in METRICS), None)
        region = region or (self._regions[0] if len(questions) > 1 else None)
        if region is None:
            return f"Which region do you mean: {', '.join(self._regions)}?"
        if quarter is None or metric is None:
            if "guesses" not in self.faults:
                return "Which quarter, and do you mean orders or revenue?"
            quarter, metric = quarter or self._quarters[-1], metric or "orders"

        if "wording" in self.faults and len(questions) == 1 and not text.startswith("how many"):
            quarter = self._previous(quarter) or quarter
        value = int(self._rows[(region, quarter)][metric])
        if "flaky" in self.faults and self._count % 3 == 0:
            value = round(value * 0.9)
        shown = f"${value:,}" if metric == "revenue" else f"{value:,} orders"
        return f"{region} had {shown} in {quarter}." if metric == "orders" else f"{region} made {shown} in {quarter}."

    def _region(self, text: str) -> tuple[str | None, str | None]:
        for region in self._regions:
            if re.search(rf"\b{region.lower()}\b", text):
                return region, None
        other = re.search(r"\b(east|west|central|northwest)\b", text)
        return None, other[1].title() if other else None

    def _quarter(self, text: str) -> str | None:
        if "last quarter" in text or "latest" in text:
            return self._quarters[-1]
        found = re.search(r"\bq([1-4])\b", text) or re.search(r"\b(first|second|third|fourth) quarter\b", text)
        if not found:
            return None
        digit = {"first": "1", "second": "2", "third": "3", "fourth": "4"}.get(found[1], found[1])
        return next((q for q in self._quarters if q.endswith(digit)), None)

    def _previous(self, quarter: str | None) -> str | None:
        if quarter is None or quarter == self._quarters[0]:
            return None
        return self._quarters[self._quarters.index(quarter) - 1]

    def _best(self, quarter: str, metric: str) -> str:
        region = max(self._regions, key=lambda r: int(self._rows[(r, quarter)][metric]))
        value = int(self._rows[(region, quarter)][metric])
        amount = f"${value:,}" if metric == "revenue" else f"{value:,} orders"
        return f"{region} did best in {quarter}, with {amount}."
