from dataclasses import replace
from types import SimpleNamespace

from django.test import SimpleTestCase

from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.service import _route_observability
from ai_chat.domain.contracts import Answer, EvidenceReceipt


class RouteEvidenceTelemetryTests(SimpleTestCase):
    def test_catalog_preserves_explicit_empty_contributor_list(self):
        import importlib.util
        from pathlib import Path
        path = Path(__file__).resolve().parents[2] / "scripts" / "run_r3_live_catalog.py"
        spec = importlib.util.spec_from_file_location("r3_catalog_telemetry_test", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        answer = {"state": "full", "routing": {"answering_routes": []}, "evidence": [{"id": "e1"}]}
        self.assertEqual(module.observed_routes(answer, "relationship_graph")["answering"], [])
        self.assertEqual(module.observed_routes({"state": "full"}, "relationship_graph")["answering"], [])

    def answer(self, route, *, state="full", evidence=True):
        return Answer(
            state=state, text=route,
            capability_id="relationship_graph" if route == "R3" else "document_explanation",
            claims=({"component": route},),
            evidence=(EvidenceReceipt(route, "document", "test", route),) if evidence else (),
        )

    def routes(self, answer):
        return _route_observability(SimpleNamespace(execution_plan=None), answer, None)["answering_routes"]

    def test_full_component_without_evidence_is_not_a_contributor(self):
        for empty_route in ("R2", "R3"):
            with self.subTest(empty_route=empty_route):
                result = DeterministicExecutor._compose_relationship_document(
                    self.answer("R3", evidence=empty_route != "R3"),
                    self.answer("R2", evidence=empty_route != "R2"),
                )
                contributor = "R2" if empty_route == "R3" else "R3"
                self.assertEqual(self.routes(result), [contributor])
                self.assertEqual(result.claims, ({"component": contributor},))

    def test_both_evidence_bound_components_contribute(self):
        result = DeterministicExecutor._compose_relationship_document(self.answer("R3"), self.answer("R2"))
        self.assertEqual(self.routes(result), ["R2", "R3"])
        trimmed = replace(result, evidence=(result.evidence[0],))
        self.assertEqual(self.routes(trimmed), ["R3"])
        self.assertEqual(self.routes(replace(result, state="insufficient")), [])

    def test_no_evidence_means_no_answering_routes(self):
        result = DeterministicExecutor._compose_relationship_document(
            self.answer("R3", evidence=False), self.answer("R2", evidence=False),
        )
        self.assertEqual(self.routes(result), [])
        self.assertEqual(self.routes(self.answer("R2", evidence=False)), [])

    def test_insufficient_component_cannot_contribute_claims_or_evidence(self):
        result = DeterministicExecutor._compose_relationship_document(
            self.answer("R3", state="insufficient"), self.answer("R2"),
        )
        self.assertEqual(self.routes(result), ["R2"])
        self.assertEqual([receipt.evidence_id for receipt in result.evidence], ["R2"])
        self.assertEqual(result.claims, ({"component": "R2"},))
