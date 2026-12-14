"""`Crm`: the core's typed interface, obtained for one actor (ADR 0006).

Every core operation goes through a `Crm`. Each one first checks that the actor holds its
Permission. A write then validates its input and runs inside a transaction that names the
actor, so the audit triggers can record who made the change.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import datetime

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models import Min, QuerySet, Value
from django.db.models.functions import Lower

from patron.core import contact_erasure, contact_matching, contact_merge, plugin_lifecycle
from patron.core.access_administration import AccessAdministration
from patron.core.audit_actor import audited_transaction, user_actor
from patron.core.commands import CommandOperations
from patron.core.contact_fields import contact_field_names, set_field_values
from patron.core.contact_matching import MatchOutcome, MatchResult, SuggestedMatchRecord
from patron.core.contact_record import (
    ContactRecord,
    NoteRecord,
    contact_record,
    contact_summary,
    hidden_field_names,
    visible_history,
)
from patron.core.contact_search import contacts_matching
from patron.core.contact_setup import ContactSetupOperations
from patron.core.csv_import import ImportOperations
from patron.core.external_identity import directory_requires_two_step
from patron.core.models import (
    AuditEntry,
    Contact,
    Note,
    Relationship,
    Role,
    SuggestedMatch,
    Tag,
    tag_name_key,
)
from patron.core.permissions import (
    CONTACT_ERASE,
    CONTACT_READ,
    CONTACT_READ_SENSITIVE,
    CONTACT_WRITE,
    PLUGIN_MANAGE,
    PermissionDeniedError,
    permission_prefix,
)
from patron.core.plugin_discovery import DiscoveredPlugin
from patron.core.plugin_lifecycle import PluginStatus
from patron.core.plugin_registry import find_plugin, granting_prefixes
from patron.core.record_lookup import ContactNotFoundError, NotFoundError, find_record

# The audit trigger's event for a new Contact row.
CONTACT_CREATED = "contact.created"

# The fields a search result or a Relationship shows of a Contact, when the reader may see them.
SUMMARY_FIELDS = ("name", "form_of_address", "phone")

# The fields a Suggested match shows of each Contact, when the reader may see them, so staff
# can tell whether the two are the same.
MATCH_FIELDS = ("name", "email", "phone", "street_address", "city", "postal_code")


@dataclass(frozen=True)
class RelatedContact:
    """One Relationship as one Contact's page shows it: the other Contact and what it is to them."""

    relationship_id: int
    label: str
    contact: ContactRecord


