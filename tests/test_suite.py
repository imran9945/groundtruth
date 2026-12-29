from pathlib import Path

import pytest

from groundtruth.suite import SuiteError, load_suite


def write(tmp_path: Path, cases: str) -> Path:
    path = tmp_path / "suite.yaml"
    path.write_text(f"name: T\ndata: {{t: t.csv}}\ncases:\n{cases}")
    return path


@pytest.mark.parametrize(
    ("cases", "message"),
    [
        (
            "  - {id: a, kind: k, turns: [{ask: hi, expect: {vlaue: x}}]}",
            r"cases.1.turns.1.expect.vlaue: Extra",
        ),
        ("  - {id: a, kind: k, turns: [{ask: hi}]}", "no turn has an expect"),
        ("  - {id: a, kind: k, turns: [{ask: '', expect: {declines: true}}]}", "question is empty"),
        (
            "  - {id: a, kind: k, turns: [{ask: hi, expect: {declines: true, clarifies: true}}]}",
            "both decline",
        ),
        ("  - {id: a, kind: k, turns: [{ask: hi, expect: {declines: true, value: x}}]}", "makes no sense"),
        ("  - {id: a, kind: k, turns: [{ask: hi, expect: {grounded: false}}]}", "checks nothing"),
        (
            "  - {id: a, kind: k, turns: [{ask: [x, y]}, {ask: hi, expect: {declines: true}}]}",
            "only the last turn",
        ),
        (
            "  - {id: a, kind: k, turns: [{ask: hi, expect: {declines: true}}]}\n" * 2,
            'two cases are called "a"',
        ),
        ("  - [", "not valid YAML"),
    ],
)
def test_explains_what_is_wrong(cases: str, message: str, tmp_path: Path) -> None:
    with pytest.raises(SuiteError, match=message):
        load_suite(write(tmp_path, cases))


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(SuiteError, match="Can't read"):
        load_suite(tmp_path / "nope.yaml")
