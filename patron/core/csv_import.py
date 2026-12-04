"""CSV import: the `Crm` operations that dry-run and confirm an import of a CSV file.

They live here so `crm.py` stays readable. `Crm` mixes them in and supplies `require` and the
Contact operations. Each row goes through its import target, and so through `Crm`, which
checks and audits it like any write staff make by hand.

The dry run runs the very same import, then rolls it back. Its report is therefore what the
confirmed import would do, including a row that matches a Contact an earlier row created.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db import transaction

from patron.core.contact_matching import MatchOutcome, SuggestedMatchRecord
from patron.core.contact_record import ContactRecord
from patron.core.csv_rows import CsvFile, read_csv
from patron.core.import_targets import ImportTarget, offered_target, offered_targets
from patron.core.permissions import CONTACT_IMPORT

if TYPE_CHECKING:
    from patron.core.crm import Crm


@dataclass(frozen=True)
class ImportedRow:
    """One row the import took, with the Contact it found or created."""

    line: int
    contact: ContactRecord
    outcome: MatchOutcome


@dataclass(frozen=True)
class FailedRow:
    line: int
    reason: str


@dataclass(frozen=True)
class ImportReport:
    """What an import did, or in a dry run would do, row by row.

    A new Contact that resembles an existing one is in `new_contacts`, and its Suggested
    matches are in `suggested_matches`. A row whose Contact already existed is in
    `matched_contacts` and leaves that Contact as it was.
    """

    new_contacts: list[ImportedRow]
    matched_contacts: list[ImportedRow]
    suggested_matches: list[SuggestedMatchRecord]
    failed_rows: list[FailedRow]


class ImportOperations:
    """Operations that bring the rows of a CSV file in through an import target."""

    # `Crm` supplies these two.
    require: Callable[[str], None]
    suggested_matches: Callable[[], list[SuggestedMatchRecord]]

    def import_targets(self) -> list[ImportTarget]:
        self.require(CONTACT_IMPORT)
        return offered_targets()

    def import_fields(self, target: str) -> dict[str, str]:
        """Return each field a column may map to, with its label, in the order pages show them."""
        self.require(CONTACT_IMPORT)
        return offered_target(target).fields(self._as_crm())

    def dry_run_import(self, target: str, text: str, mapping: Sequence[str]) -> ImportReport:
        """Show what importing the CSV text would do, and write nothing.

        `mapping` names the field each column maps to, in column order. An empty name skips
        the column.

        Raises:
            ValidationError: the file is empty, or the mapping cannot work.
        """
        self.require(CONTACT_IMPORT)
        with transaction.atomic():
            report = self._import(target, text, mapping)
            transaction.set_rollback(True)
        return report

    def confirm_import(self, target: str, text: str, mapping: Sequence[str]) -> ImportReport:
        """Import the CSV text as `dry_run_import` describes, and return what it did.

        Every row goes in one transaction, so a crash part way leaves nothing half imported.
        That transaction holds the matching lock, so other matching waits until it ends.
        """
        self.require(CONTACT_IMPORT)
        with transaction.atomic():
            return self._import(target, text, mapping)

    def _import(self, target_name: str, text: str, mapping: Sequence[str]) -> ImportReport:
        target = offered_target(target_name)
        csv_file = read_csv(text)
        _check_mapping(csv_file, mapping, target.fields(self._as_crm()), target.required_fields)
        imported, failed = [], []
        for row in csv_file.rows:
            if row.problem:
                failed.append(FailedRow(row.line, row.problem))
                continue
            values = {
                name: value
                for name, value in zip(mapping, row.cells, strict=True)
                if name and value
            }
            try:
                # A savepoint per row, so a row that fails in the database spoils no other.
                with transaction.atomic():
                    result = target.import_row(self._as_crm(), values)
            except ValidationError as error:
                failed.append(FailedRow(row.line, _reason(error)))
                continue
            imported.append(ImportedRow(row.line, result.contact, result.outcome))
        return self._report(imported, failed)

    def _report(self, imported: list[ImportedRow], failed: list[FailedRow]) -> ImportReport:
        new_contacts = [row for row in imported if row.outcome != MatchOutcome.MATCHED]
        matched_contacts = [row for row in imported if row.outcome == MatchOutcome.MATCHED]
        new_ids = {row.contact.id for row in new_contacts}
        matches = [match for match in self.suggested_matches() if match.contact.id in new_ids]
        return ImportReport(new_contacts, matched_contacts, matches, failed)

    def _as_crm(self) -> Crm:
        """This object, typed as the `Crm` it is mixed into, for the import target to use."""
        return self  # type: ignore[return-value]


def _check_mapping(
    csv_file: CsvFile, mapping: Sequence[str], fields: dict[str, str], required: Sequence[str]
) -> None:
    """Refuse a mapping that cannot work, before any row is imported."""
    columns = len(csv_file.header)
    if len(mapping) != columns:
        raise ValidationError(f"Choose a field, or skip, for each of the {columns} columns.")
    mapped = [name for name in mapping if name]
    unknown = sorted(set(mapped) - set(fields))
    if unknown:
        raise ValidationError(f"These are not fields you can import: {', '.join(unknown)}.")
    repeated = [fields[name] for name, count in Counter(mapped).items() if count > 1]
    if repeated:
        raise ValidationError(f"Map each field to one column at most: {', '.join(repeated)}.")
    missing = [fields[name] for name in required if name not in mapped]
    if missing:
        raise ValidationError(f"Map a column to {', '.join(missing)}.")


def _reason(error: ValidationError) -> str:
    """Say why a row failed, naming each field whose value was refused."""
    if not hasattr(error, "error_dict"):
        return " ".join(error.messages)
    return " ".join(
        " ".join(messages) if field == NON_FIELD_ERRORS else f"{field}: {' '.join(messages)}"
        for field, messages in error.message_dict.items()
    )
