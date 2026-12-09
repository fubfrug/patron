# Key figures are offered items that the core and plugins provide

The Contact page shows a row of up to five Key figures above its tabs, such as "Given in 2026: $850". Each Key figure has a label, a value, and an optional one-line note, such as "$250 via ActBlue".

A Key figure is an offered item in the Contact page layout, beside fields and panels. The core offers its own Key figures, and each Feature plugin offers its own through the Plugin contract. Nothing shows until an Admin places it. An Admin chooses and orders the Key figures separately for people and for organizations. An Admin may also place any field as a Key figure.

A plugin's Key figure is backed by a read Command, so it runs through the Pipeline ([ADR 0006](./0006-plugin-operations-are-commands.md)). A reader without the Command's Permission does not see that Key figure, and the row closes up. The core's Key figures use the core's typed reads.

## Considered options

| Option | Why it was not chosen |
|---|---|
| A fixed set of figures in the core | The core would need to know about Donations. That breaks the plugin boundary in [ADR 0003](./0003-crm-core-with-plugins.md). |
| Each plugin draws its own figures in a panel | Admins could not mix figures from the core and several plugins in one order. |
| A separate place to configure Key figures | It would be a second layout screen beside the Contact page layout. |

## Consequences

- The Plugin contract gains one extension point: Key figures.
- The core never computes a plugin's Key figure, and no Key figure reads another plugin's tables.
- When a plugin is disabled, its Key figures drop out of the row. When the plugin is enabled again, they come back in place.
- Five is a layout rule, not a setting. Five Key figures fit one row at laptop width.
- Phase 1 builds the row and the core's Key figures. Donations offers its Key figures in phase 2, and Donation Programs offers Membership in phase 3.
