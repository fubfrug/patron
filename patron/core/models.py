"""Database tables of the CRM core.

Write to these tables only through `Crm`. PostgreSQL triggers (ADR 0007) refuse a write that
has no audit actor, so a direct `save()` or `update()` fails.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F
from django.db.models.functions import Greatest, Least, Lower
from django.utils import timezone

from patron.core.contact_keys import email_key, name_key, phone_key, zip_key
from patron.core.permissions import refuse_unknown_permissions


class Contact(models.Model):
    """A person or organization the organization keeps a record of."""

    class Kind(models.TextChoices):
        PERSON = "person", "Person"
        ORGANIZATION = "organization", "Organization"

    class ContactMethod(models.TextChoices):
        EMAIL = "email", "Email"
        PHONE = "phone", "Phone"
        MAIL = "mail", "Mail"

    kind = models.CharField(max_length=20, choices=Kind.choices)
    name = models.CharField(max_length=200)
    preferred_name = models.CharField(max_length=200, blank=True)
    form_of_address = models.CharField(
        max_length=200, blank=True, help_text='How to greet them, such as "Judge Ortega".'
    )
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    street_address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    preferred_contact_method = models.CharField(
        max_length=20, choices=ContactMethod.choices, blank=True
    )
    do_not_contact = models.BooleanField(default=False)
    custom_values = models.JSONField(
        default=dict,
        db_default=models.Value({}, output_field=models.JSONField()),
        blank=True,
        help_text="Each custom field's value, keyed by its name.",
    )

    class Meta:
        db_table = "contacts"
        # Matching looks Contacts up by these keys for every donation that arrives.
        indexes = [
            models.Index(email_key(F("email")), name="idx_contacts_email_key"),
            models.Index(
                name_key(F("name")), zip_key(F("postal_code")), name="idx_contacts_name_zip_key"
            ),
            models.Index(phone_key(F("phone")), name="idx_contacts_phone_key"),
        ]

    def __str__(self) -> str:
        return self.name


def tag_name_key() -> Lower:
    """The value two tag names share when they are the same tag, whatever their letter case."""
    return Lower("name")


class Tag(models.Model):
    """A label staff put on a Contact to group it, such as "Precinct chair".

    A Contact holds each tag once, whatever its letter case.
    """

    contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="tags")
    name = models.CharField(max_length=100)

    class Meta:
        db_table = "contact_tags"
        constraints = [
            models.UniqueConstraint(
                "contact", tag_name_key(), name="uniq_contact_tags_contact_name"
            )
        ]

    def __str__(self) -> str:
        return self.name


class Relationship(models.Model):
    """A link between two Contacts: `related_contact` is `contact`'s spouse, employer, and so on.

    Two Contacts hold at most one Relationship of each kind, in either direction.
    """

    class Kind(models.TextChoices):
        SPOUSE = "spouse", "Spouse"
        EMPLOYER = "employer", "Employer"
        HOUSEHOLD = "household", "Household member"

    # What the related Contact's page calls `contact`, for the kinds that read differently
    # from that side. Every other kind reads the same from both sides.
    RECIPROCAL_LABELS = {Kind.EMPLOYER: "Employee"}

    contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    related_contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="+")

    @staticmethod
    def involving(contact_id: int) -> models.Q:
        """Match the Relationships that have the Contact on either side."""
        return models.Q(contact_id=contact_id) | models.Q(related_contact_id=contact_id)

    class Meta:
        db_table = "relationships"
        constraints = [
            models.UniqueConstraint(
                Least("contact", "related_contact"),
                Greatest("contact", "related_contact"),
                "kind",
                name="uniq_relationships_pair_kind",
                violation_error_message="These Contacts already have this relationship.",
            ),
            models.CheckConstraint(
                condition=~models.Q(contact=models.F("related_contact")),
                name="relationships_not_to_self",
                violation_error_message="A Contact cannot have a relationship with itself.",
            ),
        ]


class ContactMerge(models.Model):
    """The tombstone a merge leaves: the absorbed Contact's id now leads to the kept Contact.

    `absorbed_contact_id` is a plain number, because the absorbed Contact no longer exists.
    When a kept Contact is later absorbed in turn, its tombstones move to the new kept
    Contact, so every lookup takes one step.
    """

    absorbed_contact_id = models.BigIntegerField(unique=True)
    kept_contact = models.ForeignKey(Contact, on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "contact_merges"


class ContactErasure(models.Model):
    """The record an erasure leaves: what was erased from one Contact. Its audit row says when.

    It holds field names, counts, and column names, never the erased content. Inserting it
    makes the database blank the columns `audit_redactions` names in the earlier audit rows of
    the Contact and of each Contact it absorbed (migration 0023).
    """

    contact = models.ForeignKey(Contact, on_delete=models.PROTECT, related_name="+")
    erased_fields = ArrayField(
        models.CharField(max_length=100),
        help_text="The Contact fields, core and custom, that held a value.",
    )
    notes_erased = models.PositiveIntegerField(help_text="Standard notes only.")
    sensitive_notes_erased = models.PositiveIntegerField()
    tags_erased = models.PositiveIntegerField()
    relationships_erased = models.PositiveIntegerField()
    plugins = ArrayField(
        models.CharField(max_length=100), help_text="The plugins whose erase handler ran."
    )
    audit_redactions = models.JSONField(
        help_text=(
            'Each audited table\'s redaction, as {"columns": [...], "contact_columns": [...]}. '
            "`contact_columns` name the change keys that also tie a row to the Contact."
        )
    )

    class Meta:
        db_table = "contact_erasures"


class SuggestedMatch(models.Model):
    """A pair of Contacts the system thinks are the same, waiting for staff to confirm or reject.

    `contact` is the Contact `find_or_suggest` created, and `matched_contact` the existing one
    it resembles. A pair has at most one row, whichever way round. A rejected row stays, so the
    pair is never suggested again. Confirming merges the pair, and the merge deletes the row.
    """

    class Reason(models.TextChoices):
        EMAIL = "email", "Same email"
        NAME_AND_ZIP = "name_and_zip", "Same name and ZIP"
        PHONE = "phone", "Same phone"

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for staff"
        REJECTED = "rejected", "Rejected"

    contact = models.ForeignKey(Contact, on_delete=models.PROTECT, related_name="+")
    matched_contact = models.ForeignKey(Contact, on_delete=models.PROTECT, related_name="+")
    reason = models.CharField(max_length=20, choices=Reason.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    suggested_at = models.DateTimeField(default=timezone.now)

    @staticmethod
    def involving(contact_id: int) -> models.Q:
        """Match the Suggested matches that have the Contact on either side."""
        return models.Q(contact_id=contact_id) | models.Q(matched_contact_id=contact_id)

    class Meta:
        db_table = "suggested_matches"
        constraints = [
            models.UniqueConstraint(
                Least("contact", "matched_contact"),
                Greatest("contact", "matched_contact"),
                name="uniq_suggested_matches_pair",
            ),
            models.CheckConstraint(
                condition=~models.Q(contact=models.F("matched_contact")),
                name="suggested_matches_not_to_self",
            ),
        ]


class Note(models.Model):
    """A dated note about a Contact, kept with its author.

    `Crm` offers no way to change a note, so adding one never changes an older one. A
    Sensitive note is left out for any reader without `core:contact.read_sensitive`.
    """

    contact = models.ForeignKey(Contact, on_delete=models.PROTECT, related_name="+")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    written_at = models.DateTimeField(default=timezone.now)
    text = models.TextField()
    is_sensitive = models.BooleanField(default=False)

    class Meta:
        db_table = "notes"
        indexes = [
            models.Index(fields=["contact", "-written_at"], name="idx_notes_contact_written")
        ]


class SensitiveField(models.Model):
    """A Contact field an Admin has marked Sensitive. Every field without a row is Standard.

    Reading or writing a Sensitive field needs `core:contact.read_sensitive`.
    """

    field_name = models.CharField(max_length=100, unique=True)

    class Meta:
        db_table = "sensitive_fields"

    def __str__(self) -> str:
        return self.field_name


class CustomField(models.Model):
    """A Contact field an Admin added without code, such as "precinct". It holds text.

    Its `name` is how the rest of Patron refers to it, exactly like a core field's name.
    """

    name = models.CharField(
        max_length=100,
        unique=True,
        validators=[
            RegexValidator(
                r"^[a-z][a-z0-9_]*$",
                "Use lowercase letters, digits, and underscores, starting with a letter.",
            )
        ],
    )
    label = models.CharField(max_length=100)

    class Meta:
        db_table = "custom_fields"

    def __str__(self) -> str:
        return self.label


class LayoutSection(models.Model):
    """One named section of the Contact page for one Contact kind, with its items in order.

    An item is a field or a panel, named as the layout's catalog of offered items names it.
    The layout decides where an item sits; Permissions still decide who sees it.
    """

    contact_kind = models.CharField(max_length=20, choices=Contact.Kind.choices)
    position = models.PositiveIntegerField()
    title = models.CharField(max_length=100)
    item_names = ArrayField(models.CharField(max_length=100), default=list, blank=True)

    class Meta:
        db_table = "layout_sections"
        constraints = [
            models.UniqueConstraint(
                fields=["contact_kind", "position"], name="uniq_layout_sections_kind_position"
            )
        ]

    def __str__(self) -> str:
        return self.title


class KeyFigureRow(models.Model):
    """The Key figures an Admin placed at the top of the Contact page for one Contact kind.

    Each name is a Key figure or a field, as the layout's catalog of offered items names it.
    """

    contact_kind = models.CharField(max_length=20, choices=Contact.Kind.choices, unique=True)
    item_names = ArrayField(models.CharField(max_length=100), default=list, blank=True)

    class Meta:
        db_table = "key_figure_rows"

    def __str__(self) -> str:
        return self.contact_kind


class AuditEntry(models.Model):
    """One row of the audit trail, written only by the PostgreSQL audit trigger.

    The rows double as the future Event log (ADR 0007), so `event_type` values are stable
    names such as `contact.updated`. `contact_id` is a plain number, not a foreign key, so the
    row outlives the Contact it describes.
    """

    sequence = models.BigAutoField(primary_key=True)
    occurred_at = models.DateTimeField()
    actor = models.CharField(max_length=200)
    event_type = models.CharField(max_length=100)
    contact_id = models.BigIntegerField(null=True)
    table_name = models.CharField(max_length=100)
    row_id = models.BigIntegerField()
    changes = models.JSONField(help_text='Each changed column as {"old": ..., "new": ...}.')

    class Meta:
        db_table = "audit_entries"
        indexes = [models.Index(fields=["contact_id"], name="idx_audit_entries_contact_id")]


class Role(models.Model):
    """A named set of Permissions. A preset Role is a read-only template that Admins clone."""

    name = models.CharField(max_length=100, unique=True)
    permissions = ArrayField(models.CharField(max_length=100), default=list, blank=True)
    is_preset = models.BooleanField(default=False)
    plugin = models.CharField(
        max_length=100, blank=True, help_text="The plugin that ships this preset, if any."
    )
    # Upgrade notices follow this link from a preset to the Admin's clones of it.
    cloned_from = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="clones"
    )
    requires_two_step = models.BooleanField(
        default=False,
        help_text="Users who hold this Role must set up two-step sign-in before they continue.",
    )

    class Meta:
        db_table = "roles"

    def clean(self) -> None:
        """Store the Permissions sorted and once each, and refuse one not in the catalogue.

        The catalogue includes installed plugins' Permissions, so it is read from the database
        here, when the Role is cleaned.
        """
        # A top-level import would be circular: the registry reads `InstalledPlugin`.
        from patron.core.plugin_registry import permission_catalogue

        self.permissions = sorted(set(self.permissions))
        refuse_unknown_permissions(self.permissions, permission_catalogue())

    def __str__(self) -> str:
        return self.name


class Group(models.Model):
    """A set of users that holds Roles. Users get Permissions only through Groups.

    A Group with `directory_groups` is managed by the directory: each directory sign-in adds
    or removes the user according to the groups the directory names for them.
    """

    name = models.CharField(max_length=100, unique=True)
    directory_groups = ArrayField(
        models.CharField(max_length=200),
        default=list,
        blank=True,
        help_text="The directory groups whose members belong to this Group.",
    )
    roles = models.ManyToManyField(Role, related_name="groups", blank=True, db_table="group_roles")
    # No reverse accessor: Django's own `User.groups` already takes that name.
    members = models.ManyToManyField(
        settings.AUTH_USER_MODEL, related_name="+", blank=True, db_table="group_members"
    )

    class Meta:
        db_table = "groups"

    def __str__(self) -> str:
        return self.name


class InstalledPlugin(models.Model):
    """A plugin an Admin installed. A disabled plugin keeps its data but grants nothing.

    A plugin with no row here is not installed, even when its package is present.
    """

    name = models.CharField(max_length=100, unique=True)
    enabled = models.BooleanField(default=True)

    class Meta:
        db_table = "installed_plugins"

    def __str__(self) -> str:
        return self.name


class Notice(models.Model):
    """Something an Admin should review, such as a preset Role that gained a Permission."""

    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    dismissed = models.BooleanField(default=False)

    class Meta:
        db_table = "notices"

    def __str__(self) -> str:
        return self.message


class ConfirmedImport(models.Model):
    """A CSV import that ran, named by the token of the dry run it confirmed.

    The import inserts it in its own transaction. A second Confirm of the same dry run then
    breaks the unique constraint, even when both arrive at once, so a file imports once.
    """

    dry_run_token = models.CharField(max_length=100, unique=True)

    class Meta:
        db_table = "confirmed_imports"

    def __str__(self) -> str:
        return self.dry_run_token


class Invitation(models.Model):
    """An Admin's invitation for one email address to create a local account.

    The table keeps only a SHA-256 hash of the link's token, so a copy of the database can't
    be used to accept an invitation. Inviting the same address again replaces the token.
    """

    email = models.EmailField(unique=True)
    token_hash = models.CharField(max_length=64, unique=True)
    invited_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "invitations"

    def __str__(self) -> str:
        return self.email


class ExternalAccount(models.Model):
    """Links a directory identity, by issuer and subject, to the user it signs in as.

    `admitted_by_invitation` records why the account exists. An account admitted only through
    a mapped directory group can't sign in once no mapped group names it any more.
    `requires_two_step` holds the directory's rule that the account must use two-step sign-in.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    issuer = models.CharField(max_length=500)
    subject = models.CharField(max_length=255)
    admitted_by_invitation = models.BooleanField()
    requires_two_step = models.BooleanField(default=False)

    class Meta:
        db_table = "external_accounts"
        constraints = [
            models.UniqueConstraint(
                fields=["issuer", "subject"], name="unique_external_account_identity"
            )
        ]

    def __str__(self) -> str:
        return f"{self.issuer} {self.subject}"
