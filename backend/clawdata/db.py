"""Database-alias boundary for deployments that still use canonical CLAW.

The local R1+R2 evaluation profile does not call this adapter; its R1 source
is the local published-cell projection. Other deployment profiles retain this
boundary for backwards compatibility.
"""

from __future__ import annotations

from django.conf import settings
from django.db import connections


def structured_database_alias() -> str:
    return str(getattr(settings, "CLAWDATA_DATABASE_ALIAS", "default"))


def structured_connection():
    return connections[structured_database_alias()]
