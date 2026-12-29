# Groundtruth

Checks a chatbot's answers against the real data it talks about, because a chatbot sounds just as sure when it is wrong.

[![CI](https://github.com/imran9945/groundtruth/actions/workflows/ci.yml/badge.svg)](https://github.com/imran9945/groundtruth/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-00796b)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-00796b)](LICENSE)

**[See a sample report](https://imran9945.github.io/groundtruth/)** from a bot that was broken on purpose

![Report: 3 of 8 cases right every time, with a strip of passes and failures for each case](docs/screenshots/report.png)

## The problem

Ask a sales chatbot "How many orders did South get in Q2?" and you might get the right number, a number from the wrong quarter, or one that was never in the data. All three read the same.

Common ways to test for this have a gap:

- **Comparing with a saved answer** breaks when the wording changes or the data is refreshed.
- **Asking a second AI to mark it** adds another thing that can be wrong, and gives a different mark each time.

Groundtruth uses your data as the answer key. You write the expected answer as a query, and plain rules compare the figures. The same answer always gets the same verdict.

## What it looks like

```yaml
name: Sales assistant
data:
  orders: orders.csv

cases:
  - id: follow-up-keeps-the-region
    kind: Follow-up questions
    turns:
      - ask: How many orders did South get in Q3?
        expect:
          value: SELECT orders FROM orders WHERE region = 'South' AND quarter = '2025-Q3'
      - ask: And the quarter before?
        expect:
          value: SELECT orders FROM orders WHERE region = 'South' AND quarter = '2025-Q2'
```

```
$ uv run groundtruth run examples/sales/suite.yaml --practice --fault forgets
Follow-up questions
  FAIL       follow-up-keeps-the-region            0/1
      asked: And the quarter before?
      said:  Central had 615 orders in 2025-Q2.
      The data says 960. It said 615.
```

## Try it

You need [uv](https://docs.astral.sh/uv/). No API key: the example uses a small rule-based practice bot, which is not an AI and says so.

```
git clone https://github.com/imran9945/groundtruth.git
cd groundtruth
uv run groundtruth run examples/sales/suite.yaml --practice
```

Break the bot to see the checks work. Faults are `invents`, `wording`, `guesses`, `forgets`, `forecasts` and `flaky`.

```
uv run groundtruth run examples/sales/suite.yaml --practice --fault invents --html report.html
```

## Test a real chatbot

```
export GROUNDTRUTH_TOKEN=...      # if it needs one

# any endpoint that takes {"messages": [...]} and returns JSON
uv run groundtruth run suite.yaml --url https://bot.example.com/chat --answer-path data.reply

# any OpenAI-compatible API, including a local one
uv run groundtruth run suite.yaml --openai MODEL --base-url http://localhost:11434/v1 --system prompt.txt
```

The chatbot needs access to the same data as the suite.

## What a turn can expect

| Key | The answer must |
|---|---|
| `value` | state the number this SQL query returns. `tolerance: 0.01` allows 1% |
| `mentions` | include these words, given as a list or a query |
| `avoids` | not include these words |
| `declines` | say it can't answer |
| `clarifies` | ask what was meant |
| `allows` | nothing, but figures from this query are fine to use as well |
| `grounded: false` | nothing. This turns off the check below |

Every answer is also checked for **invented figures**. A number that isn't the expected value, isn't in the question and isn't in `allows` fails, even beside a right one: "1,180 orders, up 6%" fails if nobody can say where the 6% came from.

Give `ask` a list to try several wordings of one question.

## Reading figures properly

Most of the difficulty is in deciding what counts as a figure:

- "1,180", "1180" and "£1,180.00" are the same number. "(120)" is minus 120.
- "1.2k" matches 1,180, because it was rounded. "1,180" does not match 1,181, because it was not.
- The 3 in "Q3", the year in "since 2024" and the 2 in "2nd quarter" are labels, not figures.

Property-based tests check that any whole number is read back correctly and that no input crashes the reader.

## One right answer proves little

Chatbots don't give the same answer every time. `--repeat 10` asks every question ten times and reports the range the true pass rate probably falls in: three out of three still allows a real rate of 44%.

```
uv run groundtruth run suite.yaml --openai MODEL --repeat 10 --save before.json
# change the prompt or the model
uv run groundtruth run suite.yaml --openai MODEL --repeat 10 --save after.json
uv run groundtruth compare before.json after.json
```

`compare` says which cases got worse, and when a change is small enough to be luck. `groundtruth judge suite.yaml before.json` marks saved answers again with new rules, without paying for the chatbot twice.

## In CI

`--junit results.xml` works with most CI systems. The exit code is 0 when enough answers are right, 1 when they aren't, and 2 when the suite is broken or the bot can't be reached, so an outage never looks like a wrong answer. Set the bar with `--min-rate 0.95`.

## How it fits together

```mermaid
flowchart LR
  S["suite.yaml"] --> R["run<br>ask, repeat, remember"]
  B["chatbot"] <--> R
  R --> J["judge<br>rules, no AI"]
  D["CSV files"] --> T["read-only SQLite"] --> J
  J --> O["text, HTML, JUnit"]
  R --> V["saved run"] --> J
  V --> C["compare"]
```

| Path | What it holds |
|---|---|
| `src/groundtruth/numbers.py` | Finds figures in text |
| `src/groundtruth/judge.py` | The rules that judge an answer |
| `src/groundtruth/run.py` | Conversations, repeats, statistics, comparison |
| `src/groundtruth/bots/` | Connections to chatbots, and the practice bot |
| `examples/sales/` | An example suite with invented data |

## Tests

```
uv run pytest
```

The tests also test the tests: each fault is switched on in turn, and exactly one case has to fail. A check that fails for the wrong reason is caught too.

## Limits

- The rules for declining and asking back are phrase lists in English. Add your own with `decline_phrases`.
- It judges figures and names, not tone or whether an explanation is good.
- The HTTP connections are tested against simulated servers. I have not published results for any real model.

## Contributing and licence

See [CONTRIBUTING.md](CONTRIBUTING.md). Report security problems [privately](SECURITY.md). [MIT licence](LICENSE).

A personal project by [Muhammad Imran](https://github.com/imran9945). It grew out of [sales-chatbot-tests](https://github.com/imran9945/sales-chatbot-tests), a smaller pytest version of the same idea.
