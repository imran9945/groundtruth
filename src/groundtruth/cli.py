"""Command line entry point."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from groundtruth import __version__
from groundtruth.bots import Bot
from groundtruth.bots.http import HttpBot, OpenAIBot
from groundtruth.bots.practice import FAULTS, PracticeBot
from groundtruth.data import DataError, Truth
from groundtruth.report import compare_report, html_report, junit_report, text_report
from groundtruth.run import Run, compare, rejudge, run_suite
from groundtruth.suite import Suite, SuiteError, load_suite

FAILED, UNUSABLE = 1, 2


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        return int(args.go(args))
    except (SuiteError, DataError, ValueError) as error:
        print(error, file=sys.stderr)
        return UNUSABLE


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser("groundtruth", description=__doc__)
    parser.description = "Checks a chatbot's answers against the real data it talks about."
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(required=True, metavar="command")

    run = commands.add_parser("run", help="ask a chatbot every question and judge the answers")
    run.add_argument("suite", type=Path)
    bot = run.add_mutually_exclusive_group(required=True)
    bot.add_argument("--practice", action="store_true", help="use the built-in rule-based bot, no key needed")
    bot.add_argument("--url", help="a chatbot endpoint that takes and returns JSON")
    bot.add_argument("--openai", metavar="MODEL", help="a model behind an OpenAI-compatible API")
    run.add_argument("--fault", action="append", choices=FAULTS, default=[], help="break the practice bot")
    run.add_argument("--answer-path", default="answer", help="where the answer is in the JSON (answer)")
    run.add_argument("--base-url", default="https://api.openai.com/v1", help="for --openai")
    run.add_argument("--system", type=Path, help="file with a system prompt, for --openai")
    run.add_argument("--repeat", type=_positive, default=1, help="ask each question this many times (1)")
    run.add_argument("--parallel", type=_positive, default=1, help="conversations at once (1)")
    run.add_argument("--save", type=Path, help="keep the conversations as JSON")
    run.set_defaults(go=_run)

    judge = commands.add_parser("judge", help="judge saved conversations again, without asking the chatbot")
    judge.add_argument("suite", type=Path)
    judge.add_argument("saved", type=Path)
    judge.set_defaults(go=_judge)

    for command in (run, judge):
        command.add_argument("--html", type=Path, help="write an HTML report")
        command.add_argument("--junit", type=Path, help="write JUnit XML for CI")
        command.add_argument("--min-rate", type=_rate, default=1.0, help="share that must be right, 0 to 1 (1)")

    diff = commands.add_parser("compare", help="show what got better or worse between two saved runs")
    diff.add_argument("before", type=Path)
    diff.add_argument("after", type=Path)
    diff.set_defaults(go=_compare)
    return parser


def _positive(text: str) -> int:
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError("use a whole number from 1")
    return int(text)


def _rate(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = -1
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError("use a number from 0 to 1")
    return value


def _load(path: Path) -> tuple[Suite, Truth, dict[str, Path]]:
    suite = load_suite(path)
    tables = {name: path.parent / file for name, file in suite.data.items()}
    return suite, Truth(tables), tables


def _run(args: argparse.Namespace) -> int:
    suite, truth, tables = _load(args.suite)
    # Keys come from the environment so they never end up in shell history or a CI log.
    token = os.environ.get("GROUNDTRUTH_TOKEN")
    bot: Bot
    if args.practice:
        bot = PracticeBot(next(iter(tables.values())), set(args.fault))
    elif args.fault:
        raise ValueError("--fault only works with --practice")
    elif args.url:
        bot = HttpBot(args.url, token, args.answer_path)
    else:
        system = args.system.read_text(encoding="utf-8") if args.system else None
        bot = OpenAIBot(args.base_url, args.openai, token, system)
    run = run_suite(suite, truth, bot, args.repeat, args.parallel)
    if args.save:
        run.save(args.save)
    return _finish(run, args)


def _judge(args: argparse.Namespace) -> int:
    suite, truth, _ = _load(args.suite)
    run = Run.load(args.saved)
    rejudge(run, suite, truth)
    return _finish(run, args)


def _finish(run: Run, args: argparse.Namespace) -> int:
    print(text_report(run))
    for path, content in ((args.html, html_report), (args.junit, junit_report)):
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content(run), encoding="utf-8")
    if any(o.verdict == "error" for o in run.outcomes):
        return UNUSABLE
    return 0 if run.rate >= args.min_rate else FAILED


def _compare(args: argparse.Namespace) -> int:
    changes = compare(Run.load(args.before), Run.load(args.after))
    print(compare_report(changes))
    return FAILED if any(c.worse and c.chance < 0.05 for c in changes) else 0


if __name__ == "__main__":
    sys.exit(main())
