"""`Crm`: the core's typed interface, obtained for one actor (ADR 0006).

Every core operation goes through a `Crm`. Each one first checks that the actor holds its
Permission. A write then validates its input and runs inside a transaction that names the
actor, so the audit triggers can record who made the change.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models import Exists, F, Func, OuterRef, Q, QuerySet, Value
from django.db.models.functions import Lower
from django.http import Http404

from patron.core.audit_actor import audited_transaction
from patron.core.models import AuditEntry, Contact, Group, Relationship, Role, Tag
from patron.core.permissions import (
    ACCESS_MANAGE,
    CONTACT_READ,
    CONTACT_WRITE,
    PermissionDeniedError,
)

# The Contact fields staff may set, in the order the pages show them. A new column stays
# out of reach of staff until it is added here.
EDITABLE_CONTACT_FIELDS = (
    "kind",
    "name",
    "preferred_name",
    "form_of_address",
    "email",
    "phone",
    "street_address",
    "city",
    "state",
    "postal_code",
    "preferred_contact_method",
    "do_not_contact",
)


# A search query that could be a phone number: digits with the punctuation people type in one.
PHONE_QUERY = re.compile(r"[\d\s().+-]*\d[\d\s().+-]*")


class NotFoundError(Http404):
    """No record of the requested kind has the requested id.

    It subclasses Django's `Http404`, so a page that lets it escape answers 404.
    """


class ContactNotFoundError(NotFoundError):
    """No Contact has the requested id."""


@dataclass(frozen=True)
class RelatedContact:
    """One Relationship as one Contact's page shows it: the other Contact and what it is to them."""

    relationship_id: int
    label: str
    contact: Contact


