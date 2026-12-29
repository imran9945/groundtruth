from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from groundtruth.bots import BotError, Message
from groundtruth.bots.practice import FAULTS, PracticeBot
from groundtruth.cli import main
from groundtruth.data import Truth
from groundtruth.report import html_report, junit_report, text_report
from groundtruth.run import Outcome, Run, compare, fisher, rejudge, run_suite
from groundtruth.suite import load_suite

from .conftest import ORDERS, SUITE

#: The only case each fault should break. A check that also failed for other reasons would prove nothing.
CAUGHT_BY = {
    "invents": "region-that-does-not-exist",
    "wording": "same-question-reworded",
    "guesses": "vague-question",
    "forgets": "follow-up-keeps-the-region",
    "forecasts": "next-year",
}


def practice(truth: Truth, *faults: str, repeat: int = 1) -> Run:
    return run_suite(load_suite(SUITE), truth, PracticeBot(ORDERS, set(faults)), repeat)


def test_the_good_bot_passes_everything(truth: Truth) -> None:
    assert practice(truth).rate == 1


def test_every_fault_is_covered() -> None:
    assert FAULTS.keys() == CAUGHT_BY.keys() | {"flaky"}


@pytest.mark.parametrize(("fault", "case"), CAUGHT_BY.items())
def test_each_fault_breaks_its_own_case_and_no_other(fault: str, case: str, truth: Truth) -> None:
    assert [o.case for o in practice(truth, fault).outcomes if o.verdict != "pass"] == [case]


def test_repeats_expose_a_flaky_bot(truth: Truth) -> None:
    run = practice(truth, "flaky", repeat=3)
    assert "unreliable" in {o.verdict for o in run.outcomes}


def test_the_interval_is_honest_about_small_samples(truth: Truth) -> None:
    trial = practice(truth).trials[0]
    low, high = Outcome("a", "k", [trial] * 3).interval
    assert (round(low, 2), high) == (0.44, 1.0)
    assert Outcome("a", "k", [trial] * 100).interval[0] > 0.95


class Broken:
    name = "broken"

    def answer(self, conversation: list[Message]) -> str:
        raise BotError("broken did not answer: HTTP 503")


def test_an_unreachable_bot_is_an_error_not_a_wrong_answer(truth: Truth) -> None:
    run = run_suite(load_suite(SUITE), truth, Broken(), parallel=4)
    assert {o.verdict for o in run.outcomes} == {"error"}
    assert "HTTP 503" in text_report(run)
    root = ET.fromstring(junit_report(run))
    assert (root.get("errors"), root.get("failures")) == ("8", "0")
    assert "HTTP 503" in html_report(run)


def test_a_saved_run_can_be_loaded_and_judged_again(truth: Truth, tmp_path: Path) -> None:
    run = practice(truth, "forgets")
    run.save(tmp_path / "run.json")
    again = Run.load(tmp_path / "run.json")
    assert again == run
    for trial in again.trials:
        for exchange in trial.exchanges:
            exchange.problems = []
    rejudge(again, load_suite(SUITE), truth)
    assert again == run


def test_html_escapes_what_the_bot_says_and_marks_the_mistake(truth: Truth) -> None:
    run = practice(truth, "forgets")
    bad = next(t for t in run.trials if not t.passed)
    page = html_report(run)
    assert "<mark>615</mark>" in page
    bad.exchanges[-1].answer = "<script>alert(1)</script> 615"
    bad.exchanges[-1].problems[0].spans.clear()
    assert "<script>" not in html_report(run)


def test_junit_survives_control_characters(truth: Truth) -> None:
    run = practice(truth, "forgets")
    next(t for t in run.trials if not t.passed).exchanges[-1].answer = "bad \x00 byte"
    ET.fromstring(junit_report(run))


def test_compare_puts_the_worst_first_and_doubts_small_samples(truth: Truth) -> None:
    good, bad = practice(truth, repeat=10), practice(truth, "forgets", repeat=10)
    (change,) = compare(good, bad)
    assert (change.case, change.worse) == ("follow-up-keeps-the-region", True)
    assert change.chance < 0.001
    assert compare(bad, good)[0].worse is False
    assert compare(good, good) == []


def test_fisher_matches_a_known_table() -> None:
    # Fisher's own tea-tasting table: 3 of 4 against 1 of 4 gives p = 0.4857.
    assert fisher((3, 4), (1, 4)) == pytest.approx(0.4857, abs=1e-4)
    assert fisher((5, 5), (5, 5)) == 1


def test_command_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    base = ["run", str(SUITE), "--practice", "--repeat", "6"]
    outputs = ["--html", str(tmp_path / "r.html"), "--junit", str(tmp_path / "r.xml")]
    assert main([*base, "--save", str(good), *outputs]) == 0
    assert main([*base, "--save", str(bad), "--fault", "forecasts"]) == 1
    assert main([*base, "--fault", "forecasts", "--min-rate", "0.8"]) == 0
    assert (tmp_path / "r.html").read_text().startswith("<!doctype html>")
    assert ET.parse(tmp_path / "r.xml").getroot().get("tests") == "8"
    assert main(["judge", str(SUITE), str(bad)]) == 1
    capsys.readouterr()
    assert main(["compare", str(good), str(bad)]) == 1
    assert capsys.readouterr().out.startswith("WORSE   next-year")
    assert main(["compare", str(bad), str(good)]) == 0


def test_command_line_explains_mistakes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "x.json").write_text("{}")
    assert main(["run", str(tmp_path / "no.yaml"), "--practice"]) == 2
    assert main(["compare", str(tmp_path / "x.json"), str(tmp_path / "x.json")]) == 2
    assert main(["run", str(SUITE), "--url", "https://bot.test", "--fault", "invents"]) == 2
    errors = capsys.readouterr().err
    assert "Can't read" in errors
    assert "not a saved run" in errors
    assert "only works with --practice" in errors
    for bad in (["--repeat", "0"], ["--min-rate", "2"], ["--min-rate", "x"]):
        with pytest.raises(SystemExit):
            main(["run", str(SUITE), "--practice", *bad])
