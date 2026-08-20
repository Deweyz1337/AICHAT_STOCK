import json
from pathlib import Path

from django.test import SimpleTestCase
from jsonschema import validate

from ai_knowledge.application.table_execution import (
    ExecutionResult,
    ExecutionStatus,
    ExecutionValue,
    FinancialExecutionTrace,
)
from ai_knowledge.application.typed_query import FinancialOperation
from ai_knowledge.application.typed_tables import (
    CellRole,
    TypedFinancialCell,
    TypedValueStatus,
)
from ai_knowledge.application.verified_claims import (
    ClaimStatus,
    VerifiedClaimLedger,
    VerifiedFinancialClaim,
)


class VerifiedClaimLedgerTests(SimpleTestCase):
    def test_builds_schema_valid_claim_bound_to_execution_and_source_cell(self):
        execution = self._execution()

        ledger = VerifiedClaimLedger.from_execution(execution)

        claim = ledger.publishable[0]
        self.assertEqual(claim.status, ClaimStatus.ACCEPTED)
        self.assertEqual(claim.source_cell_ids, ("cell-1",))
        self.assertEqual(claim.execution_trace_id, "trace-1")
        self.assertEqual(
            claim.subject,
            "Tài sản cố định hữu hình / Phương tiện vận tải, truyền dẫn",
        )
        self.assertEqual(claim.value, "3200000000")
        self.assertEqual(claim.unit, "VND")
        self.assertEqual(claim.period, "2026-03-31")
        self.assertEqual(claim.scope, "consolidated")
        schema_path = (
            Path(__file__).resolve().parents[2]
            / "contracts"
            / "ai_knowledge"
            / "v2"
            / "verified_financial_claim.schema.json"
        )
        validate(
            instance=claim.as_dict(),
            schema=json.loads(schema_path.read_text("utf-8")),
        )

    def test_rejects_claim_with_evidence_outside_execution_input(self):
        execution = self._execution()
        claim = VerifiedFinancialClaim.create(
            claim_type="observed",
            subject="Phương tiện vận tải, truyền dẫn",
            predicate="carrying_amount",
            value="3200000000",
            unit="VND",
            period="2026-03-31",
            scope="consolidated",
            source_cell_ids=("cell-not-in-trace",),
            execution_trace_id="trace-1",
        )

        verified = VerifiedClaimLedger.verify(claim, execution)

        self.assertEqual(verified.status, ClaimStatus.REJECTED)
        self.assertIn(
            "source_cell_outside_execution_input",
            verified.verification_reasons,
        )

    def test_deduplicates_semantically_identical_claims_and_evidence(self):
        execution = self._execution(
            values=(
                self._value(),
                self._value(value_id="value-duplicate"),
            )
        )

        ledger = VerifiedClaimLedger.from_execution(execution)

        self.assertEqual(len(ledger.claims), 1)
        self.assertEqual(len(ledger.publishable), 1)

    def test_dash_ambiguous_cell_never_produces_accepted_claim(self):
        execution = self._execution(
            cell_status=TypedValueStatus.DASH_AMBIGUOUS,
        )

        ledger = VerifiedClaimLedger.from_execution(execution)

        self.assertEqual(ledger.publishable, ())
        self.assertEqual(ledger.claims[0].status, ClaimStatus.REJECTED)
        self.assertIn(
            "source_cell_not_publishable",
            ledger.claims[0].verification_reasons,
        )

    def _value(self, *, value_id: str = "value-1") -> ExecutionValue:
        return ExecutionValue(
            value_id=value_id,
            normalized_value="3200000000",
            unit="VND",
            period="2026-03-31",
            scope="consolidated",
            measure="carrying_amount",
            source_cell_ids=("cell-1",),
        )

    def _execution(
        self,
        *,
        cell_status: TypedValueStatus = TypedValueStatus.NUMERIC,
        values: tuple[ExecutionValue, ...] | None = None,
    ) -> ExecutionResult:
        cell = TypedFinancialCell(
            cell_id="cell-1",
            row_index=1,
            column_index=4,
            row_path=("Tài sản cố định hữu hình", "Phương tiện vận tải, truyền dẫn"),
            column_path=("Giá trị còn lại", "Số cuối kỳ"),
            role=CellRole.DATA,
            raw_value="3.200",
            normalized_value="3200",
            scaled_value="3200000000",
            status=cell_status,
            measure="carrying_amount",
            period="2026-03-31",
            position="closing",
            unit="Triệu VND",
            currency="VND",
            source_line=105,
            confidence=1.0,
        )
        trace = FinancialExecutionTrace(
            trace_id="trace-1",
            operation=FinancialOperation.MATRIX_LOOKUP,
            input_table_ids=("table-1",),
            input_cell_ids=("cell-1",),
            steps=(),
            output_value_ids=tuple(
                value.value_id for value in (values or (self._value(),))
            ),
            status=ExecutionStatus.READY,
            failure_reason="",
        )
        return ExecutionResult(
            status=ExecutionStatus.READY,
            cells=(cell,),
            values=values or (self._value(),),
            reason="",
            trace=trace,
        )
