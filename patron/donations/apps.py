"""Django app configuration for the Donations plugin."""

from __future__ import annotations

from django.apps import AppConfig


class DonationsConfig(AppConfig):
    """Patron ships Donations, so it loads before an Admin installs it."""

    name = "patron.donations"
    label = "donations"

    # The audit triggers record every write to these models (ADR 0007). A reader sees their
    # rows in a Contact's history only with the Permission beside each one.
    audited_models = dict.fromkeys(("Donation", "CorporateOrLaborDonor"), "donations:donation.read")

    def ready(self) -> None:
        # Imported here: the plugin's modules use models, which Django loads before `ready()`.
        from patron.donations.commands import (
            ContactDonations,
            DonationRefunds,
            GetDonation,
            IsCorporateOrLaborDonor,
            MarkCorporateOrLaborDonor,
            RecordDonation,
        )
        from patron.donations.contact_handlers import keep_donations, move_donations
        from patron.donations.donation_import import DONATIONS_TARGET
        from patron.donations.giving_figures import GIVING_FIGURES
        from patron.donations.pages import DONATIONS_PANEL
        from patron.donations.refunds_and_voids import RecordRefund, VoidDonation
        from patron.plugin_contract import (
            register_command,
            register_erase_handler,
            register_import_target,
            register_key_figure,
            register_merge_handler,
            register_panel,
        )

        register_merge_handler("donations", move_donations)
        register_erase_handler("donations", keep_donations)
        register_command("donations", RecordDonation)
        register_command("donations", ContactDonations)
        register_command("donations", GetDonation)
        register_command("donations", DonationRefunds)
        register_command("donations", RecordRefund)
        register_command("donations", VoidDonation)
        register_command("donations", MarkCorporateOrLaborDonor)
        register_command("donations", IsCorporateOrLaborDonor)
        register_panel("donations", DONATIONS_PANEL)
        register_import_target("donations", DONATIONS_TARGET)
        for figure in GIVING_FIGURES:
            register_key_figure("donations", figure)
