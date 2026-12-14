# Writing a plugin

> **Critical invariant:** a Feature plugin runs inside Patron's process, so it can read and
> change all data. Patron warns an Admin before installing a third-party Feature plugin. Do not
> design a plugin that depends on Admins skipping that warning.
> See [ADR 0003](./adr/0003-crm-core-with-plugins.md).

This page is for a plugin author. It describes the `plugin.toml` manifest, how Patron finds a
plugin, and what an Admin can do with it once it is found.

## The manifest

Put a `plugin.toml` file in your plugin's top-level package, next to `__init__.py`. Patron reads
it without importing your package.

```toml
name = "widgets"                 # also the entry point name and the Permission prefix
kind = "feature"                 # "feature" or "integration"
contract_versions = [1]          # the Plugin contract versions the plugin works with
requires = []                    # plugins that must be installed and enabled first
requested_permissions = ["core:contact.read"]   # what the plugin needs an Admin to approve
webhook_inbox = false            # whether the core keeps a Webhook inbox for the plugin
retention_notice = "Keep widget records for two years after the last change."

[permissions]
"widgets:widget.read" = "Read widgets"

[settings.greeting]
description = "The text shown above the widget list."
secret = false                   # an Admin can write a secret setting but never read it back

[preset_roles]
"Widget reader" = ["widgets:widget.read", "core:contact.read"]
```

| Key | Required | Rule |
|---|---|---|
| `name` | Yes | Lowercase letters, digits, and underscores, starting with a letter. Not `core`. |
| `kind` | Yes | `feature` or `integration`. |
| `contract_versions` | Yes | A non-empty list of whole numbers. |
| `requires` | No | A list of plugin names. A plugin cannot require itself. |
| `webhook_inbox` | No | `true` or `false`. The default is `false`. |
| `retention_notice` | No | Text that Patron shows the Admin before it deletes the plugin's data. |
| `permissions` | No | The Permissions the plugin defines. Each name is `<name>:resource.action`, with a description. |
| `requested_permissions` | No | Permissions the plugin needs: core Permissions, its own, or those of a plugin in `requires`. |
| `settings` | No | Each setting has a `description` and an optional `secret` flag. |
| `preset_roles` | No | Each preset Role lists Permissions from this manifest or the core. |

Patron refuses a manifest with an unknown key, so a typo does not go unnoticed.

## What your plugin may import

Import the core only from `patron.plugin_contract`, the Plugin contract's published
interface. A core module outside it may change in any release. `import-linter` holds each plugin
in this repository to that rule in CI. Your plugin may query its own tables directly.

## How Patron finds a plugin

Register your package under the `patron.plugins` entry point group. The entry point name must
match `name` in the manifest.

```toml
# Your plugin's pyproject.toml
[project.entry-points."patron.plugins"]
widgets = "widgets"
```

At startup, Patron checks every plugin it finds. It refuses a plugin, logs why, and shows the
reason on the Plugins page when:

- the package has no `plugin.toml`, or the manifest breaks a rule above
- the entry point name and the manifest `name` differ
- another plugin already uses the name
- `contract_versions` holds neither the core's current Plugin contract version nor the one
  before it

Discovery never imports a plugin's package or its parent packages. A refused plugin never
becomes a Django app.

Patron loads an accepted Feature plugin as a Django app, and runs its migrations, only when one
of these is true:

- Patron ships the plugin. Patron lists the plugins it ships in `SHIPPED_PLUGINS`, in
  `patron/core/plugin_discovery.py`, because Patron itself has no entry points.
- An Admin installed the plugin, and so accepted the full-access warning.

A third-party Feature plugin therefore starts at the first restart after an Admin installs it.
The plugin's page says so until then.

## What an Admin can do

An Admin needs the `core:plugin.manage` Permission. The Plugins page lists every plugin that
Patron found.

