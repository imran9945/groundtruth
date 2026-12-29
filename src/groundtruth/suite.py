"""The suite file: which data is true, which questions to ask, and what a good answer does."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator


class SuiteError(Exception):
    """The suite file can't be used. The message lists every problem found."""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Expect(Strict):
    """Checks for one answer. All that are set must pass."""

    #: SQL returning one number that the answer must state.
    value: str | None = None
    #: How far off the stated number may be, as a fraction. 0.01 allows 1%.
    tolerance: Annotated[float, Field(ge=0, lt=1)] = 0.0
    #: SQL returning names the answer must mention, or a list of words.
    mentions: str | list[str] | None = None
    #: Words that must not appear.
    avoids: list[str] = []
    #: The answer must say it can't answer.
    declines: bool = False
    #: The answer must ask a question back instead of guessing.
    clarifies: bool = False
    #: SQL returning extra numbers the answer may use, on top of `value` and any in the question.
    allows: str | None = None
    #: Turn off the check that every figure in the answer comes from the data.
    grounded: bool = True

    @model_validator(mode="after")
    def _checks_something(self) -> Expect:
        if self.declines and self.clarifies:
            raise ValueError("an answer can't both decline and ask back")
        if (self.declines or self.clarifies) and self.value:
            raise ValueError("value makes no sense when the bot should not give an answer")
        if not (self.value or self.mentions or self.avoids or self.declines or self.clarifies or self.grounded):
            raise ValueError("expect checks nothing")
        return self


class Turn(Strict):
    #: One wording, or several that mean the same and must get the same answer.
    ask: str | list[str]
    expect: Expect | None = None

    @field_validator("ask")
    @classmethod
    def _not_empty(cls, ask: str | list[str]) -> str | list[str]:
        wordings = [ask] if isinstance(ask, str) else ask
        if not wordings or any(not w.strip() for w in wordings):
            raise ValueError("a question is empty")
        return ask

    @property
    def wordings(self) -> list[str]:
        return [self.ask] if isinstance(self.ask, str) else self.ask


class Case(Strict):
    id: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]*$")]
    #: What kind of mistake this looks for. Used to group the report.
    kind: str
    turns: Annotated[list[Turn], Field(min_length=1)]

    @model_validator(mode="after")
    def _wordings_only_last(self) -> Case:
        if any(len(turn.wordings) > 1 for turn in self.turns[:-1]):
            raise ValueError("only the last turn may have several wordings")
        if all(turn.expect is None for turn in self.turns):
            raise ValueError("no turn has an expect")
        return self


class Suite(Strict):
    name: str
    #: Table name to CSV path, relative to the suite file.
    data: Annotated[dict[str, str], Field(min_length=1)]
    #: Phrases, on top of the built-in ones, that count as declining to answer.
    decline_phrases: list[str] = []
    cases: Annotated[list[Case], Field(min_length=1)]

    @model_validator(mode="after")
    def _unique_ids(self) -> Suite:
        seen: set[str] = set()
        for case in self.cases:
            if case.id in seen:
                raise ValueError(f'two cases are called "{case.id}"')
            seen.add(case.id)
        return self


def load_suite(path: Path) -> Suite:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise SuiteError(f"Can't read {path}: {error.strerror}") from error
    except yaml.YAMLError as error:
        raise SuiteError(f"{path} is not valid YAML: {error}") from error
    try:
        return Suite.model_validate(raw)
    except ValidationError as error:
        lines = [f"  {_where(e['loc'])}: {e['msg'].removeprefix('Value error, ')}" for e in error.errors()]
        raise SuiteError("\n".join([f"{path} has {len(lines)} problem(s):", *lines])) from error


def _where(loc: tuple[int | str, ...]) -> str:
    return ".".join(str(part + 1) if isinstance(part, int) else part for part in loc) or "suite"
