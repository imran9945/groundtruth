from pathlib import Path

import pytest

from groundtruth.data import Truth

SUITE = Path(__file__).parent.parent / "examples" / "sales" / "suite.yaml"
ORDERS = SUITE.parent / "orders.csv"


@pytest.fixture
def truth() -> Truth:
    return Truth({"orders": ORDERS})
