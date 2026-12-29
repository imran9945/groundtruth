"""Connections to chatbots. A bot answers the last question, given the conversation so far."""

from __future__ import annotations

from typing import Literal, Protocol, TypedDict


class Message(TypedDict):
    role: Literal["user", "assistant"]
    content: str


class BotError(Exception):
    """The chatbot could not be reached, or replied with something that isn't an answer."""


class Bot(Protocol):
    name: str

    def answer(self, conversation: list[Message]) -> str: ...