class Crm(ContactSetupOperations, ImportOperations, AccessAdministration, CommandOperations):
    """Core operations, each performed as one actor."""

    def __init__(self, actor: User) -> None:
        self._actor = actor
        self._audit_actor = user_actor(actor)

    @property
    def actor(self) -> User:
        """The user or Service account this `Crm` acts as."""
        return self._actor

    def permissions(self) -> frozenset[str]:
        """Return every Permission the actor holds through the Roles of their Groups.

        A Permission of a plugin that is not installed and enabled grants nothing.
        """
        role_permissions = Role.objects.filter(groups__members=self._actor).values_list(
            "permissions", flat=True
        )
        prefixes = granting_prefixes()
        return frozenset(
            name
            for names in role_permissions
            for name in names
            if permission_prefix(name) in prefixes
        )

    def two_step_required(self) -> bool:
        """Return whether the actor must have two-step sign-in.

        An account whose directory requires it, such as LDAP, always must. Anyone else must
        when a Role they hold requires it.
        """
        roles = Role.objects.filter(groups__members=self._actor, requires_two_step=True)
        return roles.exists() or directory_requires_two_step(self._actor)

    def require(self, permission: str) -> None:
        """Raise `PermissionDeniedError` unless the actor holds the Permission (pipeline step 1)."""
        if permission not in self.permissions():
            raise PermissionDeniedError(permission)

    def create_contact(
        self, fields: Mapping[str, object], *, first_note: str = "", note_sensitive: bool = False
    ) -> ContactRecord:
        """Create a Contact, and its first note when there is one, in one transaction.

        If `add_note` refuses the note, the Contact is not created either.
        """
        contact = self._valid_new_contact(fields)
        with audited_transaction(self._audit_actor):
            contact.save()
            if first_note:
                self.add_note(contact.id, first_note, sensitive=note_sensitive)
        return self._record(contact)

    def _valid_new_contact(self, fields: Mapping[str, object]) -> Contact:
        """Check the Permissions and the values for a new Contact, and build it unsaved."""
        self._require_writable(fields)
        contact = Contact()
        set_field_values(contact, fields)
        contact.full_clean()
        return contact

    def find_or_suggest(self, fields: Mapping[str, object]) -> MatchResult:
        """Return the Contact these details belong to, creating one when none clearly does.

        See `contact_matching` for the rules. A new Contact that resembles existing ones comes
        back with outcome suggested, and staff then confirm or reject each Suggested match.
        The details are validated as a new Contact's would be, even when they match. Spaces
        around the email are dropped first, as matching ignores them.
        """
        self.require(CONTACT_READ)
        if "email" in fields:
            fields = {**fields, "email": str(fields["email"] or "").strip()}
        contact = self._valid_new_contact(fields)
        with audited_transaction(self._audit_actor):
            contact_matching.lock_matching()
            found = contact_matching.candidates(fields)
            if found.matched is not None:
                return MatchResult(self._record(found.matched), MatchOutcome.MATCHED)
            contact.save()
            contact_matching.suggest(contact.id, found.suggested)
        outcome = MatchOutcome.SUGGESTED if found.suggested else MatchOutcome.CREATED
        return MatchResult(self._record(contact), outcome)

    def suggested_matches(
        self, *, contact_ids: Collection[int] | None = None
    ) -> list[SuggestedMatchRecord]:
        """Return the Suggested matches waiting for staff, oldest first.

        Given `contact_ids`, return only the matches whose newer Contact is one of them.
        """
        self.require(CONTACT_READ)
        hidden = self._hidden_fields()
        matches = SuggestedMatch.objects.filter(status=SuggestedMatch.Status.PENDING)
        if contact_ids is not None:
            matches = matches.filter(contact_id__in=contact_ids)
        matches = matches.select_related("contact", "matched_contact").order_by(
            "suggested_at", "id"
        )
        return [
            SuggestedMatchRecord(
                match.id,
                contact_summary(match.contact, MATCH_FIELDS, hidden),
                contact_summary(match.matched_contact, MATCH_FIELDS, hidden),
                contact_matching.visible_reason(match, hidden),
            )
            for match in matches
        ]

    def resolve_suggested_match(self, match_id: int, *, confirm: bool) -> None:
        """Confirm a Suggested match, which merges the new Contact into the existing one, or
        reject it, which keeps both and stops the pair being suggested again.

        A match that is no longer waiting raises `NotFoundError`.
        """
        self.require(CONTACT_WRITE)
        pending = SuggestedMatch.objects.filter(status=SuggestedMatch.Status.PENDING)
        with audited_transaction(self._audit_actor):
            # Every merge takes the matching lock first, so while this transaction holds it,
            # no merge can move or delete the match.
            contact_matching.lock_matching()
            match = find_record(pending.select_for_update(), match_id, NotFoundError)
            if confirm:
                self.merge_contacts(match.matched_contact_id, match.contact_id)
                return
            match.status = SuggestedMatch.Status.REJECTED
            match.save(update_fields=["status"])

    def update_contact(self, contact_id: int, changes: Mapping[str, object]) -> ContactRecord:
        """Change the given fields of one Contact and leave the rest as they are."""
        self._require_writable(changes)
        with audited_transaction(self._audit_actor):
            contact = find_record(
                Contact.objects.select_for_update(), contact_id, ContactNotFoundError
            )
            changed_columns = set_field_values(contact, changes)
            contact.full_clean()
            contact.save(update_fields=changed_columns)
        return self._record(contact)

    def get_contact(self, contact_id: int) -> ContactRecord:
        """Return a Contact. The id of a Contact absorbed in a merge returns the kept Contact."""
        self.require(CONTACT_READ)
        contact = Contact.objects.filter(pk=contact_id).first()
        if contact is None:
            kept_id = contact_merge.kept_contact_id(contact_id) or contact_id
            contact = find_record(Contact.objects.all(), kept_id, ContactNotFoundError)
        return self._record(contact)

    def writable_contact_fields(self) -> tuple[str, ...]:
        """Return the Contact fields the actor may set, in the order the pages show them."""
        self.require(CONTACT_WRITE)
        hidden = self._hidden_fields()
        return tuple(name for name in contact_field_names() if name not in hidden)

    def add_note(self, contact_id: int, text: str, *, sensitive: bool = False) -> NoteRecord:
        """Add a note to a Contact, written now by the actor. Older notes stay as they are.

        A Sensitive note also needs `core:contact.read_sensitive`, which covers writing
        Sensitive data as well as reading it.
        """
        self.require(CONTACT_WRITE)
        if sensitive:
            self.require(CONTACT_READ_SENSITIVE)
        contact = find_record(Contact.objects.all(), contact_id, ContactNotFoundError)
        note = Note(contact=contact, author=self._actor, text=text, is_sensitive=sensitive)
        note.full_clean()
        with audited_transaction(self._audit_actor):
            note.save()
        return NoteRecord.from_note(note)

    def _require_writable(self, fields: Mapping[str, object]) -> None:
        """Check that the actor may write these Contact fields, Sensitive ones included."""
        self.require(CONTACT_WRITE)
        _refuse_uneditable_fields(fields)
        hidden = self._hidden_fields()
        if not hidden.isdisjoint(fields):
            raise PermissionDeniedError(CONTACT_READ_SENSITIVE)

    def _hidden_fields(self) -> frozenset[str]:
        return hidden_field_names(can_read_sensitive=self.can_read_sensitive())

    def can_read_sensitive(self) -> bool:
        """Say whether the actor may read, and so also write, Sensitive fields and notes."""
        return CONTACT_READ_SENSITIVE in self.permissions()

    def _record(self, contact: Contact) -> ContactRecord:
        return contact_record(
            contact, contact_field_names(), can_read_sensitive=self.can_read_sensitive()
        )

    def search_contacts(self, query: str) -> list[ContactRecord]:
        """Find Contacts by name, email, phone, or tag. See `contacts_matching` for the rules.

        Each result is a summary without notes. A field the actor may not see is neither
        matched nor shown.
        """
        self.require(CONTACT_READ)
        hidden = self._hidden_fields()
        contacts = contacts_matching(query, hidden)
        return [contact_summary(contact, SUMMARY_FIELDS, hidden) for contact in contacts]

    def contact_history(self, contact_id: int) -> list[AuditEntry]:
        """Return the audit trail of one Contact, oldest first.

        It includes the trail of each Contact this one absorbed in a merge.
        """
        self.require(CONTACT_READ)
        contact_ids = [contact_id, *contact_merge.absorbed_contact_ids(contact_id)]
        history = AuditEntry.objects.filter(contact_id__in=contact_ids).order_by("sequence")
        entries = list(history)
        return visible_history(entries, self.permissions())

    def contact_since(self, contact_id: int) -> datetime | None:
        """Return when the Contact was created, or when the earliest Contact it absorbed was."""
        self.require(CONTACT_READ)
        contact_ids = [contact_id, *contact_merge.absorbed_contact_ids(contact_id)]
        created = AuditEntry.objects.filter(contact_id__in=contact_ids, event_type=CONTACT_CREATED)
        return created.aggregate(earliest=Min("occurred_at"))["earliest"]

    def add_tag(self, contact_id: int, name: str) -> str:
        """Tag a Contact and return the tag's name as stored.

        A tag the Contact already has, in any letter case, stays as it is, and its stored name
        comes back.
        """
        self.require(CONTACT_WRITE)
        tag = Tag(contact_id=contact_id, name=name.strip())
        tag.full_clean(exclude=["contact"], validate_constraints=False)
        with audited_transaction(self._audit_actor):
            contact = find_record(
                Contact.objects.select_for_update(), contact_id, ContactNotFoundError
            )
            existing = _tags_named(contact.id, tag.name).first()
            if existing is not None:
                return existing.name
            tag.save()
        return tag.name

    def remove_tag(self, contact_id: int, name: str) -> None:
        """Take a tag off a Contact, matching its name in any letter case."""
        self.require(CONTACT_WRITE)
        with audited_transaction(self._audit_actor):
            contact = find_record(
                Contact.objects.select_for_update(), contact_id, ContactNotFoundError
            )
            _tags_named(contact.id, name.strip()).delete()

    def contact_tags(self, contact_id: int) -> list[str]:
        """Return the names of a Contact's tags in alphabetical order, ignoring letter case."""
        self.require(CONTACT_READ)
        tags = Tag.objects.filter(contact_id=contact_id).order_by(tag_name_key())
        return list(tags.values_list("name", flat=True))

    def add_relationship(
        self, contact_id: int, kind: str, related_contact_id: int
    ) -> RelatedContact:
        """Record that the related Contact is the Contact's `kind`, such as its employer.

        Returns the new Relationship as the Contact's page shows it.
        """
        self.require(CONTACT_WRITE)
        relationship = Relationship(
            contact_id=contact_id, kind=kind, related_contact_id=related_contact_id
        )
        with audited_transaction(self._audit_actor):
            _lock_contacts(contact_id, related_contact_id)
            relationship.full_clean()
            relationship.save()
        return _as_seen_from(contact_id, relationship, self._hidden_fields())

    def remove_relationship(self, contact_id: int, relationship_id: int) -> None:
        """Remove one of a Contact's Relationships, from whichever side it was recorded."""
        self.require(CONTACT_WRITE)
        relationships = Relationship.objects.filter(Relationship.involving(contact_id))
        with audited_transaction(self._audit_actor):
            find_record(relationships, relationship_id, NotFoundError).delete()

    def contact_relationships(self, contact_id: int) -> list[RelatedContact]:
        """Return a Contact's Relationships from either side, sorted by label, then name."""
        self.require(CONTACT_READ)
        hidden = self._hidden_fields()
        relationships = Relationship.objects.filter(
            Relationship.involving(contact_id)
        ).select_related("contact", "related_contact")
        links = [_as_seen_from(contact_id, relationship, hidden) for relationship in relationships]
        return sorted(links, key=lambda link: (link.label, link.contact.heading))

    def merge_contacts(self, kept_id: int, absorbed_id: int) -> None:
        """Merge a duplicate: the kept Contact takes every record of the absorbed Contact.

        The absorbed Contact is deleted, and its id then leads to the kept Contact. Every step
        happens in one transaction, so a plugin's failure, `MergeFailedError`, changes nothing.
        """
        self.require(CONTACT_WRITE)
        if kept_id == absorbed_id:
            raise ValidationError("Choose two different Contacts to merge.")
        with audited_transaction(self._audit_actor):
            contact_matching.lock_matching()
            _lock_contacts(kept_id, absorbed_id)
            contact_merge.move_records(kept_id, absorbed_id)

    def erase_contact(self, contact_id: int) -> None:
        """Honor a request to be forgotten: erase the Contact's personal details.

        The core keeps the name and mailing address, and each plugin keeps what the law
        requires. A `ContactErasure` record, and its audit row, show what was erased and when.
        Every step happens in one transaction, so a plugin's failure, `EraseFailedError`,
        changes nothing.
        """
        self.require(CONTACT_ERASE)
        with audited_transaction(self._audit_actor):
            _lock_contacts(contact_id)
            contact_erasure.erase_records(contact_id)

    def list_plugins(self) -> list[PluginStatus]:
        self.require(PLUGIN_MANAGE)
        return plugin_lifecycle.plugin_statuses()

    def get_plugin(self, name: str) -> PluginStatus:
        self.require(PLUGIN_MANAGE)
        statuses = plugin_lifecycle.plugin_statuses()
        status = next((status for status in statuses if status.name == name), None)
        if status is None:
            raise NotFoundError(name)
        return status

    def install_plugin(self, name: str, *, accept_full_access: bool = False) -> PluginStatus:
        """Install a plugin and create its preset Roles.

        A third-party Feature plugin can read and change all data, so it installs only when
        the Admin accepts that warning.
        """
        return self._change_plugin(
            name,
            lambda plugin: plugin_lifecycle.install(plugin, accept_full_access=accept_full_access),
        )

    def enable_plugin(self, name: str) -> PluginStatus:
        return self._change_plugin(name, plugin_lifecycle.enable)

    def disable_plugin(self, name: str) -> PluginStatus:
        """Stop a plugin's Permissions granting anything. Its data and Roles stay."""
        return self._change_plugin(name, plugin_lifecycle.disable)

    def export_plugin_data(self, name: str) -> str:
        """Return every row of the plugin's own tables, as JSON."""
        self.require(PLUGIN_MANAGE)
        return plugin_lifecycle.export_data(_runnable_plugin(name))

    def remove_plugin(self, name: str, *, accept_data_loss: bool = False) -> PluginStatus:
        """Delete a plugin's data, preset Roles, and Permissions, then uninstall it.

        It removes nothing unless the Admin accepts the retention warning.
        """
        return self._change_plugin(
            name, lambda plugin: plugin_lifecycle.remove(plugin, accept_data_loss=accept_data_loss)
        )

    def _change_plugin(self, name: str, change: Callable[[DiscoveredPlugin], None]) -> PluginStatus:
        """Apply one lifecycle change to an accepted plugin, and return its new status."""
        self.require(PLUGIN_MANAGE)
        plugin = _runnable_plugin(name)
        with audited_transaction(self._audit_actor):
            change(plugin)
        return self.get_plugin(name)


