"""Seam 1: each CSV dry run imports at most once, even when two Confirms arrive together.

A test runs in one transaction, so it can't send a second Confirm at the same time. The last
test instead confirms, then asks a second connection to record the same dry run. That insert
waits on the test's uncommitted row, so a concurrent Confirm waits, then is refused.
"""

from __future__ import annotations

import psycopg
import pytest
from django.db import connection

from patron.core.crm import Crm
from patron.core.csv_import import ImportAlreadyConfirmedError
from patron.core.models import Contact

SHEET = "Name\nJim Lee\n"


def test_a_dry_run_confirmed_twice_imports_once(admin_crm: Crm) -> None:
    admin_crm.confirm_import("contacts", SHEET, ["name"], dry_run_token="only")

    with pytest.raises(ImportAlreadyConfirmedError):
        admin_crm.confirm_import("contacts", SHEET, ["name"], dry_run_token="only")

    assert Contact.objects.filter(name="Jim Lee").count() == 1


def test_two_dry_runs_of_the_same_file_each_import(admin_crm: Crm) -> None:
    admin_crm.confirm_import("contacts", SHEET, ["name"], dry_run_token="first")
    admin_crm.confirm_import("contacts", SHEET, ["name"], dry_run_token="second")

    assert Contact.objects.filter(name="Jim Lee").count() == 2


def test_a_concurrent_confirm_of_the_same_dry_run_waits_for_the_first(admin_crm: Crm) -> None:
    admin_crm.confirm_import("contacts", SHEET, ["name"], dry_run_token="only")

    settings = connection.settings_dict
    with psycopg.connect(
        host=settings["HOST"],
        port=settings["PORT"],
        dbname=settings["NAME"],
        user=settings["USER"],
        password=settings["PASSWORD"],
        autocommit=True,
    ) as other:
        other.execute("SET lock_timeout = '200ms'")
        with pytest.raises(psycopg.errors.LockNotAvailable):
            other.execute("INSERT INTO confirmed_imports (dry_run_token) VALUES ('only')")
