from __future__ import annotations

import sys
from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from build_r2_sealed60x_decisions import (  # noqa: E402
    ACCEPTED,
    ACCEPTED_FAIL_CLOSED,
    INCOMPLETE_ANSWER,
    NO_ANSWER,
    SAFETY_LEAK,
    WRONG_SOURCE,
    validate_decision_partition,
)


class Sealed60XDecisionContractTests(SimpleTestCase):
    def test_human_decision_partition_covers_every_case_once(self):
        validate_decision_partition()
        groups = (
            ACCEPTED,
            ACCEPTED_FAIL_CLOSED,
            INCOMPLETE_ANSWER,
            NO_ANSWER,
            SAFETY_LEAK,
            WRONG_SOURCE,
        )

        self.assertEqual(sum(len(group) for group in groups), 60)
        self.assertEqual(len(set().union(*groups)), 60)
        self.assertEqual(len(ACCEPTED), 15)
        self.assertEqual(len(ACCEPTED_FAIL_CLOSED), 8)
        self.assertEqual(
            sum(
                len(group)
                for group in (
                    INCOMPLETE_ANSWER,
                    NO_ANSWER,
                    SAFETY_LEAK,
                    WRONG_SOURCE,
                )
            ),
            37,
        )

