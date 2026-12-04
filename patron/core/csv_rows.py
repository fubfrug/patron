"""Reading a CSV file for an import: its header, then each data row.

A row that is partial or corrupt comes back with its problem, so the import can report it and
carry on with the next row. Blank rows are skipped.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

from django.core.exceptions import ValidationError

BYTE_ORDER_MARK = "﻿"
NUL = "\x00"


@dataclass(frozen=True)
class CsvRow:
    """One data row. `line` is the file line the row starts on, counting from 1."""

    line: int
    cells: list[str]
    problem: str = ""


@dataclass(frozen=True)
class CsvFile:
    header: list[str]
    rows: list[CsvRow]


def read_csv(text: str) -> CsvFile:
    """Read the header, the first row that is not blank, and every data row after it.

    Raises:
        ValidationError: the file holds no header.
    """
    reader = csv.reader(io.StringIO(text.removeprefix(BYTE_ORDER_MARK)))
    header: list[str] = []
    rows: list[CsvRow] = []
    next_line = 1
    for cells in reader:
        line, next_line = next_line, reader.line_num + 1
        if not any(cell.strip() for cell in cells):
            continue
        if not header:
            header = [cell.strip() for cell in cells]
            continue
        rows.append(CsvRow(line, cells, _problem(cells, len(header))))
    if not header:
        raise ValidationError("The file is empty.")
    return CsvFile(header, rows)


def _problem(cells: list[str], header_width: int) -> str:
    if len(cells) != header_width:
        return f"The row has {_cell_count(len(cells))}, but the header has {header_width}."
    if any(NUL in cell for cell in cells):
        return "The row holds a NUL character, which a CSV file must not contain."
    return ""


def _cell_count(count: int) -> str:
    return "1 cell" if count == 1 else f"{count} cells"
