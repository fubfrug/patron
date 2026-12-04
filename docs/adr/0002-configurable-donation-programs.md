# Donation Programs are configuration, not code

Champions Society is our use case. We don't hard-code its rules. Instead, an organization defines each Donation Program by its Levels, its qualifying rules, its Term length, its Grace period, its renewal and upgrade behavior, and its Perks. Champions Society ships as the worked example. Each Membership is computed from Donations; nobody types it in.

Donation Programs stay inside the Donations plugin, with the money-based qualifying rule as the only part tied to money. We'll pull out a shared membership engine only when a second plugin needs one. A volunteer program is the likely candidate.
