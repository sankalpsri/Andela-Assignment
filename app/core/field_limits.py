"""Field-length limits shared by the ORM schema and the API schemas (single source of truth).

These are schema invariants (they define column sizes), not runtime settings.
"""

RESOURCE_ID_LEN = 1024  # Azure resource IDs are long ARM paths
SHORT_LEN = 64
MEDIUM_LEN = 128
LONG_LEN = 256
SHA256_HEX_LEN = 64
CURRENCY_LEN = 3  # ISO 4217
NOTE_LEN = 2000
