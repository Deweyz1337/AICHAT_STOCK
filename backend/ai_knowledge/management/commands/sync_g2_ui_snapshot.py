"""Dry-run by default; import/remove only the isolated G2 chat test snapshot."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ai_knowledge.models import KnowledgeDocument, KnowledgeDocumentVersion
from ai_chat.infrastructure.g2_ui_manifest_registry import approved_manifest_rule


CORPUS_ID = "g2-bounded-chat-test-20261005"
SNAPSHOT_SCHEMA = "g2-ui-chat-snapshot/v1"
MANIFEST_SCHEMA = "g2-temporary-chat-source-manifest/v1"


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _read_pin(value: object, *, label: str) -> tuple[bytes, Path]:
    if not isinstance(value, dict):
        raise CommandError(f"{label}_pin_missing")
    path = Path(str(value.get("path", "")))
    if not path.is_file():
        raise CommandError(f"{label}_file_missing")
    raw = path.read_bytes()
    if _sha(raw) != str(value.get("sha256", "")).lower():
        raise CommandError(f"{label}_sha256_mismatch")
    return raw, path


def _json(raw: bytes, *, label: str) -> dict:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CommandError(f"{label}_json_invalid") from exc
    if not isinstance(value, dict):
        raise CommandError(f"{label}_shape_invalid")
    return value


def _load_import_payload(manifest_path: Path) -> dict:
    manifest_raw = manifest_path.read_bytes()
    manifest_sha = _sha(manifest_raw)
    rule = approved_manifest_rule(filename=manifest_path.name, sha256=manifest_sha)
    if rule is None:
        raise CommandError("manifest_sha256_mismatch")
    manifest = _json(manifest_raw, label="manifest")
    if (
        manifest.get("schema") != MANIFEST_SCHEMA
        or manifest.get("test_corpus_id") != CORPUS_ID
        or manifest.get("tenant_key") != "public"
        or manifest.get("ticker") != rule["ticker"]
        or tuple(manifest.get("business_codes") or ()) != tuple(rule["business_codes"])
    ):
        raise CommandError("manifest_scope_invalid")

    artifact_pins = manifest.get("artifacts")
    entry = manifest.get("entrypoint")
    components = manifest.get("components")
    if not isinstance(artifact_pins, dict) or not isinstance(entry, dict) or not isinstance(components, dict):
        raise CommandError("manifest_pins_invalid")
    if len(components) != 13:
        raise CommandError("component_count_invalid")

    canonical_raw, canonical_path = _read_pin(artifact_pins.get("canonical"), label="canonical")
    canonical = _json(canonical_raw, label="canonical")
    documents = canonical.get("documents")
    if not isinstance(documents, list) or len(documents) != 1:
        raise CommandError("canonical_document_scope_invalid")
    document = documents[0]
    if (
        not isinstance(document, dict)
        or document.get("ticker") != rule["ticker"]
        or document.get("publication_status") != "report_only"
        or document.get("is_active") is not False
        or not isinstance(document.get("source_sha256"), str)
        or len(document.get("source_sha256", "")) != 64
    ):
        raise CommandError("canonical_source_scope_invalid")

    bundle_raw, bundle_path = _read_pin(artifact_pins.get("review_bundle"), label="review_bundle")
    bundle = _json(bundle_raw, label="review_bundle")
    if not isinstance(bundle.get("files"), dict):
        raise CommandError("review_bundle_files_invalid")
    external_pin = artifact_pins.get("review_evidence_snapshot")
    _external_raw, external_path = _read_pin(external_pin, label="external_evidence")
    producer_raw, _producer_path = _read_pin(artifact_pins.get("producer_config"), label="producer_config")
    producer = _json(producer_raw, label="producer_config")
    semantic_digest = str(producer.get("review_export_sha256", "")).lower()
    if not semantic_digest:
        raise CommandError("review_export_digest_missing")
    if Path(str(producer.get("review_bundle", ""))) != bundle_path:
        raise CommandError("producer_bundle_path_mismatch")

    entry_raw, entry_path = _read_pin(entry, label="entrypoint")
    del entry_raw
    component_config: dict[str, dict[str, str]] = {}
    for name, pin in components.items():
        _raw, path = _read_pin(pin, label=f"component_{name}")
        component_config[str(name)] = {"path": str(path), "sha256": str(pin["sha256"]).lower()}

    query_templates = manifest.get("queries")
    template_codes = {
        item.get("business_code") for item in query_templates or () if isinstance(item, dict)
    } if isinstance(query_templates, list) else set()
    if (
        not isinstance(query_templates, list)
        or template_codes != set(rule["business_codes"])
        or len(query_templates) != len(rule["business_codes"])
        or any(
            not isinstance(item, dict)
            or item.get("ticker") != rule["ticker"]
            or item.get("document_id") != document.get("id")
            or item.get("operation") != "lookup"
            or item.get("fetch_all") is not False
            for item in query_templates
        )
    ):
        raise CommandError("query_template_scope_invalid")
    approval_raw, _approval_path = _read_pin(artifact_pins.get("human_approval"), label="human_approval")
    approval = _json(approval_raw, label="human_approval")
    review_config = producer
    snapshot = {
        "schema": SNAPSHOT_SCHEMA,
        "manifest": manifest,
        "manifest_source": {
            "filename": manifest_path.name,
            "sha256": manifest_sha,
            "base64": base64.b64encode(manifest_raw).decode("ascii"),
        },
        "unit_key": rule["unit_key"],
        "canonical": {"sha256": _sha(canonical_raw), "base64": base64.b64encode(canonical_raw).decode("ascii")},
        "review_bundle": {"sha256": _sha(bundle_raw), "base64": base64.b64encode(bundle_raw).decode("ascii")},
        "review_bundle_path": str(bundle_path),
        "review_export_sha256": semantic_digest,
        "external_evidence": {"path": str(external_path), "sha256": str(external_pin["sha256"]).lower()},
        "query_templates": query_templates,
        "review_snapshot_at": str(review_config.get("snapshot_at", "")),
        "human_approval_id": str(approval.get("approval_id") or approval.get("id") or _sha(approval_raw)),
        "human_approval_sha256": _sha(approval_raw),
        "entrypoint": {"path": str(entry_path), "sha256": str(entry["sha256"]).lower()},
        "components": component_config,
        "synthetic_only": False,
        "factual_authority_verified": False,
        "source_authority_status": "NOT_VERIFIED",
        "lifecycle": "staged",
        "is_active": False,
        "source_only": True,
    }
    return {
        "manifest": manifest,
        "manifest_rule": rule,
        "manifest_raw": manifest_raw,
        "approval_sha256": _sha(approval_raw),
        "canonical": canonical,
        "canonical_raw": canonical_raw,
        "document": document,
        "snapshot": snapshot,
    }


class Command(BaseCommand):
    help = "Import or remove the isolated VSH QT02/QT05 staged UI snapshot (dry-run unless --execute)."

    def add_arguments(self, parser):
        parser.add_argument("--manifest", default=getattr(settings, "AI_CHAT_G2_UI_TEST_MANIFEST", ""))
        parser.add_argument("--execute", action="store_true", help="Apply the isolated import/removal.")
        parser.add_argument("--remove", action="store_true", help="Remove only this test corpus namespace.")

    def handle(self, *args, **options):
        manifest_path = Path(str(options.get("manifest", "")))
        if options["remove"]:
            return self._remove(execute=options["execute"])
        payload = _load_import_payload(manifest_path)
        doc = payload["document"]
        self.stdout.write(json.dumps({
            "status": "DRY_RUN" if not options["execute"] else "IMPORTED",
            "corpus_id": CORPUS_ID,
            "ticker": payload["manifest_rule"]["ticker"],
            "business_codes": list(payload["manifest_rule"]["business_codes"]),
            "unit_key": payload["manifest_rule"]["unit_key"],
            "canonical_sha256": _sha(payload["canonical_raw"]),
            "source_sha256": doc["source_sha256"],
            "lifecycle": "staged",
            "is_active": False,
            "ordinary_acceptance": "pending",
        }, ensure_ascii=False))
        if not options["execute"]:
            return
        rule = payload["manifest_rule"]
        report_type = rule["report_type"]
        version_id = f"g2ui{rule['version_tag']}-{doc['source_sha256']}"
        source_file = str(
            doc.get("source_file")
            or Path(urlparse(str(doc.get("source_uri") or "")).path).name
            or f"{rule['ticker']}-{rule['unit_key']}-approved-source-reference"
        )[:260]
        with transaction.atomic():
            logical, _ = KnowledgeDocument.objects.update_or_create(
                tenant_key="public",
                corpus_id=CORPUS_ID,
                ticker=rule["ticker"],
                period_end="2025-12-31",
                report_type=report_type,
                consolidated=False,
                defaults={"language": "vi"},
            )
            metadata = {
                "g2_ui_snapshot": payload["snapshot"],
                "source_document_id": doc["id"],
                "source_version_id": doc["source_version_id"],
                "approved_manifest_sha256": _sha(payload["manifest_raw"]),
                "test_unit_key": rule["unit_key"],
                "source_time_basis": (
                    "source_table_observation_when_explicit_else_report_context_only"
                    if rule["unit_key"] == "qt01"
                    else "point_observation_only"
                ),
                "official_publication_verified": False,
                "rights_verified": False,
                "full_pdf_stored": False,
                "human_approval_sha256": payload["approval_sha256"],
            }
            version, created = KnowledgeDocumentVersion.objects.get_or_create(
                document=logical,
                source_sha256=doc["source_sha256"],
                defaults={
                    "version_id": version_id,
                    "content_sha256": _sha(payload["canonical_raw"]),
                    "source_uri": doc["source_uri"],
                    "source_file": source_file,
                    "source_metadata": metadata,
                    "page_count": 0,
                    "parser_version": "g2-ui-snapshot/1",
                    "normalizer_version": "g2-ui-snapshot/1",
                    "chunker_version": "g2-ui-snapshot/1",
                    "lifecycle": KnowledgeDocumentVersion.Lifecycle.STAGED,
                    "mechanical_acceptance": "pending",
                    "retrieval_acceptance": "pending",
                    "answer_acceptance": "pending",
                    "is_active": False,
                    "published_at": None,
                },
            )
            if not created:
                if version.is_active or version.lifecycle == KnowledgeDocumentVersion.Lifecycle.PUBLISHED:
                    raise CommandError("refusing_to_modify_nonstaged_version")
                for field, value in {
                    "version_id": version_id,
                    "content_sha256": _sha(payload["canonical_raw"]),
                    "source_uri": doc["source_uri"],
                    "source_file": source_file,
                    "source_metadata": metadata,
                    "page_count": 0,
                    "parser_version": "g2-ui-snapshot/1",
                    "normalizer_version": "g2-ui-snapshot/1",
                    "chunker_version": "g2-ui-snapshot/1",
                    "lifecycle": KnowledgeDocumentVersion.Lifecycle.STAGED,
                    "mechanical_acceptance": "pending",
                    "retrieval_acceptance": "pending",
                    "answer_acceptance": "pending",
                    "is_active": False,
                    "published_at": None,
                }.items():
                    setattr(version, field, value)
                version.save()

    def _remove(self, *, execute: bool):
        versions = KnowledgeDocumentVersion.objects.filter(document__tenant_key="public", document__corpus_id=CORPUS_ID)
        removable_ids = []
        for version in versions.select_related("document"):
            metadata = version.source_metadata if isinstance(version.source_metadata, dict) else {}
            snapshot = metadata.get("g2_ui_snapshot")
            if not isinstance(snapshot, dict) or snapshot.get("schema") != SNAPSHOT_SCHEMA or version.is_active:
                raise CommandError("namespace_contains_unowned_or_active_version")
            removable_ids.append(version.pk)
        self.stdout.write(json.dumps({"status": "DRY_RUN" if not execute else "REMOVED", "corpus_id": CORPUS_ID, "versions": len(removable_ids)}, ensure_ascii=False))
        if not execute:
            return
        with transaction.atomic():
            KnowledgeDocumentVersion.objects.filter(pk__in=removable_ids).delete()
            KnowledgeDocument.objects.filter(tenant_key="public", corpus_id=CORPUS_ID).delete()
