# A CRM core with Feature plugins and Integration plugins

The system is a general CRM core, which holds Contacts, Notes, custom fields, access control, the audit trail, imports, digests, and the API. Plugins add everything else. The two kinds of plugin differ in how they run:

| Kind | What it does | How it runs |
|---|---|---|
| Feature plugin | Adds records and screens. Donations is the first. | In-process as a Django app |
| Integration plugin | Connects one outside service, such as ActBlue or Square. | Its own process, through the API |

Each plugin is a Python package, discovered by entry point. Each one declares a `plugin.toml` manifest and builds against a versioned plugin contract. Every Feature plugin must work with no integration connected.

## Consequences

- A Feature plugin reaches the core or another plugin only through its published service interface. `import-linter` enforces this in CI.
- When Contacts merge or are erased, each Feature plugin must handle its own records.
- A Feature plugin runs inside the AGPL process, so it must use an AGPL-compatible license. An Integration plugin may use any license.
