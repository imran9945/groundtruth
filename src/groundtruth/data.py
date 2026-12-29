"""Loads CSV files into an in-memory SQLite database and answers queries about them."""

from __future__ import annotations

import csv
import re
import sqlite3
import weakref
from pathlib import Path

Value = int | float | str | None


class DataError(Exception):
    """The data or a query about it is wrong. The message says which."""


class Truth:
    def __init__(self, tables: dict[str, Path]) -> None:
        self._db = sqlite3.connect(":memory:")
        weakref.finalize(self, self._db.close)
        for name, path in tables.items():
            self._load(name, path)
        # Suites are often shared files. Their SQL may read the data and nothing else.
        self._db.set_authorizer(_read_only)

    def _load(self, table: str, path: Path) -> None:
        if not re.fullmatch(r"[A-Za-z_]\w*", table):
            raise DataError(f'"{table}" is not a usable table name')
        try:
            with path.open(newline="", encoding="utf-8-sig") as file:
                rows = list(csv.reader(file))
        except OSError as error:
            raise DataError(f"Can't read {path}: {error.strerror}") from error
        if len(rows) < 2:
            raise DataError(f"{path} has no data rows")
        header, *body = rows
        for line, row in enumerate(body, start=2):
            if len(row) != len(header):
                raise DataError(f"{path} line {line} has {len(row)} columns, the header has {len(header)}")
        columns = ", ".join('"' + name.strip().replace('"', '""') + '"' for name in header)
        marks = ", ".join("?" * len(header))
        self._db.execute(f'CREATE TABLE "{table}" ({columns})')
        self._db.executemany(
            f'INSERT INTO "{table}" VALUES ({marks})',  # noqa: S608 - the table name is checked above
            [[_typed(cell) for cell in row] for row in body],
        )
        self._db.commit()

    def values(self, sql: str) -> list[Value]:
        """Every value in every row of the result, flattened."""
        try:
            return [value for row in self._db.execute(sql) for value in row]
        except sqlite3.DatabaseError as error:
            raise DataError(f"{error} in query: {sql.strip()}") from error

    def value(self, sql: str) -> Value:
        found = self.values(sql)
        if len(found) != 1 or found[0] is None:
            raise DataError(f"Expected one value, got {found or 'nothing'} from query: {sql.strip()}")
        return found[0]


def _read_only(action: int, *_: str | None) -> int:
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


def _typed(cell: str) -> Value:
    text = cell.strip()
    if text == "":
        return None
    # Leading zeros mean a code, such as a phone number or product id, not a quantity.
    if re.fullmatch(r"-?(0|[1-9]\d*)", text):
        return int(text)
    if re.fullmatch(r"-?(0|[1-9]\d*)\.\d+", text):
        return float(text)
    return text
