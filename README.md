# Patron

Patron is an open-source CRM for political organizations. Each organization hosts its own copy. Patron is built as a core with plugins. The core keeps Contacts, notes, Permissions, and an audit trail. Plugins add everything else. The first plugin, Donations, records Donations from every Payment method and runs recurring giving programs. It also produces campaign finance reports.

> **Status:** early development. Only the project skeleton exists. The [v1 spec](https://github.com/fubfrug/patron/issues/1) describes what will be built and in what order.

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

## Develop Patron

You need [Docker](https://docs.docker.com/get-docker/) with Docker Compose, and [uv](https://docs.astral.sh/uv/) to run the tests.

### Start the stack

1. Run `docker compose up --build`.
2. Open <http://localhost:8000>. The page shows "Patron is running."

The app container applies database migrations each time it starts. You do not run them by hand. If backups are configured, it takes a backup first, so an upgrade never migrates without one.

To stop the stack, press Ctrl+C, then run `docker compose down`. To also delete the database, run `docker compose down -v`.

The stack uses development values for the secret key and the database password. Do not use these values on a server. To use other values, set `PATRON_SECRET_KEY` and `PATRON_DB_PASSWORD` before you start the stack.

If port 8000 or 5432 is already in use, set `PATRON_APP_PORT` or `PATRON_DB_PORT` to a free port.

### Make the first Admin

Users get Permissions only through Groups. A new database has one Group, Admins, which holds the preset Admin Role.

1. Run `docker compose exec app python manage.py createsuperuser` to make an account. Patron ignores the superuser flag. The account has no Permissions yet.
2. Run `docker compose exec app python manage.py add_group_member Admins <username>`.
3. Sign in and open <http://localhost:8000/access/roles/>. The page lists the preset Roles.

### Invite people and send email

An Admin invites people at <http://localhost:8000/access/invitations/>. Only an invited address can create a local account. Each user can turn on two-step sign-in at <http://localhost:8000/accounts/two-step/>, and an Admin can require it for a Role on the Role's page.

In the development stack, invitation emails print to the app's log instead of going out. On a server, set these variables so Patron sends email through your SMTP server:

| Variable | Meaning | Default |
|---|---|---|
| `PATRON_EMAIL_BACKEND` | The Django email backend | `django.core.mail.backends.smtp.EmailBackend` |
| `PATRON_EMAIL_HOST` | The SMTP server's host name | `localhost` |
| `PATRON_EMAIL_PORT` | The SMTP server's port | `25` |
| `PATRON_EMAIL_USER` | The SMTP user name | none |
| `PATRON_EMAIL_PASSWORD` | The SMTP password | none |
| `PATRON_EMAIL_USE_TLS` | `true` to use STARTTLS | `false` |
| `PATRON_EMAIL_FROM` | The sender address on every email | `patron@localhost` |

### Sign in through Google, Microsoft, or another OIDC provider

People can sign in through one OpenID Connect (OIDC) provider as well as with a local account. When you set `PATRON_OIDC_PROVIDER`, the sign-in page offers "Sign in with" the provider.

A person can sign in through the provider only if one of these is true:

- An Admin invited their address, and the provider says it verified the address.
- A directory group the provider names for them maps to a Group.

To map directory groups, list them under "Directory groups" on a Group's page. Each sign-in through the provider then adds or removes the person from that Group to match the directory. A person removed from a directory group loses that Group at their next sign-in. A person admitted only through groups can't sign in once no mapped group names them.

Register Patron with the provider, with the redirect URI `https://<your host>/accounts/oidc/callback/`. Then set these variables:

| Variable | Meaning | Default |
|---|---|---|
| `PATRON_OIDC_PROVIDER` | `google`, `microsoft`, or `generic`. Leave it unset to turn OIDC off. | none |
| `PATRON_OIDC_CLIENT_ID` | The client ID the provider gave Patron | none |
| `PATRON_OIDC_CLIENT_SECRET` | The client secret the provider gave Patron | none |
| `PATRON_OIDC_TENANT` | Microsoft only: your directory (tenant) ID | none |
| `PATRON_OIDC_ISSUER` | `generic` only: the provider's issuer URL, such as `https://example.okta.com` | none |
| `PATRON_OIDC_NAME` | `generic` only: the name the sign-in page shows | `your organization` |
| `PATRON_OIDC_GROUPS_CLAIM` | The ID token claim that lists the person's directory groups | `groups` |
| `PATRON_OIDC_REQUIRE_MFA` | `true` to refuse a sign-in unless the provider reports multi-factor authentication in the `amr` claim | `false` |

Patron refuses to start if these variables name an unknown provider or leave out a required value.

The presets differ in what they read:

- **Google** puts no groups in its ID token, so Google sign-in works by invitation only.
- **Microsoft** pins your tenant, and reads the address from the `preferred_username` claim, which your directory manages. Microsoft names groups by object ID, so map the IDs, not the display names.

### Sign in through an LDAP directory

People can also sign in with the username and password of an on-premises LDAP directory, such as Active Directory or OpenLDAP. When you set `PATRON_LDAP_URL`, the sign-in page offers "Sign in with" the directory.

The same rules as OIDC decide who may sign in: an invited address, or a directory group that maps to a Group. Patron treats the directory's address as verified, because your organization runs the directory. Map groups by the values of the groups attribute, which for `memberOf` are full DNs such as `cn=staff,ou=groups,dc=example,dc=org`.

An LDAP account must use two-step sign-in. At the first sign-in, Patron shows the person the two-step page and no other page until they turn two-step sign-in on.

Patron binds as a service account to find the person's entry, then binds as the person to check the password. Create a read-only service account, then set these variables:

| Variable | Meaning | Default |
|---|---|---|
| `PATRON_LDAP_URL` | The directory's URL, such as `ldaps://ldap.example.org`. Leave it unset to turn LDAP off. | none |
| `PATRON_LDAP_START_TLS` | `true` to upgrade an `ldap://` URL with StartTLS. An `ldap://` URL without it is refused. | `false` |
| `PATRON_LDAP_BIND_DN` | The service account's DN | none |
| `PATRON_LDAP_BIND_PASSWORD` | The service account's password | none |
| `PATRON_LDAP_USER_SEARCH_BASE` | The DN to search for people under, such as `ou=people,dc=example,dc=org` | none |
| `PATRON_LDAP_USER_FILTER` | The search filter. `{username}` stands for what the person types. For Active Directory, use `(sAMAccountName={username})`. | `(uid={username})` |
| `PATRON_LDAP_EMAIL_ATTRIBUTE` | The attribute that holds the person's address | `mail` |
| `PATRON_LDAP_GROUPS_ATTRIBUTE` | The attribute that lists the person's groups | `memberOf` |
| `PATRON_LDAP_NAME` | The name the sign-in page shows | `your directory` |

Patron checks the directory's TLS certificate against the system's trusted certificates. Patron refuses to start if these variables leave out a required value or would send passwords without TLS.

### Back up and upgrade

Patron takes an encrypted nightly backup to off-site storage, and a backup before each upgrade. Backups stay off until you configure them. [docs/backups.md](./docs/backups.md) explains how to set up backups, restore from a backup, and upgrade.

### Add plugins

An Admin installs, disables, and removes plugins on the Plugins page, at <http://localhost:8000/plugins/>. [docs/plugins.md](./docs/plugins.md) describes the `plugin.toml` manifest for plugin authors.

### Run the tests and checks

The tests run against PostgreSQL, so start the database first.

1. Run `docker compose up -d db`.
2. Run `export PATRON_SECRET_KEY=test PATRON_DB_PASSWORD=patron`.
3. Run `uv sync`.
4. Run `uv run pytest`.
5. Run `uv run ruff format --check .`.
6. Run `uv run ruff check .`.
7. Run `uv run lint-imports`.
8. Run `git ls-files -z '*plugin.toml' | xargs -0 uv run python manage.py check_plugin_manifests`.
9. Run `shellcheck --external-sources deploy/*.sh tests/backup_restore/*.sh`.
10. Run `tests/backup_restore/check_backup_restore.sh`. It builds the image and takes a few minutes.

CI runs the same checks on every pull request, to any branch. Its definition is in [.github/workflows/ci.yml](./.github/workflows/ci.yml).

## Contribute

Read [CONTRIBUTING.md](./CONTRIBUTING.md) before you open a pull request. It covers the engineering principles, including YAGNI and DRY, and the domain language rule.

## License

Patron is licensed under the [GNU Affero General Public License v3.0](./LICENSE). If you run a modified version as a network service, you must publish your changes. Feature plugins run inside Patron, so they must use an AGPL-compatible license. Integration plugins talk to Patron only through the REST API, so they may use any license. See [ADR 0003](./docs/adr/0003-crm-core-with-plugins.md).
