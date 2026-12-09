# Patron

An open-source CRM core with plugins. Donations is the first Feature plugin.

- **Principles:** follow [CONTRIBUTING.md](./CONTRIBUTING.md#engineering-principles), especially YAGNI and DRY, before you add code, settings, or abstractions.
- **Vocabulary:** use the terms in [GLOSSARY.md](./GLOSSARY.md). Read it before naming a model, field, or module.
- **Decisions:** read [docs/adr/](./docs/adr/) before you change architecture, plugin boundaries, or Permissions. Treat an accepted ADR as a requirement.
- **Design overview:** [docs/design/architecture.html](./docs/design/architecture.html).
- **Design language:** read [docs/design/design-language.md](./docs/design/design-language.md) before you write a template or change the stylesheet.
- **Compliance facts:** [docs/research/tec-actblue-square.md](./docs/research/tec-actblue-square.md).
- **Browser support:** Baseline Widely available. Pages are server-rendered Django templates that extend `patron/templates/base.html` and share one stylesheet, `patron/static/patron.css`. Use no CSS framework, no front-end build step, and no JavaScript dependency. Call the `modern-web-guidance` skill before you write HTML or CSS.

## Agent skills

### Issue tracker

Issues live in GitHub Issues on `fubfrug/patron` and are managed with the `gh` CLI. See [docs/agents/issue-tracker.md](./docs/agents/issue-tracker.md).

### Phase workflow

Building a ticket, orchestrating a phase, or hardening one follows [docs/agents/phase-workflow.md](./docs/agents/phase-workflow.md): one phase branch at a time, ticket branches off it, and a Codex review loop before every merge. Agents never merge into `main`.

### Triage labels

The five default labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See [docs/agents/triage-labels.md](./docs/agents/triage-labels.md).

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See [docs/agents/domain.md](./docs/agents/domain.md).
