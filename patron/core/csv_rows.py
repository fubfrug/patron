"""Reading a CSV file for an import: its header, then each data row.

A row that is partial or corrupt comes back with its problem, so the import can report it and
carry on with the next row. Blank rows are skipped.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator
from dataclasses import dataclass

from django.core.exceptions import ValidationError

BYTE_ORDER_MARK = "\ufeff"
NUL = "\x00"

# The largest file an import takes: 5 MB, counted in bytes on upload and in characters here.
# A UTF-8 file has no more characters than bytes, so an upload under the limit passes both.
MAX_FILE_SIZE = 5 * 1024 * 1024
TOO_LARGE = "Split the file: an import takes at most 5 MB."

# Let one cell be as long as a whole file, so a long cell is read rather than refused. The
# csv module's default limit is 131,072 characters, and its setting is per process.
csv.field_size_limit(max(csv.field_size_limit(), MAX_FILE_SIZE))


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
        ValidationError: the file is too large, holds no header, or its header cannot be read.
    """
    if len(text) > MAX_FILE_SIZE:
        raise ValidationError(TOO_LARGE)
    header: list[str] = []
    rows: list[CsvRow] = []
    for line, cells, problem in _parsed_rows(text.removeprefix(BYTE_ORDER_MARK)):
        if not problem and not any(cell.strip() for cell in cells):
            continue
        if not header and problem:
            raise ValidationError(f"The header cannot be read. {problem}")
        if not header:
            header = [cell.strip() for cell in cells]
            continue
        rows.append(CsvRow(line, cells, problem or _problem(cells, len(header))))
    if not header:
        raise ValidationError("The file is empty.")
    return CsvFile(header, rows)


def _parsed_rows(text: str) -> Iterator[tuple[int, list[str], str]]:
    """Yield each row's first line, its cells, and why it could not be read, if it couldn't.

    Strict parsing refuses a stray quote instead of guessing, and the reader then carries on
    from the next line. A quote never closed would otherwise take in the rest of the file.
    """
    reader = csv.reader(io.StringIO(text), strict=True)
    next_line = 1
    while True:
        line = next_line
        try:
            cells, problem = next(reader), ""
        except StopIteration:
            return
        except csv.Error as error:
            cells, problem = [], _quote_problem(error)
        next_line = reader.line_num + 1
        yield line, cells, problem


def _quote_problem(error: csv.Error) -> str:
    # The csv module raises this message, and only this one, when a quoted cell runs to the
    # end of the file.
    if str(error) == "unexpected end of data":
        return "A quote on this line is never closed, so the rest of the file could not be read."
    return "The row's quotes do not pair up, so its cells could not be read."


def _problem(cells: list[str], header_width: int) -> str:
    if len(cells) != header_width:
        cell_count = "1 cell" if len(cells) == 1 else f"{len(cells)} cells"
        return f"The row has {cell_count}, but the header has {header_width}."
    if any(NUL in cell for cell in cells):
        return "The row holds a NUL character, which a CSV file must not contain."
    return ""
