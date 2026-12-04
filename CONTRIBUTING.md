# Contributing to Patron

These are the engineering principles for this repository. They apply to every change, from a contributor or from an agent.

## Engineering principles

### YAGNI: build what a current phase needs

"You aren't gonna need it." Build only what the current phase of the [build order](./docs/design/architecture.html) or an accepted [ADR](./docs/adr/) requires. When you see a future need, open an issue for it and keep the code to today's scope.

**The test:** "Does the current phase or an accepted ADR require this?" If the answer is no, the idea goes in an issue.

| Violation: cut it | Not a violation: build it |
|---|---|
| A setting that no organization has asked to change | The Plugin contract, which [ADR 0003](./docs/adr/0003-crm-core-with-plugins.md) requires |
| A shared membership engine before a second plugin needs one ([ADR 0002](./docs/adr/0002-configurable-donation-programs.md)) | LDAP and OIDC sign-in in phase 1, which the project requires from the start |
| Explicit deny or record-level Permission conditions ([ADR 0005](./docs/adr/0005-permissions-groups-roles.md)) | Merge and erase handlers in every Feature plugin |
| A base class written for one subclass | A Reporting profile with dated Rule years, which compliance requires |
| A message broker or event feed before any subscriber exists ([ADR 0007](./docs/adr/0007-audit-triggers-as-event-log.md)) | Event-shaped audit rows from day one, which ADR 0007 requires |

YAGNI covers speculative code. A decision recorded in an ADR is a requirement. To reverse an ADR, write a new ADR that supersedes it.

### DRY: one home for each piece of knowledge

"Every piece of knowledge must have a single, unambiguous, authoritative representation." Knowledge means business rules, data formats, configuration values, and decision logic. It does not mean two loops that look alike.

**The test:** "If this changes, how many places do I need to update?" More than one is a DRY violation. Extract shared code only when a change to one case would always require the same change to the other.

### How YAGNI and DRY work together

Write the code once. When a second case needs it, extract the shared part. YAGNI stops the abstraction before the second use, and DRY requires it at the second use.

### Legibility

- Choose clear code over clever code. If a line needs a comment to explain it, split it.
- Use guard clauses and early returns, and keep nesting under three levels.
- Keep files under 300 lines, and split any file before it passes 500 lines.
- Keep functions under 20 lines. A function over 40 lines needs a comment that says why it stays whole.
- Name things in plain English, with no single-letter names. Name each file after what it holds; `utils.py` and `helpers.py` are not allowed.

### Tests

- Write tests for logic where a bug causes real harm: money, Memberships, matching and merging, Permissions, and compliance exports.
- Before a refactor, write tests and run them against the current code.
- Test the edge cases on purpose: empty input, one item, partial or corrupt input, and restarts.

### Secrets

Read secrets from environment variables or the encrypted settings store. Keep secrets out of code, commits, logs, URLs, and exports.

## Domain language

Use the terms in [GLOSSARY.md](./GLOSSARY.md) in code, docs, and issues. If you need a term the glossary doesn't define, add it in the same change.
