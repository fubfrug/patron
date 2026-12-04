# Permissions follow the AWS style: Permission, then Role, then Group

A Permission is named `plugin:resource.action`. A Role is a set of Permissions, and a Group holds Roles. Users and Service accounts get Permissions only through Groups. LDAP and OIDC directory groups map to Groups.

Version 1 is allow-only. It has no explicit deny and no record-level conditions. Each field is Standard or Sensitive, with no per-field Permissions.

Plugins ship preset Roles as read-only templates. An Admin clones a preset to customize it, so an upgrade never overwrites an organization's changes.