| Action | What happens |
|---|---|
| Install | Patron creates the plugin's preset Roles. A third-party Feature plugin needs the Admin to accept a warning first. |
| Disable | The plugin's Permissions grant nothing. Its data and Roles stay. |
| Enable | The plugin's Permissions work again, and its data is back. |
| Export | The Admin downloads every row of the plugin's own tables as JSON. |
| Remove | After the Admin accepts the retention warning, Patron deletes the plugin's data and preset Roles, and takes its Permissions out of every Role. |

A plugin counts as first-party only when its package sits inside the `patron` package.

## Commands

A Command is one operation your plugin offers, a read or a write. Every operation on your
plugin's records goes through one, so it gets the Permission check and the audit actor of
[ADR 0006](./adr/0006-plugin-operations-are-commands.md). In phase 4 the REST API exposes each
registered Command, so an Integration plugin can reach it.

Write each Command as a frozen dataclass of its request:

```python
from dataclasses import dataclass
from typing import ClassVar

from patron.plugin_contract import Command, Crm


@dataclass(frozen=True)
class AddWidget(Command[int]):
    permission: ClassVar[str] = "widgets:widget.write"
    writes: ClassVar[bool] = True

    name: str

    def validate(self, crm: Crm) -> None:
        # Raise ValidationError for a bad request. No writes here: no transaction is open yet.
        Widget(name=self.name).full_clean()

    def handle(self, crm: Crm) -> int:
        return Widget.objects.create(name=self.name).id
```

Register each Command once, in your `AppConfig.ready()`, with
`register_command("widgets", AddWidget)`. Then run it as an actor:
`crm.perform(AddWidget("Sprocket"))`.

These rules apply to every Command:

- Its Permission is one of your plugin's own, such as `widgets:widget.write`. Patron refuses to
  register any other, so your Commands stop when an Admin disables your plugin.
- `perform` refuses a Command that no plugin registered.
- A write runs `validate`, then runs `handle` in one transaction that names the actor, so the
  audit triggers record who made each change. A read runs only `handle`.
- Read Contacts only through the `Crm` you are given. `Crm` hides Sensitive fields from a reader
  who may not see them.
- The actor is `crm.actor`.

## Audited tables

The audit triggers must record every write to your tables
([ADR 0007](./adr/0007-audit-triggers-as-event-log.md)). List each audited model in your
`AppConfig`, with the Permission that lets a reader see its rows in a Contact's history:

```python
class WidgetsConfig(AppConfig):
    name = "widgets"
    audited_models = {"Widget": "widgets:widget.read"}
```

Then attach the trigger in the migration that creates the table:

```python
from patron.plugin_contract import attach_audit_trigger

operations = [
    migrations.CreateModel(name="Widget", ...),
    attach_audit_trigger("widgets", "widget", "contact_id"),
]
```

The arguments are the table, the start of each audit row's event type (`widget` gives
`widget.created`), and the column that holds the Contact id. Leave out the column for a table
whose rows belong to no one Contact, such as Donations' Deposit batches. Its audit rows then
name no Contact, so no Contact's history shows them.

These rules apply to every audited table:

- `migrate` fails while a table in `audited_models` exists with no trigger.
- A write with no actor fails. Write through a Command.
- A Contact's history shows your table's rows only to a reader who holds the Permission you
  listed. Keep Sensitive data out of your tables: the history shows those rows whole.

If no one may ever delete a row of a table, such as a record of money, also attach the core's
refuse-delete trigger. Give it the message a person sees when a delete is refused:

```python
from patron.plugin_contract import refuse_delete_trigger

operations = [..., refuse_delete_trigger("widgets", "A Widget is never deleted.")]
```

Every delete fails, raw SQL included. Removing the plugin is the one exception: it still
empties the table, after the Admin accepts the retention warning.

## Panels

A panel is a block of the Contact page, such as the notes. Your plugin can offer its own. An
Admin then places it in a section of the Contact page layout.

```python
from patron.plugin_contract import ContactRecord, Crm, Panel, register_panel


def widget_values(crm: Crm, record: ContactRecord) -> dict[str, object]:
    return {"widgets": crm.perform(ContactWidgets(record.id))}


WIDGETS_PANEL = Panel(
    "widgets:widgets", "Widgets", "widgets/widgets_panel.html", "widgets:widget.read", widget_values
)
```

