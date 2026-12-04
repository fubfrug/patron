# The audit trail is written by PostgreSQL triggers and doubles as the event log

PostgreSQL triggers on every core table, and on every table a plugin lists in `audited_models`, write the audit trail. The pipeline sets the actor for each transaction. A trigger refuses any write that has no actor, so the audit trail can't be skipped, even with raw SQL or bulk updates. We rejected Python-level auditing in `save()`, because bulk updates bypass it. The cost is that the audit trail is tied to PostgreSQL, and each plugin migration must add the trigger.

Each audit row has a stable event type, the Contact id where one applies, and an increasing sequence number. That makes the audit trail the future event log, with no second store and no dual write.

The event feed waits until its first subscriber exists. That subscriber will receive events in one of two ways:

- **Feature plugins** register handlers that run after commit. A failed handler never undoes the change.
- **Integration plugins** pull events with `read_events(after=cursor)` over the REST API. The results are filtered by the plugin's Permissions, with Sensitive fields removed.

Merge and erase handlers are not events. They stay synchronous, because they must commit or roll back with the merge.

## Considered options

We rejected Kafka and lighter brokers such as NATS and Redis Streams for now. Each self-hosting organization would have to run and back up a second store. A broker outside the database also needs an outbox to avoid losing events. If an organization ever outgrows PostgreSQL, a relay can forward these same rows to a broker without changing any subscriber's interface.
