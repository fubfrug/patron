"""The pages where an Admin imports a CSV file: upload it, map its columns, dry-run, confirm.

The uploaded file and the mapping wait in the session between steps. Each dry run gets a new
token, which its Confirm button sends back. Confirming imports only the dry run the Admin is
looking at, so a Confirm left open in another tab can't import a newer file.
"""

from __future__ import annotations

import re
import secrets

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from patron.core.crm import Crm
from patron.core.crm_form_errors import save_or_add_errors
from patron.core.csv_import import ImportAlreadyConfirmedError, ImportReport
from patron.core.csv_rows import MAX_FILE_SIZE, TOO_LARGE, read_csv
from patron.core.permissions import CONTACT_IMPORT, PermissionDeniedError

# Where the pending import waits between steps: its target, file text, and mapping.
SESSION_KEY = "csv_import"

SKIP = ("", "Skip this column")

ALREADY_IMPORTED = "That dry run was already confirmed, so its file is already imported."

STALE_DRY_RUN = (
    "That dry run is out of date: a newer one replaced it. Upload the file again to import it."
)


class UploadForm(forms.Form):
    target = forms.ChoiceField(label="Import as")
    file = forms.FileField(label="CSV file")

    def __init__(self, targets: dict[str, str], *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.fields["target"].choices = list(targets.items())

    def clean_file(self) -> str:
        """Return the file's text. Excel and Google Sheets both save UTF-8."""
        upload = self.cleaned_data["file"]
        if upload.size > MAX_FILE_SIZE:
            raise ValidationError(TOO_LARGE)
        try:
            return upload.read().decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValidationError("Save the file as CSV in UTF-8, then upload it again.") from error


class MappingForm(forms.Form):
    """One choice per column of the file: the field it maps to, or skip."""

    def __init__(self, header: list[str], fields: dict[str, str], *args: object, **kwargs: object):
        super().__init__(*args, **kwargs)
        choices = [SKIP, *fields.items()]
        for index, column in enumerate(header):
            self.fields[f"column_{index}"] = forms.ChoiceField(
                label=column or f"Column {index + 1}",
                choices=choices,
                required=False,
                initial=_guess_field(column, fields),
            )

    def mapping(self) -> list[str]:
        return [self.cleaned_data[name] for name in self.fields]


@login_required
def upload_page(request: HttpRequest) -> HttpResponse:
    """Take the file, then ask how its columns map to fields."""
    crm = Crm(request.user)
    form = _upload_form(crm, request.POST or None, request.FILES or None)
    if not form.is_valid():
        return _render_upload(request, form)
    pending = {"target": form.cleaned_data["target"], "text": form.cleaned_data["file"]}
    try:
        mapping_form = _mapping_form(crm, pending)
    except ValidationError as error:
        form.add_error("file", error)
        return _render_upload(request, form)
    request.session[SESSION_KEY] = pending
    return _render_mapping(request, mapping_form)


@login_required
@require_POST
def dry_run_page(request: HttpRequest) -> HttpResponse:
    """Show what the import would do with this mapping, and offer to confirm it."""
    pending = request.session.get(SESSION_KEY)
    if pending is None:
        return redirect("csv_import")
    crm = Crm(request.user)
    form = _mapping_form(crm, pending, request.POST)
    report = save_or_add_errors(
        form, lambda data: crm.dry_run_import(pending["target"], pending["text"], form.mapping())
    )
    if report is None:
        return _render_mapping(request, form)
    dry_run_token = secrets.token_urlsafe()
    request.session[SESSION_KEY] = {**pending, "mapping": form.mapping(), "token": dry_run_token}
    return _render_report(request, report, dry_run_token=dry_run_token)


@login_required
@require_POST
def confirm_page(request: HttpRequest) -> HttpResponse:
    """Import what the last dry run showed. With no dry run waiting, start again.

    A field can stop being importable after the dry run, such as when an Admin makes it
    Sensitive. The refusal then shows on the mapping page, and nothing is imported.
    """
    pending = request.session.get(SESSION_KEY)
    if pending is None or "token" not in pending:
        return redirect("csv_import")
    crm = Crm(request.user)
    if not secrets.compare_digest(request.POST.get("dry_run", ""), pending["token"]):
        return _render_upload(request, _upload_form(crm), STALE_DRY_RUN)
    try:
        report = crm.confirm_import(
            pending["target"], pending["text"], pending["mapping"], dry_run_token=pending["token"]
        )
    except ImportAlreadyConfirmedError:
        request.session.pop(SESSION_KEY, None)
        return _render_upload(request, _upload_form(crm), ALREADY_IMPORTED)
    except ValidationError as error:
        columns = {f"column_{index}": name for index, name in enumerate(pending["mapping"])}
        form = _mapping_form(crm, pending, columns)
        form.is_valid()
        form.add_error(None, error)
        return _render_mapping(request, form)
    del request.session[SESSION_KEY]
    return _render_report(request, report)


def _upload_form(crm: Crm, *data: object) -> UploadForm:
    """The upload form, offering each import target the actor may import."""
    targets = {target.name: target.label for target in crm.import_targets()}
    if not targets:
        raise PermissionDeniedError(CONTACT_IMPORT)
    return UploadForm(targets, *data)


def _render_upload(request: HttpRequest, form: UploadForm, error: str = "") -> HttpResponse:
    return render(request, "core/csv_import_upload.html", {"form": form, "error": error})


def _mapping_form(crm: Crm, pending: dict[str, str], data: object = None) -> MappingForm:
    header = read_csv(pending["text"]).header
    return MappingForm(header, crm.import_fields(pending["target"]), data)


def _render_mapping(request: HttpRequest, form: MappingForm) -> HttpResponse:
    return render(request, "core/csv_import_mapping.html", {"form": form})


def _render_report(
    request: HttpRequest, report: ImportReport, dry_run_token: str = ""
) -> HttpResponse:
    """Show a dry run, whose Confirm button sends its token, or with no token, a done import."""
    context = {"report": report, "confirmed": not dry_run_token, "dry_run_token": dry_run_token}
    return render(request, "core/csv_import_report.html", context)


def _guess_field(column: str, fields: dict[str, str]) -> str:
    """Pick the field whose name or label matches the column heading, ignoring case and spacing."""
    heading = _comparable(column)
    for name, label in fields.items():
        if heading in (_comparable(name), _comparable(label)):
            return name
    return ""


def _comparable(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())
