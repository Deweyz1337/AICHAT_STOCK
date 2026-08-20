"""Helpers that keep optional CLAW/Postgres reads from poisoning Django transactions."""

from __future__ import annotations

from typing import Callable, TypeVar

from django.db import transaction

T = TypeVar("T")


def safe_db_call(fn: Callable[[], T], default: T) -> T:
    """Run ``fn`` inside a savepoint so SQL failures do not abort the outer transaction.

    On empty CI Postgres (or partial CLAW installs), queries against missing
    schemas/tables raise ProgrammingError. PostgreSQL then marks the current
    transaction aborted; merely catching the exception is not enough — later
    ORM writes fail with InFailedSqlTransaction. Nested ``atomic()`` rolls the
    failed read back to a savepoint and leaves the outer transaction usable.
    """
    value, _exc = safe_db_call_ex(fn, default)
    return value


def safe_db_call_ex(fn: Callable[[], T], default: T) -> tuple[T, BaseException | None]:
    """Like :func:`safe_db_call` but also returns the caught exception (if any)."""
    try:
        with transaction.atomic():
            return fn(), None
    except Exception as exc:  # noqa: BLE001 — intentional isolation of optional CLAW reads
        return default, exc
