from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from ai_knowledge.application.citations import ExtractiveCitation


class SourceRightsStatus(StrEnum):
    APPROVED = "approved"
    PENDING = "pending"
    REJECTED = "rejected"


class SourceAccessClass(StrEnum):
    PUBLIC = "public"
    AUTHENTICATED = "authenticated"
    TENANT_PRIVATE = "tenant_private"


class SourceLocatorStatus(StrEnum):
    AVAILABLE = "available"
    DENIED = "denied"


class SourceLocatorReason(StrEnum):
    AVAILABLE = "available"
    POLICY_NOT_FOUND = "policy_not_found"
    VERSION_MISMATCH = "version_mismatch"
    RIGHTS_PENDING = "rights_pending"
    RIGHTS_REJECTED = "rights_rejected"
    ANSWER_NOT_ELIGIBLE = "answer_not_eligible"
    AUTHENTICATION_REQUIRED = "authentication_required"
    TENANT_ACCESS_DENIED = "tenant_access_denied"
    PAGE_ANCHOR_UNAVAILABLE = "page_anchor_unavailable"


@dataclass(frozen=True)
class SourceAccessContext:
    tenant_key: str
    authenticated: bool


@dataclass(frozen=True)
class SourcePublicationRecord:
    document_version_id: str
    source_id: str
    owner_tenant_key: str
    rights_status: SourceRightsStatus
    access_class: SourceAccessClass
    display_label: str
    allow_page_anchor: bool = True

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", self.source_id):
            raise ValueError("source_id must be an opaque URL-safe identifier")
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", self.document_version_id):
            raise ValueError("document_version_id must be an immutable SHA-256 version")
        if not self.owner_tenant_key.strip() or not self.display_label.strip():
            raise ValueError("source publication record requires tenant and display label")


@dataclass(frozen=True)
class SourcePublicationPolicy:
    policy_id: str
    status: str
    records: tuple[SourcePublicationRecord, ...]

    def __post_init__(self) -> None:
        if self.status not in {"compliance_pending", "approved", "retired"}:
            raise ValueError("Unsupported source publication policy status")
        version_ids = [record.document_version_id for record in self.records]
        source_ids = [record.source_id for record in self.records]
        if len(version_ids) != len(set(version_ids)):
            raise ValueError("Source publication policy contains duplicate document versions")
        if len(source_ids) != len(set(source_ids)):
            raise ValueError("Source publication policy contains duplicate source identifiers")

    @classmethod
    def from_path(cls, path: Path) -> "SourcePublicationPolicy":
        payload = json.loads(path.resolve().read_text(encoding="utf-8"))
        if payload.get("schema") != "ai-knowledge-source-publication-policy/v1":
            raise ValueError("Unsupported source publication policy schema")
        return cls(
            policy_id=payload["policy_id"],
            status=payload["status"],
            records=tuple(
                SourcePublicationRecord(
                    document_version_id=item["document_version_id"],
                    source_id=item["source_id"],
                    owner_tenant_key=item["owner_tenant_key"],
                    rights_status=SourceRightsStatus(item["rights_status"]),
                    access_class=SourceAccessClass(item["access_class"]),
                    display_label=item["display_label"],
                    allow_page_anchor=item.get("allow_page_anchor", True),
                )
                for item in payload["records"]
            ),
        )

    def find(self, document_version_id: str) -> SourcePublicationRecord | None:
        return next(
            (record for record in self.records if record.document_version_id == document_version_id),
            None,
        )


@dataclass(frozen=True)
class SafeCitationLocator:
    citation_id: str
    status: SourceLocatorStatus
    reason: SourceLocatorReason
    source_id: str | None = None
    href: str | None = None
    display_label: str | None = None
    page: int | None = None
    section_hint: str | None = None

    @property
    def available(self) -> bool:
        return self.status == SourceLocatorStatus.AVAILABLE

    def as_dict(self) -> dict:
        return {
            "schema": "ai-knowledge-safe-citation-locator/v1",
            "citation_id": self.citation_id,
            "status": self.status.value,
            "reason": self.reason.value,
            "source_id": self.source_id,
            "href": self.href,
            "display_label": self.display_label,
            "page": self.page,
            "section_hint": self.section_hint,
        }


class SafeCitationLocatorResolver:
    """Creates only re-authorized application routes, never raw source paths."""

    route_prefix = "/api/v2/ai/knowledge/sources"

    def resolve(
        self,
        citation: ExtractiveCitation,
        policy: SourcePublicationRecord | None,
        context: SourceAccessContext,
        *,
        answer_acceptance: str,
    ) -> SafeCitationLocator:
        if policy is None:
            return self._denied(citation, SourceLocatorReason.POLICY_NOT_FOUND)
        if policy.document_version_id != citation.document_version_id:
            return self._denied(citation, SourceLocatorReason.VERSION_MISMATCH)
        if policy.rights_status == SourceRightsStatus.PENDING:
            return self._denied(citation, SourceLocatorReason.RIGHTS_PENDING)
        if policy.rights_status == SourceRightsStatus.REJECTED:
            return self._denied(citation, SourceLocatorReason.RIGHTS_REJECTED)
        if answer_acceptance != "accepted":
            return self._denied(citation, SourceLocatorReason.ANSWER_NOT_ELIGIBLE)
        if policy.access_class == SourceAccessClass.AUTHENTICATED and not context.authenticated:
            return self._denied(citation, SourceLocatorReason.AUTHENTICATION_REQUIRED)
        if policy.access_class == SourceAccessClass.TENANT_PRIVATE:
            if not context.authenticated:
                return self._denied(citation, SourceLocatorReason.AUTHENTICATION_REQUIRED)
            if context.tenant_key != policy.owner_tenant_key:
                return self._denied(citation, SourceLocatorReason.TENANT_ACCESS_DENIED)
        if not policy.allow_page_anchor or citation.page_start is None or citation.page_start < 1:
            return self._denied(citation, SourceLocatorReason.PAGE_ANCHOR_UNAVAILABLE)
        page = citation.page_start
        return SafeCitationLocator(
            citation_id=citation.citation_id,
            status=SourceLocatorStatus.AVAILABLE,
            reason=SourceLocatorReason.AVAILABLE,
            source_id=policy.source_id,
            href=f"{self.route_prefix}/{policy.source_id}/pages/{page}",
            display_label=policy.display_label,
            page=page,
            section_hint=citation.section_path or None,
        )

    @staticmethod
    def _denied(citation: ExtractiveCitation, reason: SourceLocatorReason) -> SafeCitationLocator:
        return SafeCitationLocator(
            citation_id=citation.citation_id,
            status=SourceLocatorStatus.DENIED,
            reason=reason,
        )
