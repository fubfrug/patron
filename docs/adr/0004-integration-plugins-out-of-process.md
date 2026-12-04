# Integration plugins run out of process and use only the API

An Integration plugin runs as its own container. It acts as a Service account whose Permissions come from an Admin-approved Group. It reads and writes only through the REST API. We rejected running integrations in-process. In-process Python can reach any table, so a Permission check there would be a convention, not an enforced rule. Running integrations outside the main process costs one container per integration, and Docker Compose already handles that.

If an integration needs incoming webhooks, the core receives them in a Webhook inbox for that plugin. The plugin then reads the inbox through the API. Integrations never expose their own public port. The inbox also keeps raw payloads, so you can audit or replay them.
