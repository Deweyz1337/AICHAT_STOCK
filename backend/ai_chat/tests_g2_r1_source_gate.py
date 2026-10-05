from __future__ import annotations

from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings

from ai_chat.application.factory import (
    _g2_test_local_r1_auxiliary_ports,
    build_chat_service,
)
from ai_chat.infrastructure.g2_test_r1_ports import G2TestReadOnlyPort
from ai_chat.infrastructure.g2_test_snapshot_repository import (
    G2TestSnapshotRelationshipRepository,
)


class G2R1SourceGateTests(SimpleTestCase):
    @override_settings(
        AI_CHAT_LOCAL_STRUCTURED_R1=True,
        AI_CHAT_G2_TEST_R1_AUXILIARY_PORTS_ENABLED=True,
        AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED=True,
        AI_CHAT_R2_DOCUMENT_ENABLED=True,
        AI_KNOWLEDGE_TYPED_TABLE_QA_V2_ENABLED=True,
        AI_CHAT_R3_RELATIONSHIP_ENABLED=True,
        AI_CHAT_R2_HYBRID_ENABLED=False,
        AI_CHAT_SEMANTIC_PLANNER_ENABLED=False,
    )
    def test_test_profile_wires_all_existing_r1_ports_and_keeps_snapshot_path(self):
        service = build_chat_service()
        executor = service.executor

        self.assertEqual(
            set(_g2_test_local_r1_auxiliary_ports()),
            {
                "market_repository",
                "market_snapshot_repository",
                "macro_repository",
                "factor_repository",
                "screener_repository",
                "performance_repository",
                "valuation_repository",
                "profile_repository",
                "corporate_action_repository",
                "factor_ranking_repository",
            },
        )
        self.assertTrue(all((
            executor._market,
            executor._market_snapshot_handler._repository,
            executor._macro_handler._repository,
            executor._factor,
            executor._screener,
            executor._performance_handler._repository,
            executor._valuation_handler._repository,
            executor._profile_handler._repository,
            executor._corporate_action_handler._repository,
            executor._factor_ranking_handler._repository,
        )))
        self.assertIsInstance(executor._relationship, G2TestSnapshotRelationshipRepository)
        self.assertIsNotNone(executor._document)

    @override_settings(AI_CHAT_G2_TEST_R1_AUXILIARY_PORTS_ENABLED=True)
    def test_unavailable_source_returns_each_port_empty_shape_not_disabled_port(self):
        ports = _g2_test_local_r1_auxiliary_ports()
        with patch(
            "ai_chat.infrastructure.g2_test_r1_ports.clawdata_read_source_available",
            return_value=False,
        ):
            self.assertEqual(ports["market_repository"].fetch_candles("TCB"), [])
            self.assertFalse(ports["market_snapshot_repository"].fetch_daily_summary("2026-10-05")["ok"])
            self.assertEqual(
                ports["macro_repository"].fetch_snapshot("2026-10-05", "2026-10-05", ["GDP"])["facts"],
                [],
            )
            self.assertEqual(ports["factor_repository"].fetch_summary()["rows"], [])
            self.assertEqual(ports["screener_repository"].screen({"roe_min": 10})["results"], [])
            self.assertEqual(ports["performance_repository"].fetch_summary("TCB", "2026-10-05")["facts"], [])
            self.assertFalse(ports["valuation_repository"].fetch_snapshot("TCB", "2026-10-05")["ok"])
            self.assertIsNone(ports["profile_repository"].fetch_profile("TCB"))
            self.assertEqual(ports["corporate_action_repository"].fetch_history("TCB", "2026-10-05")["rows"], [])
            self.assertEqual(ports["factor_ranking_repository"].fetch_ranking("2026-10-05")["rows"], [])

    def test_available_source_delegates_and_does_not_swallow_adapter_errors(self):
        delegate = Mock()
        delegate.fetch_candles.return_value = [{"close": "1"}]
        port = G2TestReadOnlyPort(
            delegate,
            {"fetch_candles": lambda *_args, **_kwargs: []},
            database_alias="default",
        )
        with patch(
            "ai_chat.infrastructure.g2_test_r1_ports.clawdata_read_source_available",
            return_value=True,
        ):
            self.assertEqual(port.fetch_candles("TCB"), [{"close": "1"}])
            delegate.fetch_candles.assert_called_once_with("TCB")
            delegate.fetch_candles.side_effect = ValueError("query contract error")
            with self.assertRaisesRegex(ValueError, "query contract error"):
                port.fetch_candles("TCB")
