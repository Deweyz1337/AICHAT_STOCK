from __future__ import annotations

import sys
from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from validate_r2_sealed60x_catalog import (  # noqa: E402
    build_freeze_manifest,
    validate_direct_source_audit,
    validate_source_reviews,
)


class Sealed60XCatalogValidationTests(SimpleTestCase):
    def test_freeze_manifest_records_immutable_inputs(self):
        manifest = build_freeze_manifest(
            catalog_sha256="a" * 64,
            source_review_sha256="b" * 64,
            exclusion_inventory_sha256="c" * 64,
            direct_source_audit_sha256="d" * 64,
        )

        self.assertEqual(manifest["status"], "frozen_pending_sealed_run")
        self.assertEqual(
            manifest["artifacts"]["catalog"]["sha256"],
            "a" * 64,
        )
        self.assertFalse(manifest["sealed_run_executed"])

    def test_direct_source_audit_must_bind_current_catalog_hash(self):
        failures = validate_direct_source_audit(
            {
                "schema": "r2-sealed60x-direct-source-audit/v2",
                "catalog_sha256": "a" * 64,
                "case_count": 60,
                "failure_count": 0,
            },
            catalog_sha256="b" * 64,
        )

        self.assertIn("direct_source_audit_catalog_mismatch", failures)

    def test_direct_source_audit_rejects_summary_without_case_rows(self):
        failures = validate_direct_source_audit(
            {
                "schema": "r2-sealed60x-direct-source-audit/v2",
                "catalog_sha256": "a" * 64,
                "case_count": 60,
                "verified_count": 60,
                "failure_count": 0,
                "failures": [],
                "cases": [],
            },
            catalog_sha256="a" * 64,
        )

        self.assertIn("invalid_direct_source_audit_rows", failures)

    def test_source_reviews_cover_every_case_once(self):
        cases = [
            {"case_id": "sealed60x-01"},
            {"case_id": "sealed60x-02"},
        ]
        reviews = {
            "reviews": [
                {
                    "case_id": "sealed60x-01",
                    "decision": "source_verified",
                    "reviewer_role": "analyst",
                    "source_refs": ["source:1"],
                    "rationale": "checked",
                },
                {
                    "case_id": "sealed60x-02",
                    "decision": "source_verified",
                    "reviewer_role": "analyst",
                    "source_refs": ["source:2"],
                    "rationale": "checked",
                },
            ]
        }

        self.assertEqual(validate_source_reviews(cases, reviews), ())

    def test_source_reviews_reject_duplicate_and_missing_review(self):
        cases = [
            {"case_id": "sealed60x-01"},
            {"case_id": "sealed60x-02"},
        ]
        reviews = {
            "reviews": [
                {
                    "case_id": "sealed60x-01",
                    "decision": "source_verified",
                    "reviewer_role": "analyst",
                    "source_refs": ["source:1"],
                    "rationale": "checked",
                },
                {
                    "case_id": "sealed60x-01",
                    "decision": "source_verified",
                    "reviewer_role": "analyst",
                    "source_refs": ["source:1"],
                    "rationale": "checked",
                },
            ]
        }

        failures = validate_source_reviews(cases, reviews)

        self.assertIn("duplicate_source_review:sealed60x-01", failures)
        self.assertIn("missing_source_review:sealed60x-02", failures)
