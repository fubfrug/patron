# Patron

An open-source CRM for organizations, with features added as plugins. The first feature plugin records Donations from every source, runs Donation Programs, and produces campaign finance reports. "Patron" is a working name.

## Core language

### Contacts

**Contact**:
A person or organization the organization keeps a record of.
_Avoid_: Record, constituent, person, entry

**Tag**:
A label staff put on a Contact to group it in a way the organization finds useful, such as "Precinct chair".
_Avoid_: Label, category, segment

**Relationship**:
A link between two Contacts, such as spouse, employer, or household member, that shows on both Contacts.
_Avoid_: Connection, link, household (as a record)

**Note**:
A dated remark about a Contact, kept with the person who wrote it. Adding a note never changes an older one.
_Avoid_: Comment, memo, activity

**Merge**:
Folding a duplicate Contact into the Contact staff keep. The kept Contact takes every record of the absorbed Contact, from the core and from every plugin. The absorbed Contact's id then leads to the kept Contact.
_Avoid_: Combine, dedupe, link

**Erasure**:
Removing a Contact's personal details to honor a request to be forgotten. The Contact keeps its name and mailing address, and each plugin keeps what the law requires. The audit trail records what was erased and when, but not the erased details.
_Avoid_: Deletion, anonymization, purge

**Sensitive**:
Said of a field or a note that only people with `core:contact.read_sensitive` may read or write. For anyone else it is left out entirely, not shown blank. Every field that is not Sensitive is Standard.
_Avoid_: Private, restricted, confidential

**Custom field**:
A text field an Admin adds to every Contact without writing code, such as "precinct". It is Standard or Sensitive like any core field.
_Avoid_: User-defined field, extra field, attribute

**Contact page layout**:
The named sections of the Contact page, and the fields and panels in each one, in the order an Admin chose. People and organizations each have one.
_Avoid_: Template, form layout, view

**Panel**:
A block of the Contact page that shows more than one field, such as the notes. The core or a plugin offers it, and it appears only where an Admin places it in a Contact page layout.
_Avoid_: Widget, card, tab

**Suggested match**:
A pair of Contacts the system thinks are the same, waiting for staff to confirm or reject.
_Avoid_: Duplicate, possible dupe

**Key figure**:
One value about a Contact, shown in the row at the top of the Contact page, such as "Given in 2026". The core and plugins offer Key figures, and an Admin places them.
_Avoid_: Stat, metric, KPI, widget

### Access

**Permission**:
The right to take one action on one kind of record, such as reading Donations.
_Avoid_: Right, privilege, policy

**Role**:
A named set of Permissions.
_Avoid_: Profile, policy

**Preset Role**:
A Role that the core or a plugin ships as a read-only template. An Admin clones it to change it, so an upgrade never overwrites the organization's changes.
_Avoid_: Default role, built-in role

**Group**:
A set of users that holds one or more Roles. Users get Permissions only through Groups.
_Avoid_: Team, department

**Local account**:
A user account whose password Patron itself checks, as opposed to one that signs in through OIDC or LDAP.
_Avoid_: Native account, password account

**Directory group**:
A group in an outside directory, such as an OIDC provider or LDAP, that an Admin maps to a Group. Each directory sign-in adds or removes the person from that Group to match.
_Avoid_: External group, IdP group

**External account**:
A user account that signs in through an OIDC or LDAP directory. Patron knows it by the directory's issuer and subject, not by its email address.
_Avoid_: SSO account, federated account

**Invitation**:
An Admin's offer to one email address to create a Local account, or to make a first sign-in through OIDC. It is sent as a single-use link that expires.
_Avoid_: Invite code, sign-up link

**Two-step sign-in**:
Signing in with a password and then a code from an authenticator app (TOTP). An Admin can require it for a Role.
_Avoid_: 2FA, MFA, OTP (except in code that names the TOTP standard or the `django-otp` library)
**Notice**:
A message the system leaves for Admins to review, such as when an upgrade adds a Permission to a preset Role they cloned. An Admin dismisses it once reviewed.
_Avoid_: Alert, warning

### Plugins

**Feature plugin**:
A plugin that adds records and screens to the CRM, and works fully with no outside service connected.
_Avoid_: Module, extension, add-on

**Integration plugin**:
A plugin that connects one outside service, such as ActBlue, and reaches CRM data only through the Permissions an Admin grants it.
_Avoid_: Connector, sync, bridge

**Plugin contract**:
The versioned set of extension points a plugin may use: its own tables; Contact page fields, panels, and Key figures; Permissions; digest sections; import targets; and handlers for merge and erase.
_Avoid_: Plugin API, hooks

