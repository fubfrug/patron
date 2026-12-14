"""Django app configuration for the Donations plugin."""

from __future__ import annotations

from django.apps import AppConfig


class DonationsConfig(AppConfig):
    """Patron ships Donations, so it loads before an Admin installs it."""

    name = "patron.donations"
    label = "donations"

    # The audit triggers record every write to these models (ADR 0007). A reader sees their
    # rows in a Contact's history only with the Permission beside each one.
    audited_models = dict.fromkeys(
        ("Donation", "CorporateOrLaborDonor", "DepositBatch"), "donations:donation.read"
    )

    def ready(self) -> None:
        # Imported here: the plugin's modules use models, which Django loads before `ready()`.
        from patron.donations.commands import (
            DONATION_READ,
            ContactDonations,
            DonationRefunds,
            GetDonation,
            IsCorporateOrLaborDonor,
            MarkCorporateOrLaborDonor,
            RecordDonation,
            RecordJointCheck,
        )
        from patron.donations.contact_handlers import keep_donations, move_donations
        from patron.donations.deposit_batch_commands import (
            AddToDepositBatch,
            CreateDepositBatch,
            DepositBatchDetails,
            DepositBatchDonations,
            DepositBatches,
            RemoveFromDepositBatch,
            UnbatchedDonations,
        )
        from patron.donations.donation_import import DONATIONS_TARGET
        from patron.donations.giving_figures import GIVING_FIGURES
        from patron.donations.pages import DONATIONS_PANEL
        from patron.donations.refunds_and_voids import RecordRefund, VoidDonation
        from patron.plugin_contract import (
            MenuPage,
            register_command,
            register_erase_handler,
            register_import_target,
            register_key_figure,
            register_menu_page,
            register_merge_handler,
            register_panel,
        )

        register_merge_handler("donations", move_donations)
        register_erase_handler("donations", keep_donations)
        for command in (
            RecordDonation,
            RecordJointCheck,
            ContactDonations,
            GetDonation,
            DonationRefunds,
            RecordRefund,
            VoidDonation,
            MarkCorporateOrLaborDonor,
            IsCorporateOrLaborDonor,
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
        register_import_target("donations", DONATIONS_TARGET)
        register_menu_page(
            "donations",
            MenuPage(
                "Deposit batches",
                "donations:deposit_batches",
                icon="landmark",
                group="Donations",
                permission=DONATION_READ,
            ),
        )
        for figure in GIVING_FIGURES:
            register_key_figure("donations", figure)
