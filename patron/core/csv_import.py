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
from typing import TYPE_CHECKING, cast

from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db import IntegrityError, transaction

from patron.core.audit_actor import audited_transaction
from patron.core.contact_matching import MatchOutcome, SuggestedMatchRecord
from patron.core.contact_record import ContactRecord
from patron.core.csv_rows import CsvFile, CsvRow, read_csv
from patron.core.import_targets import (
    CONTACTS_TARGET,
    ImportTarget,
    offered_target,
    permitted_targets,
)
from patron.core.models import ConfirmedImport
from patron.core.permissions import CONTACT_IMPORT

if TYPE_CHECKING:
    from patron.core.crm import Crm


@dataclass(frozen=True)
class ImportedRow:
    """One row the import took, with the Contact it found or created.

    `summary` describes the record a plugin target created, and is blank for a Contacts row.
    """

    line: int
    contact: ContactRecord
    outcome: MatchOutcome
    summary: str = ""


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

    A plugin target's rows are also in `new_records`, each with the record it created, and
    `records_label` names those records, such as "Donations". A Contacts import leaves both
    empty.
    """

    records_label: str
    new_records: list[ImportedRow]
    new_contacts: list[ImportedRow]
    matched_contacts: list[ImportedRow]
    suggested_matches: list[SuggestedMatchRecord]
    failed_rows: list[FailedRow]


class ImportAlreadyConfirmedError(Exception):
    """The dry run was already confirmed, so its file already imported."""


class ImportOperations:
    """Operations that bring the rows of a CSV file in through an import target."""

    # `Crm` supplies these four.
    _audit_actor: str
    require: Callable[[str], None]
    permissions: Callable[[], frozenset[str]]
    suggested_matches: Callable[..., list[SuggestedMatchRecord]]

    def import_targets(self) -> list[ImportTarget]:
        """Return the offered targets whose Permission the actor holds."""
        return permitted_targets(self.permissions())

    def import_fields(self, target: str) -> dict[str, str]:
        """Return each field a column may map to, with its label, in the order pages show them."""
        import_target = self._permitted_target(target)
        return import_target.fields(cast("Crm", self))

    def dry_run_import(self, target: str, text: str, mapping: Sequence[str]) -> ImportReport:
        """Show what importing the CSV text would do, and write nothing.

        `mapping` names the field each column maps to, in column order. An empty name skips
        the column.

        Raises:
            ValidationError: the file is empty, or the mapping cannot work.
        """
        import_target = self._permitted_target(target)
        with transaction.atomic():
            report = self._import(import_target, text, mapping)
            transaction.set_rollback(True)
        return report

    def confirm_import(
        self, target: str, text: str, mapping: Sequence[str], *, dry_run_token: str
    ) -> ImportReport:
        """Import the CSV text as `dry_run_import` describes, and return what it did.

        Every row goes in one transaction, so a crash part way leaves nothing half imported.
        That transaction holds the matching lock, so other matching waits until it ends.

        Raises:
            ImportAlreadyConfirmedError: an import already confirmed this dry run.
        """
        import_target = self._permitted_target(target)
        with audited_transaction(self._audit_actor):
            _spend_dry_run(dry_run_token)
            return self._import(import_target, text, mapping)

    def _permitted_target(self, name: str) -> ImportTarget:
        """Find the offered target, and check that the actor may import it."""
        target = offered_target(name)
        self.require(CONTACT_IMPORT)
        self.require(target.permission)
        return target

    def _import(self, target: ImportTarget, text: str, mapping: Sequence[str]) -> ImportReport:
        crm = cast("Crm", self)
        csv_file = read_csv(text)
        _check_mapping(csv_file, mapping, target.fields(crm), target.required_fields)
        imported, failed = [], []
        for row in csv_file.rows:
            result = _import_row(crm, target, mapping, row)
            (imported if isinstance(result, ImportedRow) else failed).append(result)
        return self._report(target, imported, failed)

    def _report(
        self, target: ImportTarget, imported: list[ImportedRow], failed: list[FailedRow]
    ) -> ImportReport:
        records_label = "" if target is CONTACTS_TARGET else target.label
        new_records = imported if records_label else []
        new_contacts = [row for row in imported if row.outcome != MatchOutcome.MATCHED]
        matched_contacts = [row for row in imported if row.outcome == MatchOutcome.MATCHED]
        new_ids = [row.contact.id for row in new_contacts]
        matches = self.suggested_matches(contact_ids=new_ids)
        return ImportReport(
            records_label, new_records, new_contacts, matched_contacts, matches, failed
        )


def _spend_dry_run(dry_run_token: str) -> None:
    """Record that this dry run is confirmed. A concurrent Confirm waits here for the first."""
    try:
        with transaction.atomic():
            ConfirmedImport.objects.create(dry_run_token=dry_run_token)
    except IntegrityError as error:
        raise ImportAlreadyConfirmedError from error


def _import_row(
    crm: Crm, target: ImportTarget, mapping: Sequence[str], row: CsvRow
) -> ImportedRow | FailedRow:
    """Import one row in its own savepoint, so a row that fails spoils no other."""
    if row.problem:
        return FailedRow(row.line, row.problem)
    values = {name: value for name, value in zip(mapping, row.cells, strict=True) if name and value}
    try:
        with transaction.atomic():
            record = target.import_row(crm, values)
    except ValidationError as error:
        return FailedRow(row.line, _reason(error))
    return ImportedRow(row.line, record.match.contact, record.match.outcome, record.summary)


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
    unwritable = [name for name in required if name not in fields]
    if unwritable:
        names = ", ".join(unwritable)
        raise ValidationError(f"Every row needs {names}, which you may not write.")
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
