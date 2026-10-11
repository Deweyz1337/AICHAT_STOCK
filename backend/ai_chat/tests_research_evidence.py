"""Negative semantic and rights cases, independent of storage/pipeline implementation."""
import json
import unittest
from dataclasses import FrozenInstanceError, replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker, ValidationError

from ai_chat.application.research.evidence import admit_observation, validate_artifact
from ai_chat.domain.research_contracts import ResearchContractError, canonical_request_hash
from ai_chat.domain.research_evidence import (
    CandidateObservation, ResearchArtifactManifest, ResearchEvidenceReference,
    ResearchEvidenceRequirement, ResearchFinding, ResearchSourceGrant,
)
from ai_chat.domain.research_execution import ResearchAuthority
from ai_chat.infrastructure.research_fixture import FixtureResearchSourceAuthority
from ai_chat.tests_research_contracts import make_request
from ai_chat.tests_research_lifecycle import NOW, make_plan, make_run


def evidence_fixture(authority=None):
    authority = authority or ResearchAuthority("tenant-a", "principal-a", 1, 2, True)
    requirement = ResearchEvidenceRequirement("root-1", "VCB", date(2025, 1, 1), date(2025, 12, 31), "year", "consolidated", "VND")
    reference = ResearchEvidenceReference("ev-1", "root-1", "VCB", "fixture", "synthetic-source", "fixture/v1", "b" * 64,
        "synthetic:revenue:2025", requirement.period_start, requirement.period_end, "year", date(2026, 1, 2),
        "consolidated", "VND", "exact")
    candidate = CandidateObservation(reference, "Synthetic reported revenue", Decimal("123.456789"))
    grant = ResearchSourceGrant(authority.tenant_id, authority.principal_id, reference.source_id, reference.source_version,
        reference.source_hash, authority.authorization_epoch, authority.policy_epoch, 1, NOW + timedelta(days=1),
        True, False, True, True, True, True, True, True)
    return authority, requirement, candidate, grant


class ResearchEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.authority, self.requirement, self.candidate, self.grant = evidence_fixture()
        self.source = FixtureResearchSourceAuthority((self.grant,))
        self.request = make_request()
        self.plan = make_plan(request_hash=canonical_request_hash(self.request))
        self.run = make_run("publishing", request_hash=self.plan.request_hash)

    def admit(self, candidate=None, source=None, fixture_allowed=True):
        return admit_observation(candidate or self.candidate, self.requirement, self.request, self.authority,
            source or self.source, now=NOW, fixture_allowed=fixture_allowed)

    def artifact(self):
        admitted = self.admit()
        finding = ResearchFinding("f-1", "root-1", "fact", self.candidate.text, ("ev-1",), self.candidate.value)
        return ResearchArtifactManifest(self.run.run_id, self.plan.request_hash, 1, self.request.as_of,
            "full", (finding,), (admitted,), (), ("Synthetic data",), "fixture-synthesis/v1", True)

    def validate(self, artifact, source=None):
        return validate_artifact(artifact, self.request, self.plan, self.run, self.authority,
                                 source or self.source, now=NOW, fixture_allowed=True)

    def test_valid_admission_and_artifact_roundtrip(self):
        artifact = self.artifact()
        self.validate(artifact)
        self.assertEqual(ResearchArtifactManifest.from_dict(json.loads(json.dumps(artifact.to_dict()))), artifact)
        self.assertEqual(len(artifact.content_hash), 64)

    def test_wrong_entity_period_kind_scope_unit_and_obligation_are_rejected(self):
        for field, value in (("entity_id", "HPG"), ("period_start", date(2025, 7, 1)),
                ("period_kind", "ytd"), ("scope", "standalone"), ("unit", "million_VND"), ("obligation_id", "other")):
            with self.subTest(field=field), self.assertRaises(ResearchContractError):
                self.admit(replace(self.candidate, reference=replace(self.candidate.reference, **{field: value})))

    def test_point_in_time_and_partial_coverage_are_not_complete(self):
        for overrides in ({"known_as_of": date(2026, 10, 6)}, {"coverage": "partial", "missing": ("unit-2",)},
                          {"coverage": "none"}, {"coverage": "error"}):
            with self.subTest(overrides=overrides), self.assertRaises(ResearchContractError):
                self.admit(replace(self.candidate, reference=replace(self.candidate.reference, **overrides)))

    def test_each_source_right_revocation_expiry_and_epoch_is_checked(self):
        cases = [{field: False} for field in ("published", "access", "process", "persist", "raw_display", "derived_display")]
        cases += [{"revoked": True}, {"valid_until": NOW}, {"authorization_epoch": 0}, {"policy_epoch": 1},
                  {"source_hash": "c" * 64}]
        for overrides in cases:
            with self.subTest(overrides=overrides), self.assertRaises(ResearchContractError):
                self.admit(source=FixtureResearchSourceAuthority((replace(self.grant, **overrides),)))

    def test_fixture_and_cross_owner_access_fail_closed(self):
        with self.assertRaises(ResearchContractError):
            self.admit(fixture_allowed=False)
        with self.assertRaises(ResearchContractError):
            self.admit(source=FixtureResearchSourceAuthority((replace(self.grant, principal_id="other"),)))

    def test_citation_cannot_certify_invented_number_or_statement(self):
        artifact = self.artifact()
        for changes in ({"value": Decimal("999")}, {"text": "Invented cause"}, {"evidence_ids": ("fake",)},
                        {"kind": "inference"}, {"kind": "assumption"}):
            with self.subTest(changes=changes), self.assertRaises(ResearchContractError):
                self.validate(replace(artifact, findings=(replace(artifact.findings[0], **changes),)))

    def test_hidden_gaps_duplicate_ids_and_false_fixture_label_fail(self):
        artifact = self.artifact()
        cases = [replace(artifact, findings=()), replace(artifact, findings=artifact.findings * 2),
                 replace(artifact, evidence=artifact.evidence * 2), replace(artifact, fixture=False),
                 replace(artifact, answer_state="partial")]
        for item in cases:
            with self.assertRaises(ResearchContractError):
                self.validate(item)

    def test_insufficient_output_requires_explicit_gaps_and_limitations(self):
        artifact = replace(self.artifact(), findings=(), evidence=(), answer_state="insufficient", missing_obligations=("root-1",))
        self.validate(artifact)
        with self.assertRaises(ResearchContractError):
            self.validate(replace(artifact, limitations=()))

    def test_rights_rechecked_at_publication_and_source_epoch_cannot_change(self):
        for changes in ({"source_epoch": 2}, {"revoked": True}):
            with self.assertRaises(ResearchContractError):
                self.validate(self.artifact(), FixtureResearchSourceAuthority((replace(self.grant, **changes),)))

    def test_strict_types_immutability_and_unknown_wire_fields(self):
        with self.assertRaises(FrozenInstanceError):
            self.candidate.text = "changed"
        for changes in ({"value": 1.2}, {"value": True}, {"value": Decimal("NaN")}):
            with self.assertRaises(ResearchContractError):
                replace(self.candidate, **changes)
        raw = self.candidate.to_dict()
        raw["accepted"] = True
        with self.assertRaises(ResearchContractError):
            CandidateObservation.from_dict(raw)
        with self.assertRaises(ResearchContractError):
            replace(self.grant, source_epoch=True)

    def test_evidence_wire_schema_parity_and_negative_shapes(self):
        path = Path(__file__).resolve().parents[2] / "contracts/ai_chat/research/v1/research_evidence.schema.json"
        schema = json.loads(path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        cases = (("reference", self.candidate.reference.to_dict()), ("observation", self.candidate.to_dict()),
                 ("grant", self.grant.to_dict()), ("accepted_evidence", self.admit().to_dict()), ("artifact", self.artifact().to_dict()))
        for key, raw in cases:
            validator = Draft202012Validator({**schema, "$ref": f"#/$defs/{key}"}, format_checker=FormatChecker())
            validator.validate(raw)
            with self.assertRaises(ValidationError):
                validator.validate({**raw, "accepted": True})