**Plugin manifest**:
The file in which a plugin declares its name, kind, supported Plugin contract versions, required plugins, the Permissions it defines and the ones it requests, settings, preset Roles, whether it needs a Webhook inbox, and its retention notice.
_Avoid_: Plugin config, descriptor

**Import target**:
A kind of record a CSV import can bring in, such as Contacts. The core offers Contacts, and a plugin may register its own. Each one lists the fields a column can fill.
_Avoid_: Importer, import type, destination

**Command**:
One operation a plugin offers, a read or a write, declared together with the Permission it needs.
_Avoid_: Action, endpoint, request

**Pipeline**:
The single path every core operation and Command follows: Permission check, audit, and hiding Sensitive fields.
_Avoid_: Middleware, workflow

**Event**:
A record of one committed change, which subscribers read after the fact.
_Avoid_: Message, notification, signal

**Service account**:
A non-human account that an Integration plugin acts through, holding Permissions only through its Group.
_Avoid_: Bot, system user, API user

**Webhook inbox**:
A place where the core receives and keeps raw messages that an outside service sends to one Integration plugin, for plugins that ask for one.
_Avoid_: Webhook endpoint, listener, callback

## Donations language

### People and money

**Donor**:
A Contact who has given at least one Donation.
_Avoid_: Contributor, supporter, member (a Donor is not a member until they hold a Membership)

**Corporate or labor Donor**:
An organization whose Donations the law keeps apart from individual giving: off Schedule A1, in a separate account, and never counted toward a Donation Program.
_Avoid_: Business donor, restricted donor

**Donation**:
One gift of money from one Donor on one date, from any source.
_Avoid_: Contribution, gift, payment, transaction

**Date accepted**:
The date the organization accepted a Donation, which is the date that goes on campaign finance reports.
_Avoid_: Date received, gift date, deposit date

**Deposit batch**:
A group of hand-entered Donations that went to the bank together.
_Avoid_: Deposit, batch

**Joint check**:
One check from two people, such as "Jane & Bob Smith". Staff split it between two Donors, with shares that add up to the check, or record it under one Donor, the way the gift was meant.
_Avoid_: Shared check, couple's check

**Unassigned payment**:
A payment that came in without enough information to know which Donor gave it, waiting for staff to attach a Donor.
_Avoid_: Anonymous donation, orphan payment

**Payment method**:
The way a Donation arrived, such as ActBlue, Square, check, or cash.
_Avoid_: Source, channel, platform

**Refund**:
Money the organization gives back from a Donation, recorded as a negative entry linked to that Donation. The Donation itself never changes. Its Refunds and Chargebacks together never exceed it.
_Avoid_: Reversal, credit, return

**Chargeback**:
Money the Donor's bank takes back from a Donation. Patron records it the same way as a Refund.
_Avoid_: Dispute, reversal

**Void**:
Marking a Donation, Refund, or Chargeback that was entered by mistake, with the reason. A voided entry stays on the record, marked as voided, and no longer counts toward giving. Nothing deletes a Donation.
_Avoid_: Delete, cancel, remove

**Comptroller**:
The person who files the organization's campaign finance reports and reads, but does not edit, Donor records.
_Avoid_: Treasurer, finance

### Reporting

**Reporting profile**:
The set of filing rules an organization reports under, such as "Texas county executive committee": thresholds, required fields, and export formats.
_Avoid_: Jurisdiction, compliance settings

**Rule year**:
One dated version of a Reporting profile's thresholds, in force from its start date.
_Avoid_: Rate table, schedule

### Donation Programs

**Donation Program**:
A recurring giving program the organization defines, with its own Levels, rules, and Term. Champions Society is one Donation Program.
_Avoid_: Program, society, club, tier program

**Membership**:
A Donor's standing in one Donation Program for one Term. The Donor's Donations determine it; nobody types it in. A Donor can hold Memberships in several Donation Programs at once.
_Avoid_: Subscription, enrollment

**Term**:
The span of time one Membership lasts, starting on the Date accepted of the qualifying Donation.
_Avoid_: Membership year, period, cycle

**Grace period**:
How many monthly Donations a Donor can miss before a Membership counts as at risk.
_Avoid_: Buffer, allowance

**Excluded Donation**:
A Donation that staff have marked as not counting toward one Donation Program, such as a ticket purchase.
_Avoid_: Ineligible gift, non-qualifying donation

**Level**:
A named rank within a Donation Program that a Donor reaches through giving.
_Avoid_: Tier, rank

**Perk**:
A benefit a Level entitles a member to, which staff mark as delivered.
_Avoid_: Benefit, reward

**Renewal digest**:
A scheduled message to staff that lists Memberships about to end, recently ended, or at risk.
_Avoid_: Ping, alert, reminder