Then call `register_panel("widgets", WIDGETS_PANEL)` in your `AppConfig.ready()`. The template
reads what `read` returns as `panel`, such as `{{ panel.widgets }}`, beside the page's
`contact`.

These rules apply to every panel:

- The name starts with your plugin's name and a colon, as a Key figure's does.
- Patron shows your panel only where an Admin placed it, and only to people who hold its
  `permission`.
- While your plugin is disabled, the panel leaves the page. It keeps its place in the layout
  and comes back when an Admin enables your plugin again.

## Pages

Put your pages' routes in a `urls` module in your package. Patron mounts them under your
plugin's name, so `path("contacts/<int:contact_id>/new/", ...)` in the widgets plugin answers
at `/widgets/contacts/<id>/new/`. Your route names sit in a namespace of the same name, so
reverse them as `widgets:<route name>`. Each page extends `base.html`, and each read and write goes
through a Command. To show a Command's `ValidationError` on a form, use `save_or_add_errors`.

### Main menu links

A page that people open on its own, not from a Contact, gets a link in the main menu. Register
it in your `AppConfig.ready()`:

```python
from patron.plugin_contract import MenuPage, register_menu_page

register_menu_page(
    "widgets",
    MenuPage(
        "Widget shelf",
        "widgets:shelf",
        icon="box",
        group="Widgets",
        permission="widgets:widget.read",
    ),
)
```

These rules apply to every menu link:

