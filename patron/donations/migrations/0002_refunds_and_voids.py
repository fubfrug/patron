"""Refunds, chargebacks, and voids, and the trigger that refuses to delete a Donation.

A refund or chargeback is a negative row linked to its original Donation. A void sets a reason.
The trigger makes "no path deletes a Donation" hold even for raw SQL, the way the audit trigger
holds for every write (ADR 0007).
"""

from __future__ import annotations

import django.db.models.deletion
from django.db import migrations, models

REFUSE_DELETE = """
CREATE FUNCTION donations_refuse_delete() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'A Donation is never deleted. Void it instead.';
END;
$$;

CREATE TRIGGER donations_refuse_delete
BEFORE DELETE ON donations
FOR EACH ROW EXECUTE FUNCTION donations_refuse_delete();
"""

ALLOW_DELETE = """
DROP TRIGGER donations_refuse_delete ON donations;
DROP FUNCTION donations_refuse_delete();
"""


class Migration(migrations.Migration):
    dependencies = [("donations", "0001_donations")]

    operations = [
        migrations.RemoveConstraint(
            model_name="donation",
            name="donation_amount_more_than_zero",
        ),
        migrations.AddField(
            model_name="donation",
            name="kind",
            field=models.CharField(
                choices=[
                    ("donation", "Donation"),
                    ("refund", "Refund"),
                    ("chargeback", "Chargeback"),
                ],
                default="donation",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="donation",
            name="refund_of",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="refunds",
                to="donations.donation",
            ),
        ),
        migrations.AddField(
            model_name="donation",
            name="void_reason",
            field=models.TextField(blank=True),
        ),
        migrations.AddConstraint(
            model_name="donation",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("kind", "donation"), _negated=True),
                    ("amount__gt", 0),
                    _connector="OR",
                ),
                name="donation_amount_more_than_zero",
                violation_error_message="Enter an amount more than zero.",
            ),
        ),
        migrations.AddConstraint(
            model_name="donation",
            constraint=models.CheckConstraint(
                condition=models.Q(("kind", "donation"), ("amount__lt", 0), _connector="OR"),
                name="refund_amount_less_than_zero",
                violation_error_message="Enter a refund amount more than zero.",
            ),
        ),
        migrations.AddConstraint(
            model_name="donation",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("kind", "donation"), ("refund_of__isnull", True)),
                    models.Q(
                        models.Q(("kind", "donation"), _negated=True), ("refund_of__isnull", False)
                    ),
                    _connector="OR",
                ),
                name="refund_links_its_original",
                violation_error_message="A refund or chargeback needs its original Donation.",
            ),
        ),
        migrations.RunSQL(REFUSE_DELETE, reverse_sql=ALLOW_DELETE),
    ]
