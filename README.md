# Patron

Patron is an open-source CRM for political organizations. Each organization hosts its own copy. Patron is built as a core with plugins. The core keeps Contacts, notes, Permissions, and an audit trail. Plugins add everything else. The first plugin, Donations, records Donations from every Payment method and runs recurring giving programs. It also produces campaign finance reports.

> **Status:** design phase. There is no code yet. The [v1 spec](https://github.com/fubfrug/patron/issues/1) describes what will be built and in what order.

"Patron" is a working name.

## What it will do

| Area | What you get |
|---|---|
| Contacts | One record per person or organization, with notes, custom fields, contact preferences, and duplicate matching. Admins arrange the Contact page. |
| Donations | Donations from ActBlue, Square, check, and cash, plus Deposit batches, refunds, and voids. Donations are never deleted. |
| Donation Programs | Configurable programs with Levels, Terms, Grace periods, and Perks. Memberships are computed from Donations, so staff never type them in. A Renewal digest emails program owners before Memberships end. |
| Reporting | Comptroller reports and a file that the Texas Ethics Commission filing software can import. Filing rules come from Reporting profiles with dated Rule years. |
| Access | Permissions, then Roles, then Groups. Sign-in with local accounts, OIDC, or LDAP. Sensitive fields are hidden from anyone without permission to see them. |
| Plugins | Feature plugins run inside Patron. Integration plugins, such as ActBlue, run in their own containers and reach Patron only through the REST API. |

## Read the design

- **[GLOSSARY.md](./GLOSSARY.md)** defines the terms used in code, docs, and issues.
- **[docs/adr/](./docs/adr/)** records the architecture decisions. Each accepted ADR is a requirement.
- **[Architecture overview](./docs/design/architecture.html)** and **[core interface comparison](./docs/design/core-interface.html)** draw the design as diagrams. To see them, download the files and open them in a browser.
- **[TEC, ActBlue, and Square research](./docs/research/tec-actblue-square.md)** lists the compliance and integration facts the design relies on.

## Contribute

Read [CONTRIBUTING.md](./CONTRIBUTING.md) before you open a pull request. It covers the engineering principles, including YAGNI and DRY, and the domain language rule.

## License

Patron is licensed under the [GNU Affero General Public License v3.0](./LICENSE). If you run a modified version as a network service, you must publish your changes. Feature plugins run inside Patron, so they must use an AGPL-compatible license. Integration plugins talk to Patron only through the REST API, so they may use any license. See [ADR 0003](./docs/adr/0003-crm-core-with-plugins.md).
