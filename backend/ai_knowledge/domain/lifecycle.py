from __future__ import annotations

from collections.abc import Mapping


class InvalidLifecycleTransition(ValueError):
    pass


RECEIVED = "received"
VALIDATING = "validating"
NORMALIZED = "normalized"
CHUNKED = "chunked"
STAGED = "staged"
PUBLISHED = "published"
REJECTED = "rejected"
FAILED = "failed"
QUARANTINED = "quarantined"
SUPERSEDED = "superseded"
DELETED = "deleted"


ALLOWED_TRANSITIONS: Mapping[str, frozenset[str]] = {
    RECEIVED: frozenset({VALIDATING, REJECTED, FAILED}),
    VALIDATING: frozenset({NORMALIZED, REJECTED, FAILED, QUARANTINED}),
    NORMALIZED: frozenset({CHUNKED, FAILED, QUARANTINED}),
    CHUNKED: frozenset({STAGED, FAILED, QUARANTINED}),
    STAGED: frozenset({PUBLISHED, SUPERSEDED, FAILED, QUARANTINED, DELETED}),
    PUBLISHED: frozenset({SUPERSEDED, QUARANTINED, DELETED}),
    QUARANTINED: frozenset({DELETED}),
    SUPERSEDED: frozenset({DELETED}),
    REJECTED: frozenset(),
    FAILED: frozenset(),
    DELETED: frozenset(),
}


def require_transition(current: str, target: str) -> None:
    if target not in ALLOWED_TRANSITIONS.get(current, frozenset()):
        raise InvalidLifecycleTransition(f"invalid knowledge lifecycle transition: {current} -> {target}")


def transition(instance, target: str) -> None:
    require_transition(str(instance.lifecycle), target)
    instance.lifecycle = target