- The route name is in your plugin's namespace, such as `widgets:shelf`.
- The Permission is one of your plugin's own, as a Command's is.
- Your plugin ships the icon, as a template at `templates/<name>/icons/<icon>.html` in your
  package, such as `templates/widgets/icons/box.html`. Follow the icon rules in the
  [design language](./design/design-language.md#icons).
- The link sits under its `group` heading, after the core's Contacts pages and before the Admin
  pages. It shows only to people who hold its `permission`, and only while your plugin is
  enabled.

## Merge and erase handlers

Your plugin's records must follow a Contact through a merge and an erasure:

| Operation | What Patron does to the core's records | What your handler does |
|---|---|---|
| Merge | Moves notes, tags, and Relationships to the kept Contact | Moves your records to the kept Contact |
| Erasure | Deletes notes, tags, and Relationships, and clears every field but the kind, name, and mailing address | Erases what your plugin may, and keeps what the law requires |

Register each handler once, when Django loads your plugin:

```python
from django.apps import AppConfig

from patron.plugin_contract import register_erase_handler, register_merge_handler


def move_widgets(kept_id: int, absorbed_id: int) -> None:
    Widget.objects.filter(contact_id=absorbed_id).update(contact_id=kept_id)


def erase_widgets(contact_id: int) -> None:
    Widget.objects.filter(contact_id=contact_id).update(nickname="")


class WidgetsConfig(AppConfig):
    name = "widgets"

    def ready(self) -> None:
        register_merge_handler("widgets", move_widgets)
        register_erase_handler("widgets", erase_widgets, audit_columns={"widgets": ["nickname"]})
```

These rules apply to every handler:

- The handler runs inside the operation's transaction, after the plugins your plugin `requires`.
- The handler runs while your plugin is installed, even when an Admin has disabled it.
- If the handler raises an exception, the whole operation rolls back. Staff see "Merge failed"
  or "Erase failed".
- The handler does no outside I/O, such as email or HTTP calls. The operation can still roll
  back after the handler returns.
- A table with a foreign key to the Contact must use `on_delete=models.PROTECT`. Then a
  merge handler that misses a record makes the merge fail instead of losing the record.

An erasure also blanks the erased values in the earlier audit rows. Name each audited column
your erase handler erases in `audit_columns`, by table. Patron then blanks those columns'
values in every audit row of the erased Contact, and in the rows of the Contacts it absorbed
in a merge. Each row keeps its actor, time, event type, and every other column. Leave out a
column the law requires you to keep, so its history stays whole.

## Import targets

An import target is a kind of record an Admin can bring in from a CSV file. The core offers Contacts. Your plugin can offer its own, such as Donations. An Admin then picks your target on the import page, maps the file's columns to your fields, reads a dry run, and confirms.

Register your target once, when Django loads your plugin:

```python
from collections.abc import Mapping

from patron.plugin_contract import Crm, ImportedRecord, ImportTarget, register_import_target


def import_widget(crm: Crm, values: Mapping[str, str]) -> ImportedRecord:
    owner = crm.find_or_suggest({"kind": "person", "name": values["owner"]})
    # Write the widget for owner.contact here, through a Command.
    return ImportedRecord(owner, summary=f"the {values['nickname']} widget")


WIDGETS = ImportTarget(
    name="widgets",
    label="Widgets",
    permission="widgets:widget.write",
    fields=lambda crm: {"owner": "Owner", "nickname": "Nickname"},
    required_fields=("owner",),
    import_row=import_widget,
)
```

Then call `register_import_target("widgets", WIDGETS)` in your `AppConfig.ready()`.

These rules apply to every import target:

- Patron offers your target only while your plugin is installed and enabled, and only to people who hold both its `permission` and `core:contact.import`. Every row can create a Contact, so every import needs `core:contact.import`.
- `import_row` gets the row's non-blank values, keyed by field name. It goes through `Crm` or a Command, so each write is checked and audited.
- Find each row's Contact through `find_or_suggest`. Never match Contacts with your own query. To accept the same Contact columns as a Contacts import, reuse `CONTACTS_TARGET.fields` and `CONTACTS_TARGET.import_row`, as Donations does.
- Return an `ImportedRecord` with the row's `MatchResult` and a `summary` of the record you created. The dry run and the done import list each summary under your target's `label`, such as "New Widgets".
- To fail one row, raise `ValidationError`. The import reports the row with your message and carries on with the next row.
- The dry run runs your `import_row` for real, then rolls the whole import back. Do no outside I/O in it.

## Key figures

A Key figure is one value about a Contact, shown in the row at the top of the Contact page, such as "Given in 2026: $850". The core offers "Contact since" and "Last note". Your plugin can offer its own. An Admin then places it in the Contact page layout, beside the core's Key figures and any field. [ADR 0008](./adr/0008-key-figures-are-offered-items.md) records why.

Register each Key figure once, when Django loads your plugin:

```python
from patron.plugin_contract import ContactRecord, Crm, Figure, KeyFigure, register_key_figure


def count_widgets(crm: Crm, record: ContactRecord) -> Figure | None:
    count = ...  # Read the count for record.id through a read Command.
    return Figure(str(count), note="Last one in March") if count else None


WIDGETS_COUNT = KeyFigure("widgets:count", "Widgets", "widgets:widget.read", count_widgets)
```

Then call `register_key_figure("widgets", WIDGETS_COUNT)` in your `AppConfig.ready()`.

These rules apply to every Key figure:

- The name starts with your plugin's name and a colon, such as `widgets:count`. Patron refuses any other name. No field has a colon in its name, so your Key figure never clashes with one.
- Patron shows your Key figure only where an Admin placed it, and only to people who hold its `permission`.
- `read` gets the Contact as its reader may see it. Return `None` when there is nothing to show, and the row closes up.
- While your plugin is disabled, its Key figures drop out of the row. They come back in place when an Admin enables your plugin again.
- The note is optional and shows on one line.

## Preset Roles and upgrades

Each time Patron starts, `sync_plugins` makes each installed plugin's preset Roles match its
manifest. If a new release adds a Permission to a preset Role that an Admin cloned, the Admin
sees a notice on the Roles page. Patron never changes the clone. A preset Role that a newer
manifest drops stays, because Groups may still hold it.

## Check your manifest

Run the same check that CI runs on every `plugin.toml` in this repository:

```bash
uv run python manage.py check_plugin_manifests path/to/plugin.toml
```

The output shows `path/to/plugin.toml: valid` for each manifest that passes.
