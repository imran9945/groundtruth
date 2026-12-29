import pytest
from hypothesis import given
from hypothesis import strategies as st

from groundtruth.numbers import find_figures


@pytest.mark.parametrize(
    ("text", "values"),
    [
        ("North had 1,180 orders.", [1180]),
        ("Sales were £30,225.78 this month", [30225.78]),
        ("about 1.2k orders", [1200]),
        ("$1.5 million in revenue", [1.5e6]),
        ("down (120) on the month", [-120]),
        ("a change of -5.5%", [-5.5]),
        ("a change of \u22125", [-5]),
        ("It rose 6 percent", [6]),
        ("between 10 and 20", [10, 20]),
        ("1,180. Then 960.", [1180, 960]),
        ("no figures here", []),
    ],
)
def test_finds_figures(text: str, values: list[float]) -> None:
    assert [f.value for f in find_figures(text)] == pytest.approx(values)


@pytest.mark.parametrize(
    "text",
    [
        "Q3 was better than Q2",
        "in 2025-Q3",
        "Q3 2025",
        "since 2024",
        "on 2025-09-30",
        "September 2025",
        "Sep 30, 2025",
        "the 2nd quarter",
        "1. First point",
        "order A123B4",
    ],
)
def test_ignores_numbers_that_are_labels(text: str) -> None:
    assert find_figures(text) == []


def test_a_period_next_to_a_figure_does_not_hide_it() -> None:
    assert [f.value for f in find_figures("In Q3 2025, North had 1,180 orders, up 6%.")] == [1180, 6]


@pytest.mark.parametrize(
    ("text", "expected", "matches"),
    [
        ("1.2k", 1180, True),
        ("1.2k", 1140, False),
        ("1,180", 1181, False),
        ("15.1%", 15.14, True),
        ("15.1%", 15.2, False),
        ("2 million", 2_400_000, True),
    ],
)
def test_rounding_is_forgiven_only_as_far_as_it_was_written(text: str, expected: float, matches: bool) -> None:
    assert find_figures(text)[0].matches(expected) is matches


@given(st.integers(min_value=0, max_value=10**9))
def test_reads_back_any_whole_number(n: int) -> None:
    for written in (f"There were {n} orders", f"There were {n:,} orders"):
        (figure,) = find_figures(written)
        assert figure.value == n
        assert written[figure.start : figure.end] == figure.text


@given(st.text())
def test_never_crashes_and_spans_stay_inside_the_text(text: str) -> None:
    for figure in find_figures(text):
        assert 0 <= figure.start < figure.end <= len(text)