class Crm:
    """Core operations, each performed as one actor."""

    def __init__(self, actor: User) -> None:
        self._actor = actor
        self._audit_actor = f"user:{actor.pk}"

    def permissions(self) -> frozenset[str]:
        """Return every Permission the actor holds through the Roles of their Groups."""
        role_permissions = Role.objects.filter(groups__members=self._actor).values_list(
            "permissions", flat=True
        )
        return frozenset(name for names in role_permissions for name in names)

    def require(self, permission: str) -> None:
        """Raise `PermissionDeniedError` unless the actor holds the Permission (pipeline step 1)."""
        if permission not in self.permissions():
            raise PermissionDeniedError(permission)

    def create_contact(self, fields: Mapping[str, object]) -> Contact:
        self.require(CONTACT_WRITE)
        _refuse_uneditable_fields(fields)
        contact = Contact(**fields)
        contact.full_clean()
        with audited_transaction(self._audit_actor):
            contact.save()
        return contact

    def update_contact(self, contact_id: int, changes: Mapping[str, object]) -> Contact:
        """Change the given fields of one Contact and leave the rest as they are."""
        self.require(CONTACT_WRITE)
        _refuse_uneditable_fields(changes)
        with audited_transaction(self._audit_actor):
            contact = _find(Contact.objects.select_for_update(), contact_id, ContactNotFoundError)
            for field_name, value in changes.items():
                setattr(contact, field_name, value)
            contact.full_clean()
            contact.save(update_fields=list(changes))
        return contact

    def get_contact(self, contact_id: int) -> Contact:
        self.require(CONTACT_READ)
        return _find(Contact.objects.all(), contact_id, ContactNotFoundError)

    def search_contacts(self, query: str) -> list[Contact]:
        """Find Contacts by name, preferred name, email, phone, or tag, sorted by name.

        Name, preferred name, and email match any part, in any letter case. A tag matches
        its whole name, in any letter case. A query of only digits and phone punctuation also
        matches phone numbers by their digits, so "8175550100" finds "(817) 555-0100". A
        blank query finds nothing.
        """
        self.require(CONTACT_READ)
        query = query.strip()
        if not query:
            return []
        matches = (
            Q(name__icontains=query)
            | Q(preferred_name__icontains=query)
            | Q(email__icontains=query)
            | Q(Exists(Tag.objects.filter(contact=OuterRef("pk"), name__iexact=query)))
        )
        if PHONE_QUERY.fullmatch(query):
            matches |= Q(phone_digits__contains=re.sub(r"\D", "", query))
        contacts = Contact.objects.annotate(phone_digits=_digits_of("phone"))
        return list(contacts.filter(matches).order_by("name", "id"))

    def contact_history(self, contact_id: int) -> list[AuditEntry]:
        """Return the audit trail of one Contact, oldest first."""
        self.require(CONTACT_READ)
        return list(AuditEntry.objects.filter(contact_id=contact_id).order_by("sequence"))

    def add_tag(self, contact_id: int, name: str) -> None:
        """Tag a Contact. A tag the Contact already has, in any letter case, changes nothing."""
        self.require(CONTACT_WRITE)
        tag = Tag(contact_id=contact_id, name=name.strip())
        tag.full_clean(exclude=["contact"], validate_constraints=False)
        with audited_transaction(self._audit_actor):
            contact = _find(Contact.objects.select_for_update(), contact_id, ContactNotFoundError)
            if not _tags_named(contact.id, tag.name).exists():
                tag.save()

    def remove_tag(self, contact_id: int, name: str) -> None:
        """Take a tag off a Contact, matching its name in any letter case."""
        self.require(CONTACT_WRITE)
        with audited_transaction(self._audit_actor):
            contact = _find(Contact.objects.select_for_update(), contact_id, ContactNotFoundError)
            _tags_named(contact.id, name.strip()).delete()

    def contact_tags(self, contact_id: int) -> list[str]:
        """Return the names of a Contact's tags in alphabetical order, ignoring letter case."""
        self.require(CONTACT_READ)
        tags = Tag.objects.filter(contact_id=contact_id).order_by(Lower("name"))
        return list(tags.values_list("name", flat=True))

    def add_relationship(self, contact_id: int, kind: str, related_contact_id: int) -> None:
        """Record that the related Contact is the Contact's `kind`, such as its employer."""
        self.require(CONTACT_WRITE)
        relationship = Relationship(
            contact_id=contact_id, kind=kind, related_contact_id=related_contact_id
        )
        with audited_transaction(self._audit_actor):
            _find(Contact.objects.select_for_update(), contact_id, ContactNotFoundError)
            _find(Contact.objects.select_for_update(), related_contact_id, ContactNotFoundError)
            relationship.full_clean()
            relationship.save()

    def remove_relationship(self, relationship_id: int) -> None:
        self.require(CONTACT_WRITE)
        with audited_transaction(self._audit_actor):
            _find(Relationship.objects.all(), relationship_id, NotFoundError).delete()

    def contact_relationships(self, contact_id: int) -> list[RelatedContact]:
        """Return a Contact's Relationships from either side, sorted by label, then name."""
        self.require(CONTACT_READ)
        relationships = Relationship.objects.filter(
            Q(contact_id=contact_id) | Q(related_contact_id=contact_id)
        ).select_related("contact", "related_contact")
        links = [_as_seen_from(contact_id, relationship) for relationship in relationships]
        return sorted(links, key=lambda link: (link.label, link.contact.name))

    def list_roles(self) -> list[Role]:
        self.require(ACCESS_MANAGE)
        return list(Role.objects.order_by("-is_preset", "name"))

    def get_role(self, role_id: int) -> Role:
        self.require(ACCESS_MANAGE)
        return _find(Role.objects.all(), role_id, NotFoundError)

    def create_role(self, name: str, permissions: Collection[str]) -> Role:
        self.require(ACCESS_MANAGE)
        return self._save_new_role(Role(name=name, permissions=sorted(set(permissions))))

    def clone_role(self, role_id: int, name: str) -> Role:
        """Copy a Role's Permissions into a new, editable Role. This is how presets change."""
        self.require(ACCESS_MANAGE)
        source = _find(Role.objects.all(), role_id, NotFoundError)
        return self._save_new_role(Role(name=name, permissions=list(source.permissions)))

    def update_role(self, role_id: int, name: str, permissions: Collection[str]) -> Role:
        """Rename a Role and replace its Permissions. A preset Role is refused."""
        self.require(ACCESS_MANAGE)
        with audited_transaction(self._audit_actor):
            role = _find(Role.objects.select_for_update(), role_id, NotFoundError)
            if role.is_preset:
                raise ValidationError("Preset Roles are read-only. Clone the Role to change it.")
            role.name = name
            role.permissions = sorted(set(permissions))
            role.full_clean()
            role.save()
        return role

    def _save_new_role(self, role: Role) -> Role:
        role.full_clean()
        with audited_transaction(self._audit_actor):
            role.save()
        return role

    def list_groups(self) -> list[Group]:
        self.require(ACCESS_MANAGE)
        return list(Group.objects.order_by("name").prefetch_related("roles", "members"))

    def get_group(self, group_id: int) -> Group:
        self.require(ACCESS_MANAGE)
        return _find(Group.objects.prefetch_related("roles", "members"), group_id, NotFoundError)

    def create_group(
        self, name: str, role_ids: Collection[int], member_ids: Collection[int]
    ) -> Group:
        self.require(ACCESS_MANAGE)
        roles, members = _roles_and_users(role_ids, member_ids)
        with audited_transaction(self._audit_actor):
            return _save_group(Group(name=name), roles, members)

    def update_group(
        self, group_id: int, name: str, role_ids: Collection[int], member_ids: Collection[int]
    ) -> Group:
        """Rename a Group and replace its Roles and members."""
        self.require(ACCESS_MANAGE)
        roles, members = _roles_and_users(role_ids, member_ids)
        with audited_transaction(self._audit_actor):
            group = _find(Group.objects.select_for_update(), group_id, NotFoundError)
            group.name = name
            return _save_group(group, roles, members)

    def list_users(self) -> list[User]:
        """Return the active users an Admin can add to a Group."""
        self.require(ACCESS_MANAGE)
        return list(User.objects.filter(is_active=True).order_by("username"))


