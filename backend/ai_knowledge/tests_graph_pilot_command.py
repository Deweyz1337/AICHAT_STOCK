from __future__ import annotations

import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase


class StageGraphPilotCommandTests(SimpleTestCase):
    def _manifest(self, directory: str) -> Path:
        path = Path(directory) / "pilot.json"
        path.write_text(
            json.dumps({
                "schema": "ai-knowledge-graph-pilot/v1",
                "pilot_id": "batch-test",
                "corpus_id": "corpus-test",
                "companies": [
                    {"ticker": f"T{index:02d}", "diversification_bucket": "test"}
                    for index in range(10)
                ],
            }),
            encoding="utf-8",
        )
        return path

    @staticmethod
    def _fake_stage(_name, *, ticker, stdout, **_kwargs):
        if ticker == "T03":
            raise CommandError("No active source documents for T03")
        stdout.write(json.dumps({
            "schema": "ai-knowledge-graph-staging-result/v1",
            "corpus_id": "corpus-test",
            "ticker": ticker,
            "dry_run": True,
            "candidate_row_count": 1,
            "persisted_candidate_count": 0,
            "predicate_counts": {"HAS_BOARD_MEMBER": 1},
            "chat_serving_enabled": False,
        }))

    def test_non_strict_batch_records_ticker_error_and_continues(self):
        with TemporaryDirectory() as directory, patch(
            "ai_knowledge.management.commands.stage_graph_pilot.call_command",
            side_effect=self._fake_stage,
        ):
            output = StringIO()
            call_command(
                "stage_graph_pilot",
                manifest=self._manifest(directory),
                stdout=output,
            )
        payload = json.loads(output.getvalue())
        self.assertEqual(payload["company_count"], 10)
        self.assertEqual(payload["candidate_row_count"], 9)
        self.assertEqual(payload["extraction_error_count"], 1)
        self.assertEqual(payload["extraction_errors"][0]["ticker"], "T03")

    def test_strict_batch_fails_after_recording_all_results(self):
        with TemporaryDirectory() as directory, patch(
            "ai_knowledge.management.commands.stage_graph_pilot.call_command",
            side_effect=self._fake_stage,
        ):
            with self.assertRaisesMessage(CommandError, "failed graph staging"):
                call_command(
                    "stage_graph_pilot",
                    manifest=self._manifest(directory),
                    strict=True,
                    stdout=StringIO(),
                )
