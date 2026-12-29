"""Asks every question, judges every answer, and keeps the whole conversation so it can be judged again later."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from groundtruth.bots import Bot, BotError, Message
from groundtruth.data import Truth
from groundtruth.judge import Problem, judge
from groundtruth.suite import Case, Suite


@dataclass
class Exchange:
    question: str
    answer: str
    problems: list[Problem] = field(default_factory=list)


@dataclass
class Trial:
    case: str
    kind: str
    wording: int
    attempt: int
    exchanges: list[Exchange]
    #: Set when the bot could not be reached. That is not the same as a wrong answer.
    error: str | None = None

    @property
    def passed(self) -> bool:
        return self.error is None and not any(e.problems for e in self.exchanges)


@dataclass
class Outcome:
    """Every trial of one case."""

    case: str
    kind: str
    trials: list[Trial]

    @property
    def passes(self) -> int:
        return sum(t.passed for t in self.trials)

    @property
    def rate(self) -> float:
        return self.passes / len(self.trials)

    @property
    def verdict(self) -> str:
        if self.passes == len(self.trials):
            return "pass"
        if any(t.error for t in self.trials) and not any(t.passed for t in self.trials):
            return "error"
        return "unreliable" if self.passes else "fail"

    @property
    def interval(self) -> tuple[float, float]:
        """95% Wilson interval: the pass rates that fit what was seen. Three out of three is not proof of 100%."""
        n, z = len(self.trials), 1.96
        centre = (self.rate + z * z / (2 * n)) / (1 + z * z / n)
        spread = z / (1 + z * z / n) * math.sqrt(self.rate * (1 - self.rate) / n + z * z / (4 * n * n))
        return max(0.0, centre - spread), min(1.0, centre + spread)


@dataclass
class Run:
    suite: str
    bot: str
    started: str
    trials: list[Trial]

    @property
    def outcomes(self) -> list[Outcome]:
        grouped: dict[str, list[Trial]] = defaultdict(list)
        for trial in self.trials:
            grouped[trial.case].append(trial)
        return [Outcome(case, trials[0].kind, trials) for case, trials in grouped.items()]

    @property
    def rate(self) -> float:
        return sum(t.passed for t in self.trials) / len(self.trials)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> Run:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return cls(raw["suite"], raw["bot"], raw["started"], [_trial(t) for t in raw["trials"]])
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ValueError(f"{path} is not a saved run ({error})") from error


def _trial(raw: dict[str, Any]) -> Trial:
    exchanges = [
        Exchange(
            e["question"],
            e["answer"],
            [Problem(p["check"], p["message"], [(a, b) for a, b in p["spans"]]) for p in e["problems"]],
        )
        for e in raw["exchanges"]
    ]
    return Trial(raw["case"], raw["kind"], raw["wording"], raw["attempt"], exchanges, raw["error"])


def run_suite(suite: Suite, truth: Truth, bot: Bot, repeat: int = 1, parallel: int = 1) -> Run:
    started = datetime.now(UTC).isoformat(timespec="seconds")
    jobs = [
        (case, wording, attempt)
        for case in suite.cases
        for wording in range(len(case.turns[-1].wordings))
        for attempt in range(repeat)
    ]
    if parallel > 1:
        with ThreadPoolExecutor(parallel) as pool:
            trials = list(pool.map(lambda job: _ask(bot, *job), jobs))
    else:
        trials = [_ask(bot, *job) for job in jobs]
    run = Run(suite.name, bot.name, started, trials)
    rejudge(run, suite, truth)
    return run


def _ask(bot: Bot, case: Case, wording: int, attempt: int) -> Trial:
    trial = Trial(case.id, case.kind, wording, attempt, [])
    conversation: list[Message] = []
    for turn in case.turns:
        question = turn.wordings[wording if turn is case.turns[-1] else 0]
        conversation.append({"role": "user", "content": question})
        try:
            answer = bot.answer(list(conversation))
        except BotError as error:
            trial.error = str(error)
            break
        conversation.append({"role": "assistant", "content": answer})
        trial.exchanges.append(Exchange(question, answer))
    return trial


def rejudge(run: Run, suite: Suite, truth: Truth) -> None:
    """Judge saved answers with the current rules, without asking the chatbot again."""
    cases = {case.id: case for case in suite.cases}
    for trial in run.trials:
        case = cases.get(trial.case)
        if case is None:
            raise ValueError(f'The suite no longer has a case called "{trial.case}"')
        for i, (exchange, turn) in enumerate(zip(trial.exchanges, case.turns, strict=False)):
            questions = [e.question for e in trial.exchanges[: i + 1]]
            exchange.problems = (
                judge(exchange.answer, turn.expect, truth, questions, suite.decline_phrases) if turn.expect else []
            )


@dataclass(frozen=True)
class Change:
    case: str
    before: tuple[int, int]
    after: tuple[int, int]
    #: How often a gap this big would show up by luck if nothing had changed.
    chance: float

    @property
    def worse(self) -> bool:
        return self.after[0] / self.after[1] < self.before[0] / self.before[1]


def compare(before: Run, after: Run) -> list[Change]:
    """Cases whose pass rate moved, worst first."""
    old = {o.case: o for o in before.outcomes}
    changes = []
    for new in after.outcomes:
        previous = old.get(new.case)
        if previous is None or previous.rate == new.rate:
            continue
        a = (previous.passes, len(previous.trials))
        b = (new.passes, len(new.trials))
        changes.append(Change(new.case, a, b, fisher(a, b)))
    return sorted(changes, key=lambda c: (c.after[0] / c.after[1] - c.before[0] / c.before[1], c.case))


def fisher(a: tuple[int, int], b: tuple[int, int]) -> float:
    """Two-sided Fisher exact test on two pass counts. Exact, so it holds for the small samples used here."""
    passes, total = a[0] + b[0], a[1] + b[1]

    def chance(x: int) -> float:
        return math.comb(a[1], x) * math.comb(b[1], passes - x) / math.comb(total, passes)

    seen = chance(a[0])
    options = range(max(0, passes - b[1]), min(a[1], passes) + 1)
    return min(1.0, sum(p for x in options if (p := chance(x)) <= seen * (1 + 1e-9)))