def _find[Record: Contact | Relationship | Role | Group](
    records: QuerySet[Record], record_id: int, not_found: type[NotFoundError]
) -> Record:
    try:
        return records.get(pk=record_id)
    except records.model.DoesNotExist as error:
        raise not_found(record_id) from error


def _tags_named(contact_id: int, name: str) -> QuerySet[Tag]:
    return Tag.objects.filter(contact_id=contact_id, name__iexact=name)


def _as_seen_from(contact_id: int, relationship: Relationship) -> RelatedContact:
    other = relationship.related_contact
    if contact_id == relationship.related_contact_id:
        other = relationship.contact
    return RelatedContact(relationship.id, relationship.label_for(contact_id), other)


def _digits_of(field_name: str) -> Func:
    """The field's value with everything but its digits removed, computed in PostgreSQL."""
    return Func(F(field_name), Value(r"\D"), Value(""), Value("g"), function="regexp_replace")


def _save_group(group: Group, roles: list[Role], members: list[User]) -> Group:
    group.full_clean()
    group.save()
    group.roles.set(roles)
    group.members.set(members)
    return group


def _roles_and_users(
    role_ids: Collection[int], member_ids: Collection[int]
) -> tuple[list[Role], list[User]]:
    """Look up a Group's Roles and members, and refuse any id that matches nothing."""
    roles = list(Role.objects.filter(pk__in=role_ids))
    members = list(User.objects.filter(pk__in=member_ids))
    if len(roles) < len(set(role_ids)):
        raise ValidationError({"role_ids": "A chosen Role does not exist."})
    if len(members) < len(set(member_ids)):
        raise ValidationError({"member_ids": "A chosen user does not exist."})
    return roles, members


def _refuse_uneditable_fields(fields: Mapping[str, object]) -> None:
    uneditable = set(fields) - set(EDITABLE_CONTACT_FIELDS)
    if uneditable:
        raise ValidationError({name: "Staff cannot set this field." for name in uneditable})
