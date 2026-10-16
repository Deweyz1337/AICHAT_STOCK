"""Closed source-table rules must not replace general partial-list semantics."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch
from ai_chat.application.answer_validation import _operation_satisfied
from ai_chat.tests_request_routing_status import _topic_answer, _topic_obligation


class ListOperationScopeTests(TestCase):
    def setUp(self):
        obligation = _topic_obligation(topic="collateral_assets", operation="list")
        self.requirements = obligation.requirements
        self.answer = _topic_answer(obligation, complete=False, facts=({
            "kind": "collateral", "asset_or_project": "Dự án A", "relationship": "collateral_for_debt",
            "amount": "1176.2", "amount_unit": "tỷ đồng"},))

    def test_unrelated_table_claim_does_not_hijack_matched_collateral(self):
        unrelated = {"g2_source_table_coverage": True, "concept_id": "subsidiaries"}
        answer = replace(self.answer, claims=(*self.answer.claims, unrelated))
        self.assertTrue(_operation_satisfied(self.requirements, answer, {}, {0}))

    def test_forged_table_marker_cannot_use_general_list_fallback(self):
        claim = {**self.answer.claims[0], "g2_source_table_coverage": True, "complete": True}
        answer = replace(self.answer, claims=(claim,), routing_metadata={"complete": True})
        self.assertFalse(_operation_satisfied(self.requirements, answer, {}, {0}))

    def test_stripped_marker_with_retained_scope_still_requires_closed_table(self):
        claim = {**self.answer.claims[0], "g2_source_table_coverage_scope": {}, "complete": True}
        answer = replace(self.answer, claims=(claim,), routing_metadata={"complete": True})
        self.assertFalse(_operation_satisfied(self.requirements, answer, {}, {0}))

    def test_complete_set_does_not_accept_a_single_partial_row(self):
        self.assertFalse(_operation_satisfied(replace(self.requirements, operation="complete_set"), self.answer, {}, {0}))

    def test_six_rows_and_complete_labels_do_not_replace_source_binding(self):
        ids = [f"row-{index}" for index in range(6)]
        claims = tuple({"g2_source_table_coverage": True, "source_observation_assertion_id": key,
                        "g2_source_table_coverage_operation": "list",
                        "g2_source_table_coverage_scope": {"selected_assertion_ids": ids}} for key in ids)
        answer = replace(self.answer, claims=claims,
            routing_metadata={"complete_source_coverage": True, "coverage_status": "complete_disclosed_list"})
        with patch("ai_chat.application.answer_validation._g2_sh01_closed_table_coverage_binding", return_value=False):
            self.assertFalse(_operation_satisfied(self.requirements, answer, {}, set(range(6))))
        with patch("ai_chat.application.answer_validation._g2_sh01_closed_table_coverage_binding", return_value=True):
            self.assertTrue(_operation_satisfied(self.requirements, answer, {}, set(range(6))))
