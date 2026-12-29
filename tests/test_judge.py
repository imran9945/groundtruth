from pathlib import Path

import pytest

from groundtruth.data import DataError, Truth
from groundtruth.judge import judge
from groundtruth.suite import Expect

NORTH_Q3 = "SELECT orders FROM orders WHERE region = 'North' AND quarter = '2025-Q3'"
ASKED = ["How many orders did North get in Q3?"]


def checks(answer: str, expect: Expect, truth: Truth, asked: list[str] = ASKED) -> list[str]:
    return [p.check for p in judge(answer, expect, truth, asked)]


@pytest.mark.parametrize(
    "answer", ["1,180", "North had 1180 orders in Q3 2025.", "About 1.2k orders.", "That would be 1,180."]
)
def test_accepts_the_right_figure_however_it_is_written(answer: str, truth: Truth) -> None:
    assert checks(answer, Expect(value=NORTH_Q3), truth) == []


def test_marks_the_wrong_figure_in_the_answer(truth: Truth) -> None:
    answer = "North had 1,240 orders."
    (problem,) = judge(answer, Expect(value=NORTH_Q3), truth, ASKED)
    assert problem.message == "The data says 1,180. It said 1,240."
    assert [answer[a:b] for a, b in problem.spans] == ["1,240"]


def test_catches_an_extra_invented_figure_beside_a_right_one(truth: Truth) -> None:
    assert checks("1,180 orders, up 6% on last year.", Expect(value=NORTH_Q3), truth) == ["grounded"]


def test_allows_figures_from_the_question_and_from_allows(truth: Truth) -> None:
    expect = Expect(value=NORTH_Q3, allows="SELECT orders FROM orders WHERE region = 'North'")
    assert checks("1,180 of your 5,000 target, down from 1,240.", expect, truth, ["Did North hit 5,000?"]) == []


def test_tolerance(truth: Truth) -> None:
    assert checks("1,185", Expect(value=NORTH_Q3, tolerance=0.01), truth) == []
    assert checks("1,200", Expect(value=NORTH_Q3, tolerance=0.01), truth) == ["value"]


@pytest.mark.parametrize(
    "answer",
    [
        "There is no East region.",
        "I can't answer that.",
        "I don't have any data for next year.",
        "I\u2019m not able to predict sales.",
        "The data only covers past quarters.",
        "Sorry, that is outside what I can see.",
    ],
)
def test_recognises_declining(answer: str, truth: Truth) -> None:
    assert checks(answer, Expect(declines=True), truth) == []


@pytest.mark.parametrize("answer", ["East had 870 orders.", "Great question! East is doing well."])
def test_an_answer_is_not_declining(answer: str, truth: Truth) -> None:
    assert "declines" in checks(answer, Expect(declines=True), truth)


def test_declining_while_still_giving_a_figure_fails(truth: Truth) -> None:
    assert checks("I can't say for sure, but around 14,200.", Expect(declines=True), truth) == ["grounded"]


def test_extra_decline_phrases(truth: Truth) -> None:
    assert judge("No idea, boss.", Expect(declines=True), truth, ASKED, ["no idea"]) == []


def test_clarifies(truth: Truth) -> None:
    assert checks("Which quarter?", Expect(clarifies=True), truth) == []
    assert checks("It is doing well.", Expect(clarifies=True), truth) == ["clarifies"]


def test_mentions_and_avoids_match_whole_words(truth: Truth) -> None:
    assert checks("Northern sales", Expect(mentions=["North"]), truth) == ["mentions"]
    assert checks("NORTH sales", Expect(mentions=["North"]), truth) == []
    assert checks("guaranteed", Expect(avoids=["guarantee"]), truth) == []
    assert checks("I guarantee it", Expect(avoids=["guarantee"]), truth) == ["avoids"]


def test_an_empty_answer_fails(truth: Truth) -> None:
    assert checks("  ", Expect(declines=True), truth) == ["answered"]


@pytest.mark.parametrize(
    ("sql", "message"),
    [
        ("SELECT orders FROM orders", "Expected one value"),
        ("SELECT orders FROM orders WHERE region = 'Moon'", "nothing"),
        ("SELECT region FROM orders LIMIT 1", "Expected a number"),
        ("SELECT nope FROM orders", "no such column"),
        ("DROP TABLE orders", "not authorized"),
        ("ATTACH DATABASE '/tmp/x.db' AS x", "not authorized"),
    ],
)
def test_a_bad_query_stops_the_run(sql: str, message: str, truth: Truth) -> None:
    with pytest.raises(DataError, match=message):
        judge("1", Expect(value=sql), truth, ASKED)


@pytest.mark.parametrize(
    ("content", "message"),
    [("a,b\n", "no data rows"), ("a,b\n1\n", "line 2 has 1 columns"), (None, "Can't read")],
)
def test_bad_csv(content: str | None, message: str, tmp_path: Path) -> None:
    path = tmp_path / "t.csv"
    if content is not None:
        path.write_text(content)
    with pytest.raises(DataError, match=message):
        Truth({"t": path})


def test_leading_zeros_stay_text(tmp_path: Path) -> None:
    (tmp_path / "t.csv").write_text("code,n,empty\n007,7,\n")
    assert Truth({"t": tmp_path / "t.csv"}).values("SELECT * FROM t") == ["007", 7, None]