def _runnable_plugin(name: str) -> DiscoveredPlugin:
    """Find a plugin that discovery accepted. A refused plugin's refusal becomes the error."""
    plugin = find_plugin(name)
    if plugin is None:
        raise NotFoundError(name)
    if not plugin.accepted:
        raise ValidationError(plugin.refusal)
    return plugin


def _lock_contacts(*contact_ids: int) -> None:
    """Lock the Contacts in id order, so two writes that name them in any order can't deadlock.

    Raises `ContactNotFoundError` for an id that matches no Contact.
    """
    locked = Contact.objects.select_for_update().filter(pk__in=contact_ids).order_by("pk")
    found = set(locked.values_list("pk", flat=True))
    for contact_id in contact_ids:
        if contact_id not in found:
            raise ContactNotFoundError(contact_id)


def _tags_named(contact_id: int, name: str) -> QuerySet[Tag]:
    tags = Tag.objects.filter(contact_id=contact_id).annotate(name_key=tag_name_key())
    return tags.filter(name_key=Lower(Value(name)))


def _as_seen_from(
    contact_id: int, relationship: Relationship, hidden: frozenset[str]
) -> RelatedContact:
    """Name the other Contact and what it is to this one, such as "Employee"."""
    label = relationship.get_kind_display()
    other = relationship.related_contact
    if contact_id != relationship.contact_id:
        label = Relationship.RECIPROCAL_LABELS.get(relationship.kind, label)
        other = relationship.contact
    return RelatedContact(relationship.id, label, contact_summary(other, SUMMARY_FIELDS, hidden))


def _refuse_uneditable_fields(fields: Mapping[str, object]) -> None:
    uneditable = set(fields) - set(contact_field_names())
    if uneditable:
        raise ValidationError({name: "Staff cannot set this field." for name in uneditable})
