"""Django app configuration for the Donations plugin."""

from __future__ import annotations

from django.apps import AppConfig


class DonationsConfig(AppConfig):
    """Patron ships Donations, so it loads before an Admin installs it."""

    name = "patron.donations"
    label = "donations"

    # The audit triggers record every write to these models (ADR 0007). A reader sees their
    # rows in a Contact's history only with the Permission beside each one.
    audited_models = {
        "Donation": "donations:donation.read",
        "DepositBatch": "donations:donation.read",
    }

    def ready(self) -> None:
        # Imported here: the plugin's modules use models, which Django loads before `ready()`.
        from patron.donations.commands import ContactDonations, RecordDonation, RecordJointCheck
        from patron.donations.deposit_batch_commands import (
            AddToDepositBatch,
            CreateDepositBatch,
            DepositBatchDetails,
            DepositBatchDonations,
            DepositBatches,
            RemoveFromDepositBatch,
            UnbatchedDonations,
        )
        from patron.donations.giving_figures import GIVING_FIGURES
        from patron.donations.pages import DONATIONS_PANEL
        from patron.plugin_contract import (
            MenuPage,
            register_command,
            register_key_figure,
            register_menu_page,
            register_panel,
        )

        for command in (
            RecordDonation,
            RecordJointCheck,
            ContactDonations,
            CreateDepositBatch,
            AddToDepositBatch,
            RemoveFromDepositBatch,
            DepositBatches,
            DepositBatchDetails,
            DepositBatchDonations,
            UnbatchedDonations,
        ):
            register_command("donations", command)
        register_panel("donations", DONATIONS_PANEL)
        register_menu_page(
            "donations",
            MenuPage(
                "Deposit batches",
                "donations:deposit_batches",
                icon="landmark",
                group="Donations",
                permission="donations:donation.read",
            ),
        )
        for figure in GIVING_FIGURES:
            register_key_figure("donations", figure)
