from dataclasses import replace

from django.test import SimpleTestCase

from ai_knowledge.application.coordinate_resolver import (
    FinancialCoordinateResolver,
)
from ai_knowledge.application.financial_coordinates import ResolutionStatus
from ai_knowledge.application.typed_query import (
    AnswerShape,
    FinancialOperandSpec,
    FinancialOperation,
    FinancialQueryPlanV2,
    QueryConstraint,
)
from ai_knowledge.application.typed_tables import (
    CellRole,
    TypedFinancialCell,
    TypedFinancialTable,
    TypedValueStatus,
)


class FinancialCoordinateResolverTests(SimpleTestCase):
    def setUp(self):
        self.resolver = FinancialCoordinateResolver()

    def test_wrong_table_cannot_win_with_higher_generic_overlap(self):
        operand = self._operand(
            table_title_terms=("tiền và các khoản tương đương tiền",),
            row_dimensions=(QueryConstraint("row_role", "total"),),
        )
        correct = self._table(
            table_id="cash-total",
            title="Tiền và các khoản tương đương tiền",
            row_path=("Cộng",),
            value="100",
        )
        wrong = self._table(
            table_id="cash-details",
            title="Các khoản tiền gửi",
            row_path=("Cộng tiền và các khoản tương đương tiền",),
            value="999",
        )

        result = self.resolver.resolve(
            self._plan(operands=(operand,)),
            (wrong, correct),
        )

        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(
            result.resolved[0].coordinate.identity.table_id,
            "cash-total",
        )

    def test_total_operand_rejects_child_row(self):
        operand = self._operand(
            row_dimensions=(QueryConstraint("row_role", "total"),),
        )
        table = self._table(
            table_id="inventory",
            title="Hàng tồn kho",
            row_path=("Cộng",),
            value="100",
        )
        child = replace(
            table.cells[0],
            cell_id="child",
            row_index=2,
            # "Công" in an organisation name must not satisfy the legacy
            # Vietnamese total-row synonym "Cộng".
            row_path=("Ngân hàng Công Thương Việt Nam", "Khoản vay 1"),
            scaled_value="80",
            normalized_value="80",
        )
        table = replace(table, cells=(child, table.cells[0]))

        result = self.resolver.resolve(
            self._plan(operands=(operand,)),
            (table,),
        )

        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(
            result.resolved[0].coordinate.cell.row_path,
            ("Cộng",),
        )

    def test_materially_distinct_coordinates_return_typed_ambiguity(self):
        operand = self._operand()
        first = self._table(table_id="a", title="Hàng tồn kho")
        second = self._table(
            table_id="b",
            title="Hàng tồn kho",
            value="200",
        )

        result = self.resolver.resolve(
            self._plan(operands=(operand,)),
            (first, second),
        )

        self.assertEqual(result.status, ResolutionStatus.AMBIGUOUS)
        self.assertIn("table_id", result.conflicting_dimensions)
        self.assertEqual(len(result.alternatives), 2)

    def test_equivalent_coordinates_in_repeated_subtables_are_collapsed(self):
        operand = self._operand()
        later = replace(
            self._table(table_id="later", title="Cho vay khách hàng"),
            document_version_id="sha256:doc",
            source_locator="sha256:doc:page:24:lines:5-10",
        )
        earlier = replace(
            self._table(table_id="earlier", title="Cho vay khách hàng"),
            document_version_id="sha256:doc",
            source_locator="sha256:doc:page:23:lines:26-32",
        )

        result = self.resolver.resolve(
            self._plan(operands=(operand,)),
            (later, earlier),
        )

        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(
            result.resolved[0].coordinate.identity.table_id,
            "earlier",
        )

    def test_unspecified_borrowing_amount_prefers_primary_value_column(self):
        operand = self._operand(
            table_families=("borrowings_and_debt",),
            row_dimensions=(
                QueryConstraint("maturity", "ngan han", True),
                QueryConstraint(
                    "query_row",
                    "vay ngan han cuoi nam cua vng la bao nhieu",
                    False,
                ),
            ),
            measure="value",
            periods=("2025-12-31",),
        )
        table = self._table(
            table_id="short-term-borrowings",
            title="Vay và nợ thuê tài chính",
            row_path=("- Vay ngắn hạn",),
            value="752141042001",
        )
        primary = replace(
            table.cells[0],
            column_path=("31/12/2025", "Giá trị (VND)"),
            measure="value",
            period="2025-12-31",
        )
        repayment_capacity = replace(
            primary,
            cell_id="short-term-borrowings-repayment-capacity",
            column_index=2,
            column_path=(
                "31/12/2025",
                "Số có khả năng trả nợ (VND)",
            ),
        )
        table = replace(
            table,
            ticker="VNG",
            report_period="2025-12-31",
            table_family="borrowings_and_debt",
            cells=(primary, repayment_capacity),
        )

        result = self.resolver.resolve(
            self._plan(
                ticker="VNG",
                periods=("2025-12-31",),
                table_families=("borrowings_and_debt",),
                measure="value",
                operands=(operand,),
            ),
            (table,),
        )

        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(
            result.resolved[0].coordinate.cell.column_path,
            ("31/12/2025", "Giá trị (VND)"),
        )
        self.assertEqual(
            result.resolved[0].coordinate.cell.scaled_value,
            "752141042001",
        )

    def test_full_coordinate_semantics_beat_a_longer_shared_parent_match(self):
        query = (
            "Tài sản tài chính ngắn hạn > "
            "Các TSTC ghi nhận thông qua lãi/lỗ tại 31/3/2026"
        )
        operand = self._operand(
            row_dimensions=(
                QueryConstraint("query_row", query, False),
            ),
        )
        table = self._table(
            table_id="risk",
            title="Quản lý rủi ro tài chính",
            row_path=(
                "Tài sản tài chính ngắn hạn",
                "Các khoản đầu tư nắm giữ đến ngày đáo hạn",
            ),
        )
        correct = replace(
            table.cells[0],
            cell_id="z-correct",
            row_index=2,
            row_path=(
                "Tài sản tài chính ngắn hạn",
                "Các TSTC ghi nhận thông qua lãi/lỗ",
            ),
        )
        table = replace(table, cells=(table.cells[0], correct))

        result = self.resolver.resolve(
            self._plan(operands=(operand,)),
            (table,),
        )

        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(
            result.resolved[0].coordinate.cell.cell_id,
            "z-correct",
        )

    def test_flattened_borrowing_rows_recover_parent_for_maturity(self):
        table = self._table(
            table_id="borrowings",
            title="Vay và nợ thuê tài chính",
            row_path=("- Vay ngắn hạn",),
        )
        short_term_bank = replace(
            table.cells[0],
            cell_id="short-term-bank",
            row_index=2,
            row_path=("+ Vay ngân hàng",),
            normalized_value="482844101221",
            scaled_value="482844101221",
        )
        long_term_parent = replace(
            table.cells[0],
            cell_id="long-term-parent",
            row_index=3,
            row_path=("- Vay dài hạn đến hạn trả",),
        )
        wrong_bank = replace(
            short_term_bank,
            cell_id="wrong-bank",
            row_index=4,
            normalized_value="138898660450",
            scaled_value="138898660450",
        )
        table = replace(
            table,
            cells=(table.cells[0], short_term_bank, long_term_parent, wrong_bank),
        )
        operand = self._operand(
            row_dimensions=(
                QueryConstraint("financing_source", "vay ngan hang", True),
                QueryConstraint("maturity", "ngan han", True),
                QueryConstraint(
                    "query_row",
                    "so cuoi nam vay ngan hang ngan han",
                    False,
                ),
            ),
        )

        result = self.resolver.resolve(
            self._plan(operands=(operand,)),
            (table,),
        )

        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(
            result.resolved[0].coordinate.cell.cell_id,
            "short-term-bank",
        )

    def test_cell_period_can_be_inside_a_later_report_document(self):
        operand = self._operand(
            periods=("2025-12-31",),
            position="",
            column_dimensions=(),
        )
        table = self._table(
            table_id="quarterly-note",
            title="Cho vay khách hàng",
            row_path=("Cho vay khác",),
        )
        opening = replace(
            table.cells[0],
            period="2025-12-31",
            position="opening",
            column_path=("31/12/2025",),
        )
        table = replace(
            table,
            report_period="2026-03-31",
            cells=(opening,),
        )

        result = self.resolver.resolve(
            self._plan(
                periods=("2025-12-31",),
                position="",
                operands=(operand,),
            ),
            (table,),
        )

        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(
            result.resolved[0].coordinate.cell.period,
            "2025-12-31",
        )

    def test_latest_report_wins_when_the_same_cell_exists_in_two_versions(self):
        operand = self._operand(
            periods=("2025-12-31",),
            position="",
            column_dimensions=(),
        )
        annual = self._table(
            table_id="annual",
            title="Các khoản nợ khác",
            row_path=("Phải trả nhân viên",),
        )
        annual = replace(
            annual,
            report_period="2025-12-31",
            cells=(
                replace(
                    annual.cells[0],
                    period="2025-12-31",
                    position="closing",
                ),
            ),
        )
        quarterly = replace(
            annual,
            table_id="quarterly",
            document_version_id="doc-quarterly",
            report_period="2026-03-31",
            cells=(
                replace(
                    annual.cells[0],
                    cell_id="quarterly-cell",
                    position="opening",
                ),
            ),
        )

        result = self.resolver.resolve(
            self._plan(
                periods=("2025-12-31",),
                position="",
                operands=(operand,),
            ),
            (annual, quarterly),
        )

        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(
            result.resolved[0].coordinate.table.table_id,
            "quarterly",
        )

    def test_table_summary_locks_one_table_and_keeps_named_rows(self):
        query = (
            "Tóm tắt ba dòng Doanh thu tài chính, Chênh lệch tỷ giá "
            "và Lãi tiền gửi trong bảng Doanh thu tài chính"
        )
        operand = self._operand(
            row_dimensions=(
                QueryConstraint("query_row", query, False),
            ),
        )
        correct = self._table(
            table_id="revenue",
            title="Doanh thu tài chính",
            row_path=("Doanh thu tài chính",),
        )
        second = replace(
            correct.cells[0],
            cell_id="revenue-fx",
            row_index=2,
            row_path=("Chênh lệch tỷ giá",),
        )
        third = replace(
            correct.cells[0],
            cell_id="revenue-interest",
            row_index=3,
            row_path=("Lãi tiền gửi",),
        )
        correct = replace(correct, cells=(correct.cells[0], second, third))
        wrong = self._table(
            table_id="other",
            title="Doanh thu bán hàng",
            row_path=("Doanh thu tài chính khác",),
        )

        result = self.resolver.resolve(
            self._plan(
                operation=FinancialOperation.TABLE_SUMMARY,
                answer_shape=AnswerShape.TABLE,
                operands=(operand,),
            ),
            (wrong, correct),
        )

        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(
            {item.coordinate.table.table_id for item in result.resolved},
            {"revenue"},
        )
        self.assertEqual(len(result.resolved), 3)

    def test_table_summary_keeps_only_the_exact_requested_period(self):
        query = "Tóm tắt dòng Cho vay khác tại 31/03/2026"
        operand = self._operand(
            row_dimensions=(
                QueryConstraint("query_row", query, False),
            ),
            position="",
            column_dimensions=(),
        )
        table = self._table(
            table_id="loans",
            title="Cho vay khách hàng",
            row_path=("Cho vay khác",),
        )
        comparative = replace(
            table.cells[0],
            cell_id="loans-opening",
            column_index=2,
            column_path=("31/12/2025",),
            period="2025-12-31",
            position="opening",
        )
        table = replace(table, cells=(table.cells[0], comparative))

        result = self.resolver.resolve(
            self._plan(
                operation=FinancialOperation.TABLE_SUMMARY,
                answer_shape=AnswerShape.TABLE,
                position="",
                operands=(operand,),
            ),
            (table,),
        )

        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(len(result.resolved), 1)
        self.assertEqual(
            result.resolved[0].coordinate.cell.period,
            "2026-03-31",
        )

    def test_summary_discovery_does_not_let_one_alias_exclude_other_named_rows(self):
        query = (
            "Tóm tắt Chi phí sản xuất kinh doanh dở dang và "
            "Dự phòng giảm giá hàng tồn kho"
        )
        operand = self._operand(
            row_dimensions=(
                QueryConstraint(
                    "inventory_item",
                    "chi phi san xuat kinh doanh do dang",
                    True,
                ),
                QueryConstraint("query_row", query, False),
            ),
        )
        table = self._table(
            table_id="inventory",
            title="Hàng tồn kho",
            row_path=("Chi phí sản xuất kinh doanh dở dang",),
        )
        provision = replace(
            table.cells[0],
            cell_id="inventory-provision",
            row_index=2,
            row_path=("Dự phòng giảm giá hàng tồn kho",),
        )
        table = replace(table, cells=(table.cells[0], provision))

        result = self.resolver.resolve(
            self._plan(
                operation=FinancialOperation.TABLE_SUMMARY,
                answer_shape=AnswerShape.TABLE,
                operands=(operand,),
            ),
            (table,),
        )

        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(
            {
                item.coordinate.cell.row_path
                for item in result.resolved
            },
            {
                ("Chi phí sản xuất kinh doanh dở dang",),
                ("Dự phòng giảm giá hàng tồn kho",),
            },
        )

    def test_summary_parent_reference_does_not_select_unrequested_siblings(self):
        query = (
            "Tóm tắt Chứng khoán đầu tư > Giá trị chứng khoán "
            "và Chứng khoán đầu tư > Dự phòng rủi ro"
        )
        operand = self._operand(
            row_dimensions=(
                QueryConstraint("query_row", query, False),
            ),
        )
        table = self._table(
            table_id="securities",
            title="Chứng khoán đầu tư",
            row_path=("Chứng khoán đầu tư", "Giá trị chứng khoán"),
        )
        requested = replace(
            table.cells[0],
            cell_id="securities-provision",
            row_index=2,
            row_path=("Chứng khoán đầu tư", "Dự phòng rủi ro"),
        )
        sibling = replace(
            table.cells[0],
            cell_id="securities-sibling",
            row_index=3,
            row_path=("Chứng khoán đầu tư", "Chứng khoán Chính phủ"),
        )
        table = replace(
            table,
            cells=(table.cells[0], requested, sibling),
        )

        result = self.resolver.resolve(
            self._plan(
                operation=FinancialOperation.TABLE_SUMMARY,
                answer_shape=AnswerShape.TABLE,
                operands=(operand,),
            ),
            (table,),
        )

        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(len(result.resolved), 2)
        self.assertNotIn(
            sibling.cell_id,
            {
                item.coordinate.cell.cell_id
                for item in result.resolved
            },
        )

    def test_summary_selects_one_best_column_per_named_row(self):
        query = "Tóm tắt Chi phí khác tại Kỳ này"
        operand = self._operand(
            row_dimensions=(
                QueryConstraint("query_row", query, False),
            ),
            periods=(),
            position="",
            column_dimensions=(),
        )
        table = self._table(
            table_id="expenses",
            title="Chi phí quản lý",
            row_path=("Chi phí khác",),
        )
        current = replace(
            table.cells[0],
            column_path=("Kỳ này",),
            period="",
            position="",
        )
        previous = replace(
            current,
            cell_id="expenses-previous",
            column_index=2,
            column_path=("Kỳ trước",),
        )
        table = replace(table, cells=(current, previous))

        result = self.resolver.resolve(
            self._plan(
                operation=FinancialOperation.TABLE_SUMMARY,
                answer_shape=AnswerShape.TABLE,
                periods=(),
                position="",
                operands=(operand,),
            ),
            (table,),
        )

        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(len(result.resolved), 1)
        self.assertEqual(
            result.resolved[0].coordinate.cell.column_path,
            ("Kỳ này",),
        )

    def test_implicit_aggregation_resolves_complete_named_row_set(self):
        query = (
            "Tổng cộng của Cho vay chiết khấu thương phiếu và các "
            "giấy tờ có giá và Nợ cho vay được khoanh của STB"
        )
        first_path = (
            "Cho vay chiết khấu thương phiếu và các giấy tờ có giá",
        )
        second_path = ("Nợ cho vay được khoanh",)
        table = self._table(
            table_id="loans",
            title="Cho vay khách hàng",
            row_path=first_path,
        )
        second = replace(
            table.cells[0],
            cell_id="loan-2",
            row_index=2,
            row_path=second_path,
        )
        prefix_collision = replace(
            table.cells[0],
            cell_id="loan-prefix-collision",
            row_index=3,
            row_path=("Ngắn hạn",),
        )
        table = replace(
            table,
            cells=(table.cells[0], second, prefix_collision),
        )
        operand = self._operand(
            row_dimensions=(
                QueryConstraint("query_row", query, False),
            ),
        )

        result = self.resolver.resolve(
            self._plan(
                operation=FinancialOperation.AGGREGATION,
                answer_shape=AnswerShape.AGGREGATE,
                operands=(operand,),
            ),
            (table,),
        )

        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(
            {
                item.coordinate.cell.row_path
                for item in result.resolved
            },
            {first_path, second_path},
        )

    @staticmethod
    def _operand(**overrides):
        payload = {
            "operand_id": "target",
            "table_families": ("cash_and_cash_equivalents",),
            "table_title_terms": (),
            "row_dimensions": (),
            "column_dimensions": (
                QueryConstraint("position", "closing"),
            ),
            "measure": "gross_amount",
            "position": "closing",
            "periods": ("2026-03-31",),
            "unit_preference": "monetary",
        }
        payload.update(overrides)
        return FinancialOperandSpec(**payload)

    @staticmethod
    def _plan(**overrides):
        payload = {
            "schema_version": "financial-query-plan/v2",
            "planner_version": "test",
            "operation": FinancialOperation.POINT_LOOKUP,
            "answer_shape": AnswerShape.SCALAR,
            "ticker": "AAA",
            "periods": ("2026-03-31",),
            "report_type": "",
            "consolidated": True,
            "table_families": ("cash_and_cash_equivalents",),
            "table_title_terms": (),
            "row_dimensions": (),
            "column_dimensions": (),
            "measure": "gross_amount",
            "position": "closing",
            "unit_preference": "monetary",
            "aggregation": "",
            "required_fields": ("ticker", "table_family"),
            "missing_dimensions": (),
            "clarification_required": False,
            "clarification_prompt": "",
            "confidence": 1.0,
            "reasons": ("test",),
            "operands": (),
        }
        payload.update(overrides)
        return FinancialQueryPlanV2(**payload)

    @staticmethod
    def _table(
        *,
        table_id,
        title,
        row_path=("Cộng",),
        value="100",
    ):
        cell = TypedFinancialCell(
            cell_id=f"{table_id}-cell",
            row_index=1,
            column_index=1,
            row_path=row_path,
            column_path=("31/03/2026",),
            role=CellRole.DATA,
            raw_value=value,
            normalized_value=value,
            scaled_value=value,
            status=TypedValueStatus.NUMERIC,
            measure="gross_amount",
            period="2026-03-31",
            position="closing",
            unit="VND",
            currency="VND",
            source_line=10,
            confidence=1.0,
        )
        return TypedFinancialTable(
            schema_version="typed-financial-table/v2",
            parser_version="test",
            table_id=table_id,
            document_version_id=f"doc-{table_id}",
            source_locator=f"{table_id}.md",
            ticker="AAA",
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
            note_number="",
            note_title=title,
            table_title=title,
            table_family="cash_and_cash_equivalents",
            industry_profile="general",
            currency="VND",
            unit="VND",
            unit_source="explicit",
            header_depth=1,
            row_axis=(),
            column_axis=(),
            cells=(cell,),
            validation_issues=(),
            searchable=True,
        )
