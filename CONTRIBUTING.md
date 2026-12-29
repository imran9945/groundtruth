# Contributing

Bug reports and small, focused pull requests are welcome. For anything larger, open an issue first so we can agree on the approach.

## Set up

```
uv sync
```

## Before you open a pull request

```
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

CI runs the same commands. A bug fix should come with a test that fails without it.

A new check needs two tests: an answer it should reject, and a similar one it should accept.
