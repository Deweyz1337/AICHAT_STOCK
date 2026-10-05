"""Read-only source gate for auxiliary R1 ports in the disposable G2 profile.

The G2 profile stores Chat state and approved document snapshots in SQLite,
while the existing CLAW adapters issue PostgreSQL-specific SQL.  Until a
PostgreSQL source alias is configured and connectable, return each port's
normal empty shape so its application handler reports missing data.  Once the
source is ready, delegate to the existing adapter without catching query,
schema, or logic errors.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Any

from django.conf import settings
from django.db import connections
from django.db.utils import OperationalError


def clawdata_read_source_available(database_alias: str) -> bool:
    """Check only backend type and connection establishment, never data."""

    connection = connections[database_alias]
    if connection.vendor != "postgresql":
        return False
    try:
        connection.ensure_connection()
    except OperationalError:
        return False
    return True


class G2TestReadOnlyPort:
    """Guard one existing CLAW repository with its ordinary empty result."""

    def __init__(
        self,
        repository: Any,
        unavailable_results: dict[str, Callable[..., Any]],
        *,
        database_alias: str | None = None,
    ) -> None:
        self._repository = repository
        self._unavailable_results = dict(unavailable_results)
        self._database_alias = str(
            database_alias
            or getattr(settings, "CLAWDATA_DATABASE_ALIAS", "default")
        )

    def __getattr__(self, name: str) -> Any:
        target = getattr(self._repository, name)
        unavailable = self._unavailable_results.get(name)
        if unavailable is None or not callable(target):
            return target

        @wraps(target)
        def guarded(*args: Any, **kwargs: Any) -> Any:
            if not clawdata_read_source_available(self._database_alias):
                return unavailable(*args, **kwargs)
            return target(*args, **kwargs)

        return guarded
