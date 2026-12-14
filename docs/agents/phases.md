# Phases

> **Critical invariant:** agents never merge into `main`. A person tests each phase and merges the phase PR.

The `phased-build` skill (`~/.claude/skills/phased-build/`) reads this file. The skill holds the workflow. This file holds only what is specific to Patron.

## Spec

[#1](https://github.com/fubfrug/patron/issues/1). Tickets are its sub-issues, with native blocking edges.

## Phases

| Phase | Branch | Tickets |
|---|---|---|
| 1. Core | `phase-1-core` | #3 to #17 |
| 1b. Design language | `phase-1-design` | #68 and #69 |
| 2. Donations | `phase-2-donations` | #18 to #23 |
| 2b. Forms and the Contact page | `phase-2b-design` | #84, #85, #86, and #88 |
| 2b. Forms and Contact editing | `phase-2b-contact-editing` | #84 to #86, and #88 |
| 3. Donation Programs and the Renewal digest | `phase-3-donation-programs` | #24 to #30 |
| 4. REST API and ActBlue | `phase-4-actblue` | #31 to #38 |
| 5. Reporting | `phase-5-reporting` | #39 to #44 |
| 6. Square | `phase-6-square` | #45 and #46 |

## Checks

Every check passes before a PR opens and after each merge of the phase branch tip. Start PostgreSQL first with `docker compose up -d --wait db`. [CI](../../.github/workflows/ci.yml) runs the same checks.

| Check | Command |
|---|---|
| Format | `uv run ruff format --check .` |
| Lint | `uv run ruff check .` |
| Import boundaries | `uv run lint-imports` |
| Plugin manifests | `git ls-files -z '*plugin.toml' \| xargs -0 uv run python manage.py check_plugin_manifests` |
| Tests | `uv run pytest` |
| Shell scripts | `shellcheck --external-sources deploy/*.sh tests/backup_restore/*.sh` |

## Harm areas

Logic where a bug causes real harm. A missing test here blocks a merge.

- money
- Memberships
- matching and merging
- Permissions
- compliance exports

## Merging the phase tip

Keep a single leaf migration in each Django app. If the phase tip and the ticket branch both added a migration to the same app, resolve the numbering conflict before you run the checks. In Phase 1, four of five parallel PRs fell behind the tip, and two had migration conflicts ([#74](https://github.com/fubfrug/patron/pull/74)).

## Local stack

- Start: `docker compose up -d --build`
- URL: <http://localhost:8000>
- Test login: run `docker compose exec app python manage.py createsuperuser`, then `docker compose exec app python manage.py add_group_member Admins <username>`. See [Make the first Admin](../../README.md#make-the-first-admin).
- Stop: `docker compose down`. To also delete the database, run `docker compose down -v`.

## Worktrees

`../CRM-worktrees/`. Review findings go in `../CRM-worktrees/reviews/`.
