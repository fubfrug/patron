"""A test-only app whose data migration writes a Contact, as a real data migration would.

The test settings install it, so building the test database runs its migration through
`migrate`. The id is fixed so a test can read the Contact back through `Crm`.
"""

MIGRATION_CONTACT_ID = 1_000_000
