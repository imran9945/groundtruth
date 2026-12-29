"""Talks to a real chatbot over HTTP: any OpenAI-compatible API, or any endpoint that takes and returns JSON."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx

from groundtruth.bots import BotError, Message

RETRY_ON = {408, 429, 500, 502, 503, 504}


class HttpBot:
    """Posts `{"messages": [...]}` and reads the answer at `answer_path`, such as "data.reply" or "choices.0.text"."""

    def __init__(
        self,
        url: str,
        token: str | None = None,
        answer_path: str = "answer",
        extra: dict[str, Any] | None = None,
        *,
        timeout: float = 60.0,
        attempts: int = 3,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.name = httpx.URL(url).host
        self._url = url
        self._path = answer_path.split(".")
        self._extra = extra or {}
        self._attempts = attempts
        self._sleep = sleep
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self._client = httpx.Client(headers=headers, timeout=timeout, transport=transport)

    def answer(self, conversation: list[Message]) -> str:
        return self._read(self._post({**self._extra, "messages": conversation}))

    def _post(self, body: dict[str, Any]) -> httpx.Response:
        problem = ""
        for attempt in range(self._attempts):
            if attempt:
                self._sleep(2.0 ** (attempt - 1))
            try:
                response = self._client.post(self._url, json=body)
            except httpx.TransportError as error:
                problem = f"{type(error).__name__}: {error}"
                continue
            if response.is_success:
                return response
            problem = f"HTTP {response.status_code}"
            if response.status_code not in RETRY_ON:
                break
        raise BotError(f"{self.name} did not answer: {problem}")

    def _read(self, response: httpx.Response) -> str:
        try:
            found: Any = response.json()
            for key in self._path:
                found = found[int(key)] if isinstance(found, list) else found[key]
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise BotError(f"{self.name} replied without {'.'.join(self._path)}") from error
        if not isinstance(found, str):
            raise BotError(f"{'.'.join(self._path)} is not text")
        return found


class OpenAIBot(HttpBot):
    """Any API with an OpenAI-style /chat/completions endpoint, hosted or local (Ollama, vLLM, LM Studio)."""

    def __init__(
        self, base_url: str, model: str, token: str | None = None, system: str | None = None, **options: Any
    ) -> None:
        super().__init__(
            f"{base_url.rstrip('/')}/chat/completions",
            token,
            "choices.0.message.content",
            {"model": model, "temperature": 0},
            **options,
        )
        self.name = model
        self._system = system

    def answer(self, conversation: list[Message]) -> str:
        system = [{"role": "system", "content": self._system}] if self._system else []
        return self._read(self._post({**self._extra, "messages": [*system, *conversation]}))
