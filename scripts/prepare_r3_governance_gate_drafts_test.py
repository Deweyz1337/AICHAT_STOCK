"""DB-free tests for non-applicable identity/source gate drafts."""

from __future__ import annotations

import sys
import os
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
BACKEND = SCRIPTS.parent / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_chat_r2_e2e")
import django

django.setup()

from prepare_r3_governance_gate_drafts import (  # noqa: E402
    DRAFT_SCHEMA,
    TARGETS,
    _identity_draft,
    _source_draft,
    strict_name,
)


class GovernanceGateDraftTests(unittest.TestCase):
    def test_draft_schema_cannot_be_consumed_as_live_gate_review(self):
        self.assertNotEqual(DRAFT_SCHEMA, "ai-knowledge-graph-gate-review/v1")

    def test_exact_five_sources_are_bounded(self):
        self.assertEqual(set(TARGETS), {"CHP", "DLG", "MHC", "SVT", "VID"})

    def test_identity_draft_is_not_an_approval(self):
        record = {
            "source_evidence": {
                "official_url": "urn:local-md:chunk:" + "a" * 64,
                "roster_official_url": "urn:local-md:chunk:" + "b" * 64,
                "disclosure_chunk_id": "a" * 64,
                "roster_chunk_id": "b" * 64,
                "roster_content_sha256": "c" * 64,
            }
        }
        entity = type("Entity", (), {
            "id": "entity-id",
            "entity_type": "person",
            "review_status": "pending",
            "canonical_name": "Ông Tuấn",
        })()
        version = type("Version", (), {
            "document": type("Document", (), {"ticker": "CHP"})(),
            "version_id": TARGETS["CHP"]["version_id"],
            "source_metadata": {"company_name": "Công ty Cổ phần X"},
        })()
        candidate = type("Candidate", (), {
            "id": "candidate-id",
            "object": entity,
            "attributes": {"raw_line": "| Ông Tuấn | Tổng Giám đốc |"},
        })()
        payload = _identity_draft(
            record=record,
            version=version,
            candidate=candidate,
            entity=entity,
            kind="executive_candidate_context",
            first_page={"chunk_id": "d" * 64},
            reviewer_id="reviewer",
        )
        self.assertEqual(payload["proposal_status"], "draft_not_approved")
        self.assertEqual(payload["proposed_decision"], "accepted")
        self.assertNotIn("decision", payload)
        self.assertEqual(strict_name("Ông Tuấn"), "tuấn")

    def test_rights_draft_is_explicitly_local_development_only(self):
        record = {
            "reporting_period_end": "2025-12-31",
            "source_file": "DLG.pdf",
            "source_evidence": {
                "official_url": "urn:local-md:chunk:" + "a" * 64,
                "roster_official_url": "urn:local-md:chunk:" + "b" * 64,
                "disclosure_chunk_id": "a" * 64,
                "roster_chunk_id": "b" * 64,
                "roster_content_sha256": "c" * 64,
                "disclosure_sentence": "Thông tin này công bố vào ngày 30/03/2026",
                "publication_date": "2026-03-30",
            },
        }
        version = type("Version", (), {
            "document": type("Document", (), {"ticker": "DLG"})(),
            "version_id": TARGETS["DLG"]["version_id"],
        })()
        payload = _source_draft(
            record,
            version,
            "rights",
            disclosure_date=__import__("datetime").date(2026, 3, 30),
            reviewer_id="reviewer",
            first_page={"chunk_id": "d" * 64},
        )
        self.assertEqual(payload["proposal_status"], "draft_not_approved")
        self.assertEqual(payload["rights_policy"], "approved-test")
        self.assertEqual(payload["rights_scope"], "local-development-only")
        self.assertNotIn("decision", payload)


if __name__ == "__main__":
    unittest.main()
