"""Own durable source packages; repeated retrieval has no billable effects."""
from datetime import timedelta
from uuid import UUID

from django.db import transaction
from django.db.models import Q

from ..application.research.preparation import validate_preparation
from ..domain.research_contracts import canonical_request_hash, _integer
from ..domain.research_evidence import require
from ..domain.research_preparation import ResearchPreparationSnapshot
from ..domain.research_preparation_request import (ResearchPreparationRequest,
                                                    canonical_preparation_request_hash)
from ..research_store.models import ResearchPreparation
from .research_repository import ResearchRepository


class ResearchPreparationRepository(ResearchRepository):
    @staticmethod
    def _request_hash(request):
        if type(request) is ResearchPreparationRequest:
            return canonical_preparation_request_hash(request)
        return canonical_request_hash(request)

    def _load(self, row):
        snapshot = ResearchPreparationSnapshot.from_dict(row.manifest)
        require(snapshot.content_hash == row.content_hash and snapshot.preparation_id == str(row.pk)
                and snapshot.request_hash == row.request_hash and snapshot.request.idempotency_key == row.idempotency_key
                and snapshot.prepared_at == row.prepared_at and snapshot.expires_at == row.expires_at,
                "source_changed", "Stored source package changed")
        return snapshot

    def lookup(self, request, authority, source, *, now):
        with transaction.atomic(using=self.using):
            owner = self._owner(authority)
            row = self._query(ResearchPreparation).filter(owner=owner, idempotency_key=request.idempotency_key).first()
            if row is None:
                return None
            require(row.request_hash == self._request_hash(request), "request_conflict", "Preparation key reused")
            return validate_preparation(self._load(row), authority, source, now=now)

    def preflight(self, authority, *, now, daily_limit=20):
        _integer(daily_limit, "daily_limit", minimum=1, maximum=100)
        with transaction.atomic(using=self.using):
            owner = self._owner(authority)
            self._check_limit(owner, now, daily_limit)

    def _check_limit(self, owner, now, daily_limit):
        require(self._query(ResearchPreparation).filter(owner=owner, prepared_at__gte=now - timedelta(hours=24)).count()
                < daily_limit, "preparation_quota", "Daily source package limit reached")

    def save(self, snapshot, authority, source, *, now, daily_limit=20):
        _integer(daily_limit, "daily_limit", minimum=1, maximum=100)
        with transaction.atomic(using=self.using):
            owner = self._owner(authority)  # Serializes key/quota admission on PostgreSQL.
            existing = self._query(ResearchPreparation).filter(owner=owner, idempotency_key=snapshot.request.idempotency_key).first()
            if existing is not None:
                require(existing.request_hash == snapshot.request_hash, "request_conflict", "Preparation key reused")
                return validate_preparation(self._load(existing), authority, source, now=now), True
            self._check_limit(owner, now, daily_limit)
            validate_preparation(snapshot, authority, source, now=now)
            # A warehouse read cannot hold R3 locks; recheck current R4 identity too.
            self._owner(authority)
            self._query(ResearchPreparation).create(id=snapshot.preparation_id, owner=owner,
                idempotency_key=snapshot.request.idempotency_key, request_hash=snapshot.request_hash,
                manifest=snapshot.to_dict(), content_hash=snapshot.content_hash,
                prepared_at=snapshot.prepared_at, expires_at=snapshot.expires_at)
            return snapshot, False

    def read(self, preparation_id, authority, source, *, now):
        with transaction.atomic(using=self.using):
            owner = self._owner(authority)
            row = self._query(ResearchPreparation).filter(owner=owner, pk=self._uuid(preparation_id)).first()
            require(row is not None, "not_found", "Source package not found")
            snapshot = validate_preparation(self._load(row), authority, source, now=now)
            self._owner(authority)
            return snapshot

    @staticmethod
    def _uuid(value):
        try:
            return UUID(str(value))
        except (ValueError, TypeError, AttributeError):
            require(False, "invalid_request", "Invalid history cursor")

    def history(self, authority, *, before=None, limit=20, now):
        _integer(limit, "limit", minimum=1, maximum=50)
        with transaction.atomic(using=self.using):
            owner = self._owner(authority)
            rows = self._query(ResearchPreparation).filter(owner=owner)
            if before is not None:
                boundary = rows.filter(pk=self._uuid(before)).first()
                require(boundary is not None, "not_found", "History cursor not found")
                rows = rows.filter(Q(prepared_at__lt=boundary.prepared_at)
                                   | Q(prepared_at=boundary.prepared_at, id__lt=boundary.id))
            page = list(rows.order_by("-prepared_at", "-id")[:limit + 1])
            snapshots = [self._load(row) for row in page[:limit]]
            return {"schema_version": "research-preparation-history/v1",
                    "items": [{"preparation_id": snapshot.preparation_id, "question": snapshot.request.question,
                               "as_of": snapshot.request.as_of.isoformat(), "source_state": snapshot.source_state,
                               "prepared_at": snapshot.prepared_at.isoformat(), "expired": now >= snapshot.expires_at}
                              for snapshot in snapshots],
                    "next_cursor": str(page[limit - 1].id) if len(page) > limit else None}
