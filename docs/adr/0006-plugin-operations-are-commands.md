# Core operations are typed methods; plugin operations are Commands

The core's interface has two parts. Core operations are typed methods on `Crm`, such as `find_or_suggest`, `merge_contacts`, and `search_contacts`. Plugin operations, both reads and writes, are `Command` classes. Each plugin registers its Commands, and each Command declares its Permission once.

Both parts run through one pipeline, in this order:

1. Check the Permission.
2. Validate the request.
3. Open a transaction and set the audit actor.
4. Run the handler.
5. Run the merge and erase handlers of each plugin.
6. Commit.
7. Redact Sensitive fields.

A read runs steps 1, 4, and 7. The REST API exposes each registered Command, so an Integration plugin reaches a plugin operation with no hand-written route. Integration plugins reach both parts only over HTTP. This applies [ADR 0004](./0004-integration-plugins-out-of-process.md) and does not change it. An Integration plugin can pull data, but only what its Permissions allow, and only through the REST API.

## Considered options

Four designs were compared in [docs/design/core-interface.html](../design/core-interface.html):

| Design | Why it was not chosen alone |
|---|---|
| Minimal: Commands for everything | Core list screens lose typed queries. |
| Flexible: session plus generic commands | It builds phase 4 needs in phase 1. |
| Common caller | Integration plugins get a second, hand-kept interface, and its audit can be bypassed. |
| Ports and adapters | Plugin operations have no way onto the REST API. |

The chosen hybrid takes the typed port from the ports-and-adapters design. It takes Command registration from the minimal design.

## Consequences

- `Crm` is a plain class until phase 4. In phase 4, `HttpCrm` arrives and makes it a real seam with two adapters. One contract test suite runs against both adapters.
- `Command` and `perform` arrive in phase 2 with Donations. REST exposure of Commands arrives in phase 4 with ActBlue.
