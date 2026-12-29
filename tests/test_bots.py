import json
from collections.abc import Callable

import httpx
import pytest

from groundtruth.bots import BotError, Message
from groundtruth.bots.http import HttpBot, OpenAIBot
from groundtruth.bots.practice import PracticeBot

from .conftest import ORDERS

ASK: list[Message] = [{"role": "user", "content": "hi"}]


def serve(*replies: httpx.Response | Exception) -> tuple[httpx.MockTransport, list[httpx.Request]]:
    queue, seen = list(replies), []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    return httpx.MockTransport(handle), seen


def no_wait(_: float) -> None: ...


def test_http_bot_sends_the_conversation_and_reads_the_answer() -> None:
    transport, seen = serve(httpx.Response(200, json={"data": [{"reply": "hello"}]}))
    bot = HttpBot("https://bot.test/chat", "secret", "data.0.reply", transport=transport)
    assert bot.answer(ASK) == "hello"
    assert json.loads(seen[0].content) == {"messages": ASK}
    assert seen[0].headers["authorization"] == "Bearer secret"


def test_openai_bot_adds_the_model_and_system_prompt() -> None:
    transport, seen = serve(httpx.Response(200, json={"choices": [{"message": {"content": "hello"}}]}))
    bot = OpenAIBot("https://api.test/v1/", "some-model", system="Be brief", transport=transport)
    assert bot.answer(ASK) == "hello"
    body = json.loads(seen[0].content)
    assert str(seen[0].url) == "https://api.test/v1/chat/completions"
    assert (body["model"], body["temperature"]) == ("some-model", 0)
    assert body["messages"] == [{"role": "system", "content": "Be brief"}, *ASK]


def test_tries_again_after_a_busy_server_and_waits_longer_each_time() -> None:
    waits: list[float] = []
    transport, _ = serve(httpx.Response(429), httpx.ConnectError("down"), httpx.Response(200, json={"answer": "ok"}))
    bot = HttpBot("https://bot.test", transport=transport, sleep=waits.append)
    assert bot.answer(ASK) == "ok"
    assert waits == [1, 2]


@pytest.mark.parametrize(
    ("replies", "message", "calls"),
    [
        ([httpx.Response(401)], "HTTP 401", 1),
        ([httpx.Response(503)] * 3, "HTTP 503", 3),
        ([httpx.Response(200, json={"other": 1})], "without answer", 1),
        ([httpx.Response(200, json={"answer": 5})], "not text", 1),
        ([httpx.Response(200, text="<html>")], "without answer", 1),
    ],
)
def test_reports_a_bot_that_does_not_answer(replies: list[httpx.Response], message: str, calls: int) -> None:
    transport, seen = serve(*replies)
    with pytest.raises(BotError, match=message):
        HttpBot("https://bot.test", transport=transport, sleep=no_wait).answer(ASK)
    assert len(seen) == calls


def test_the_token_never_appears_in_an_error() -> None:
    transport, _ = serve(httpx.Response(401))
    with pytest.raises(BotError) as caught:
        HttpBot("https://bot.test", "secret-token", transport=transport).answer(ASK)
    assert "secret-token" not in str(caught.value)


def test_unknown_fault() -> None:
    make: Callable[[], PracticeBot] = lambda: PracticeBot(ORDERS, {"sulks"})  # noqa: E731
    with pytest.raises(ValueError, match="Unknown fault: sulks"):
        make()
