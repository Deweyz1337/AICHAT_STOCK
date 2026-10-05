from types import SimpleNamespace

from django.test import SimpleTestCase

from ai_chat.application.qualitative_documents import ExtractiveDocumentAdapter
from ai_chat.application.routing import ObligationCompiler
from ai_chat.application.routing import AutomaticRoutePlanner
from ai_chat.application.financial_document_discovery import (
    FinancialDocumentTopic,
    classify_financial_document_request,
)
from ai_chat.application.executor import is_document_explanation_request
from ai_chat.domain.contracts import TurnRequest
from ai_chat.domain.contracts import AuthorizationContext
from django.test import override_settings


class _Repo:
    def __init__(self, content):
        self.content = content
        self.filters = []

    def search_text(self, query, filters, *, limit=20):
        self.filters.append((query, filters))
        if query.casefold() in self.content.casefold():
            return (SimpleNamespace(
                chunk_id="chunk-1", document_version_id="sha256:v1", ticker="ACB",
                period_end="2025-12-31", page_start=4, page_end=4,
                content=self.content,
            ),)
        return ()


class QualitativeDocumentAdapterTests(SimpleTestCase):
    auth = AuthorizationContext("tenant-a", "user-a")

    def test_current_tcb_industry_query_routes_to_bounded_document_topic(self):
        text = "Tỷ lệ cho vay của TCB theo ngành nghề hiện tại là bao nhiêu % và giá trị bao nhiêu?"

        self.assertTrue(is_document_explanation_request(text, has_ticker=True))
        self.assertEqual(
            classify_financial_document_request(text),
            FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN,
        )

    def test_empty_eligible_corpus_returns_ticker_specific_missing_amount_and_percentage(self):
        text = "Tỷ lệ cho vay của TCB theo ngành nghề hiện tại là bao nhiêu % và giá trị bao nhiêu?"

        class EmptyEligibleRepository:
            def __init__(self):
                self.filters = []

            def search_text(self, query, filters, *, limit=20):
                self.filters.append(filters)
                return ()

        repository = EmptyEligibleRepository()
        answer = ExtractiveDocumentAdapter(repository, corpus_id="empty-reviewed-corpus").answer(
            text,
            ticker="TCB",
            auth=AuthorizationContext("public", "g2-test-user"),
        )

        self.assertEqual(answer.state, "insufficient")
        self.assertEqual(answer.degradation, "searched_but_no_support")
        self.assertIn("TCB", answer.text)
        self.assertIn("giá trị dư nợ", answer.text)
        self.assertIn("tỷ lệ", answer.text)
        self.assertIn("số liệu mới nhất", answer.text)
        self.assertNotIn("Capability tài liệu tài chính chưa được bật", answer.text)
        self.assertFalse(answer.claims)
        self.assertFalse(answer.evidence)
        self.assertTrue(repository.filters)
        self.assertTrue(all(item.ticker == "TCB" for item in repository.filters))
        self.assertTrue(all(item.tenant_key == "public" for item in repository.filters))
        self.assertTrue(all(item.answer_eligible_only for item in repository.filters))
        self.assertEqual(answer.routing_metadata["required_source_fields"], ["industry", "amount", "percentage"])
        self.assertFalse(answer.routing_metadata["latest_period_verified"])

    @override_settings(
        AI_CHAT_R2_DOCUMENT_ENABLED=True,
        AI_KNOWLEDGE_TYPED_TABLE_QA_V2_ENABLED=True,
        AI_CHAT_R2_HYBRID_ENABLED=False,
    )
    def test_document_factory_uses_v2_with_lexical_repository_only(self):
        from ai_chat.application.factory import _document_repository
        from ai_chat.infrastructure.knowledge import DjangoFinancialNoteKnowledgeRepositoryV2
        from ai_knowledge.infrastructure.repository import DjangoKnowledgeSearchRepository

        repository = _document_repository()

        self.assertIsInstance(repository, DjangoFinancialNoteKnowledgeRepositoryV2)
        self.assertIsInstance(repository.repository, DjangoKnowledgeSearchRepository)

    def test_role_only_board_lookup_returns_only_matching_evidence_row(self):
        repo = _Repo(
            "## Thành phần Hội đồng quản trị\n"
            "- Ông Trần Hùng Huy - Chủ tịch\n"
            "- Ông Nguyễn Thành Long - Phó Chủ tịch\n"
            "- Bà Đặng Thu Thủy - Thành viên\n\n"
            "## Ban Tổng Giám đốc\n"
            "- Ông Từ Tiến Phát - Tổng Giám đốc"
        )

        for text in ("Ai là chủ tịch của ACB?", "Chủ tịch của ACB là ai?"):
            with self.subTest(text=text):
                answer = ExtractiveDocumentAdapter(repo, corpus_id="c").answer(
                    text,
                    ticker="ACB",
                    auth=self.auth,
                )
                self.assertEqual(answer.state, "full")
                self.assertIn("Trần Hùng Huy", answer.text)
                self.assertNotIn("Nguyễn Thành Long", answer.text)
                self.assertNotIn("Đặng Thu Thủy", answer.text)
                self.assertEqual(
                    answer.evidence[0].metadata["quote"],
                    "- Ông Trần Hùng Huy - Chủ tịch",
                )

    def test_board_roster_stops_before_executive_and_supervisory_sections(self):
        repo = _Repo(
            "## Hội đồng quản trị\n- Ông Nguyễn Văn A — Chủ tịch\n\n"
            "## Ban Tổng Giám đốc\n- Bà Trần B — Tổng giám đốc\n\n"
            "## Ban kiểm soát\n- Ông C — Trưởng ban"
        )
        answer = ExtractiveDocumentAdapter(repo, corpus_id="c").answer(
            "Hội đồng quản trị của ACB gồm những ai?", ticker="ACB", auth=self.auth
        )
        self.assertEqual(answer.state, "full")
        self.assertIn("Nguyễn Văn A", answer.text)
        self.assertNotIn("Trần B", answer.text)
        self.assertEqual(answer.evidence[0].metadata["extractor"], "qualitative-extractive/v1")
        self.assertLessEqual(len(answer.evidence[0].evidence_id), 160)

    def test_unknown_qualitative_intent_fails_closed(self):
        answer = ExtractiveDocumentAdapter(_Repo("irrelevant"), corpus_id="c").answer(
            "Một thông tin bất kỳ của ACB?", ticker="ACB", auth=self.auth
        )
        self.assertEqual(answer.state, "insufficient")

    def test_scope_filter_carries_tenant_and_period(self):
        repo = _Repo("Địa chỉ trụ sở chính: 10 ABC")
        ExtractiveDocumentAdapter(repo, corpus_id="c").answer(
            "Địa chỉ ACB theo BCTC năm 2025", ticker="ACB", auth=self.auth
        )
        self.assertTrue(repo.filters)
        self.assertEqual(repo.filters[0][1].tenant_key, "tenant-a")
        self.assertEqual(repo.filters[0][1].period_end.isoformat(), "2025-12-31")

    def test_natural_year_selects_latest_available_period_inside_that_year(self):
        class Repo:
            def __init__(self):
                self.filters = []

            def search_text(self, query, filters, *, limit=20):
                self.filters.append(filters)
                content = (
                    "## Danh sách công ty con\n"
                    "| Tên công ty con | Tỷ lệ góp vốn |\n"
                    "|---|---|\n"
                    "| Công ty TNHH Chứng khoán ACB | 100% |"
                )
                return (
                    SimpleNamespace(chunk_id="2025", document_version_id="v1", period_end="2025-12-31", page_start=1, page_end=1, content=content),
                    SimpleNamespace(chunk_id="2026-q1", document_version_id="v2", period_end="2026-03-31", page_start=1, page_end=1, content=content),
                    SimpleNamespace(chunk_id="2026-q2", document_version_id="v3", period_end="2026-06-30", page_start=1, page_end=1, content=content),
                    SimpleNamespace(chunk_id="2027", document_version_id="v4", period_end="2027-03-31", page_start=1, page_end=1, content=content),
                )

        repo = Repo()
        answer = ExtractiveDocumentAdapter(repo, corpus_id="c").answer(
            "Các công ty con của ACB ở năm 2026 là gì?",
            ticker="ACB",
            auth=self.auth,
        )

        self.assertEqual(repo.filters[0].period_end_from.isoformat(), "2026-01-01")
        self.assertEqual(repo.filters[0].period_end_to.isoformat(), "2026-12-31")
        self.assertIsNone(repo.filters[0].period_end)
        self.assertIn("2026-06-30", answer.text)
        self.assertEqual(answer.evidence[0].metadata["period_end"], "2026-06-30")

    def test_no_period_selects_latest_published_matching_report(self):
        class Repo:
            def search_text(self, query, filters, *, limit=20):
                content = (
                    "## Danh sách công ty con\n"
                    "| Tên công ty con | Tỷ lệ góp vốn |\n"
                    "|---|---|\n"
                    "| Công ty TNHH Chứng khoán ACB | 100% |"
                )
                return (
                    SimpleNamespace(chunk_id="old", document_version_id="v1", period_end="2025-12-31", page_start=1, page_end=1, content=content),
                    SimpleNamespace(chunk_id="new", document_version_id="v2", period_end="2026-03-31", page_start=1, page_end=1, content=content),
                )

        answer = ExtractiveDocumentAdapter(Repo(), corpus_id="c").answer(
            "Các công ty con của ACB là gì?",
            ticker="ACB",
            auth=self.auth,
        )

        self.assertIn("2026-03-31", answer.text)
        self.assertEqual(answer.evidence[0].metadata["period_end"], "2026-03-31")

    def test_concrete_qualitative_date_is_an_exact_report_period(self):
        repo = _Repo("## Danh sách công ty con\n| Công ty con | Tỷ lệ |\n| ACB Securities | 100% |")

        ExtractiveDocumentAdapter(repo, corpus_id="c").answer(
            "Các công ty con của ACB tại ngày 31/03/2026 là gì?",
            ticker="ACB",
            auth=self.auth,
        )

        self.assertEqual(repo.filters[0][1].period_end.isoformat(), "2026-03-31")
        self.assertIsNone(repo.filters[0][1].period_end_from)
        self.assertIsNone(repo.filters[0][1].period_end_to)

    def test_graph_relations_are_compiled_before_document_qualitative_fallback(self):
        compiler = ObligationCompiler()
        relationship_questions = (
            "HĐQT của ACB gồm ai",
            "Ban Tổng Giám đốc ACB gồm ai",
            "công ty con của ACB",
        )
        document_questions = (
            "Ban kiểm soát ACB gồm ai", "người đại diện theo pháp luật ACB",
            "đơn vị kiểm toán ACB", "ý kiến kiểm toán ACB", "cổ đông ACB",
            "địa chỉ ACB", "chính sách kế toán ACB", "bên liên quan ACB",
        )
        for question in relationship_questions:
            obligations = compiler.compile(TurnRequest(question, "x"), tickers=("ACB",))
            self.assertEqual(obligations[-1].kind, "relationship", question)
        for question in document_questions:
            obligations = compiler.compile(TurnRequest(question, "x"), tickers=("ACB",))
            self.assertEqual(obligations[-1].kind, "document_fact", question)

    def test_annual_table_and_latest_matching_period(self):
        class Repo:
            def search_text(self, query, filters, *, limit=20):
                return (
                    SimpleNamespace(chunk_id="old", document_version_id="v-old", period_end="2024-12-31", page_start=1, page_end=1, content="| Hội đồng quản trị | Thành viên |\n|---|---|\n| Ông Nguyễn Văn Cũ | Chủ tịch |"),
                    SimpleNamespace(chunk_id="new", document_version_id="v-new", period_end="2025-12-31", page_start=2, page_end=2, content="| Hội đồng quản trị | Thành viên |\n|---|---|\n| Ông Nguyễn Văn Mới | Chủ tịch |\n| Ban kiểm soát | Trưởng ban |"),
                )
        answer = ExtractiveDocumentAdapter(Repo(), corpus_id="c").answer(
            "HĐQT của ACB gồm ai?", ticker="ACB", auth=self.auth
        )
        self.assertEqual({item.metadata["period_end"] for item in answer.evidence}, {"2025-12-31"})
        self.assertNotIn("Ban kiểm soát", answer.text)
        self.assertEqual(answer.evidence[0].metadata["offset_end"], answer.evidence[0].metadata["offset_start"] + len(answer.evidence[0].metadata["quote"]))

    def test_auditor_and_opinion_are_separate(self):
        from ai_chat.application.qualitative_documents import resolve_intent
        self.assertEqual(resolve_intent("đơn vị kiểm toán ACB").concept_id, "auditor")
        self.assertEqual(resolve_intent("ý kiến kiểm toán ACB").concept_id, "audit_opinion")

    def test_acb_like_company_information_table_ignores_toc_and_uses_address_synonym(self):
        content = (
            "| NỘI DUNG | TRANG |\n|---|---|\n| Hội đồng quản trị | 5 |\n\n"
            "| **Giấy phép hoạt động** | 123/GP |\n"
            "| **Hội đồng quản trị** | Ông A - Chủ tịch |\n"
            "| **Ban kiểm soát** | Bà B - Trưởng ban |\n"
            "| **Ban Tổng Giám đốc** | Ông C - Tổng giám đốc |\n"
            "| **Người đại diện theo pháp luật** | Ông A |\n"
            "| **Trụ sở chính** | 10 Lê Lợi, Hà Nội |\n"
            "| **Kiểm toán viên** | Công ty TNHH KPMG |"
        )
        repo = _Repo(content)
        adapter = ExtractiveDocumentAdapter(repo, corpus_id="c")
        answer = adapter.answer("địa chỉ ACB", ticker="ACB", auth=self.auth)
        self.assertEqual(answer.state, "full")
        self.assertIn("Trụ sở chính", answer.text)
        self.assertNotIn("Giấy phép", answer.text)
        self.assertNotIn("Hội đồng quản trị", answer.text)
        self.assertNotIn("NỘI DUNG", answer.text)

        auditor = adapter.answer("đơn vị kiểm toán ACB", ticker="ACB", auth=self.auth)
        self.assertIn("Kiểm toán viên", auditor.text)
        self.assertIn("KPMG", auditor.text)
        self.assertNotIn("Trụ sở", auditor.text)

    def test_registry_aliases_route_to_graph_or_document_by_authority(self):
        planner = AutomaticRoutePlanner()
        for question in ("kiểm toán viên của ACB", "trụ sở ACB"):
            decision = planner.plan(TurnRequest(question, "x", ticker="ACB"), has_ticker=True)
            self.assertEqual(decision.route_id, "R2", question)
        decision = planner.plan(
            TurnRequest("ban điều hành ACB", "x", ticker="ACB"),
            has_ticker=True,
        )
        self.assertEqual(decision.route_id, "R3")

    def test_toc_and_narrative_do_not_beat_structured_evidence(self):
        class Repo:
            def search_text(self, query, filters, *, limit=20):
                return (
                    SimpleNamespace(chunk_id="toc", document_version_id="v", period_end="2025-12-31", page_start=1, page_end=1, content="| NỘI DUNG | TRANG |\n|---|---|\n| Hội đồng quản trị | 5 |"),
                    SimpleNamespace(chunk_id="narrative", document_version_id="v", period_end="2025-12-31", page_start=2, page_end=2, content="Hội đồng quản trị được đề cập trong báo cáo."),
                    SimpleNamespace(chunk_id="evidence", document_version_id="v", period_end="2025-12-31", page_start=8, page_end=8, content="| **Hội đồng quản trị** | Ông A - Chủ tịch |\n| Thành viên | Bà B |"),
                )
        answer = ExtractiveDocumentAdapter(Repo(), corpus_id="c").answer(
            "HĐQT ACB", ticker="ACB", auth=self.auth
        )
        self.assertEqual(len(answer.evidence), 1)
        self.assertEqual(answer.evidence[0].evidence_id.split(":")[2], "evidence")
        self.assertNotIn("NỘI DUNG", answer.text)

    def test_direct_board_roster_beats_remuneration_table(self):
        class Repo:
            def search_text(self, query, filters, *, limit=20):
                return (
                    SimpleNamespace(
                        chunk_id="remuneration",
                        document_version_id="v",
                        period_end="2025-12-31",
                        page_start=63,
                        page_end=63,
                        content=(
                            "| | Thù lao thành viên Hội đồng Quản trị | | | |\n"
                            "| 1 | Ông Trương Gia Bình | Chủ tịch | - | - |\n"
                            "| 2 | Ông Bùi Quang Ngọc | Phó Chủ tịch | - | - |\n"
                            "| 3 | Ông Đỗ Cao Bảo | Ủy viên | - | - |"
                        ),
                    ),
                    SimpleNamespace(
                        chunk_id="company-roster",
                        document_version_id="v",
                        period_end="2025-12-31",
                        page_start=4,
                        page_end=4,
                        content=(
                            "| **Hội đồng Quản trị** | Ông Trương Gia Bình | Chủ tịch |\n"
                            "| | Ông Bùi Quang Ngọc | Phó Chủ tịch |\n"
                            "| | Ông Đỗ Cao Bảo | Ủy viên |\n"
                            "| **Ban Kiểm soát** | Bà Nguyễn A | Trưởng ban |"
                        ),
                    ),
                )

        answer = ExtractiveDocumentAdapter(Repo(), corpus_id="c").answer(
            "HĐQT FPT gồm ai?", ticker="FPT", auth=self.auth
        )
        self.assertEqual(answer.state, "full")
        self.assertEqual(
            answer.evidence[0].evidence_id.split(":")[2],
            "company-roster",
        )
        self.assertNotIn("Thù lao", answer.text)

    def test_bare_office_column_fails_closed_and_subsidiary_scope_is_exact(self):
        class Repo:
            def search_text(self, query, filters, *, limit=20):
                content = (
                    "| **Trụ sở** | Hà Nội |\n"
                    "| **Công ty con** | VNM Subsidiary |\n"
                    "| **Công ty liên kết** | VNM Associate |"
                )
                return (SimpleNamespace(chunk_id=query, document_version_id="v", period_end="2025-12-31", page_start=3, page_end=3, content=content),)
        adapter = ExtractiveDocumentAdapter(Repo(), corpus_id="c")
        office = adapter.answer("trụ sở của VNM ở đâu?", ticker="VNM", auth=self.auth)
        self.assertEqual(office.state, "insufficient")
        subsidiary = adapter.answer("công ty con của MSN", ticker="MSN", auth=self.auth)
        self.assertEqual(subsidiary.state, "insufficient")
        associate = adapter.answer("công ty liên kết của MSN", ticker="MSN", auth=self.auth)
        self.assertEqual(associate.state, "insufficient")

    def test_subsidiary_and_associate_incidental_mentions_do_not_win(self):
        class Repo:
            def search_text(self, query, filters, *, limit=20):
                return (
                    SimpleNamespace(chunk_id="related", document_version_id="v", period_end="2025-12-31", page_start=10, page_end=10, content="Giao dịch với Techcombank và các công ty con của Techcombank được trình bày như sau."),
                    SimpleNamespace(chunk_id="sub-list", document_version_id="v", period_end="2025-12-31", page_start=20, page_end=20, content="## Danh sách công ty con\n| **Công ty con sở hữu trực tiếp** | Tên |\n| **ABC Co** | 100% |"),
                    SimpleNamespace(chunk_id="assoc-list", document_version_id="v", period_end="2025-12-31", page_start=30, page_end=30, content="## Đầu tư vào các công ty liên kết\n| **Công ty liên kết sở hữu trực tiếp** | Tên |\n| **XYZ Co** | 30% |"),
                )
        adapter = ExtractiveDocumentAdapter(Repo(), corpus_id="c")
        sub = adapter.answer("công ty con MSN", ticker="MSN", auth=self.auth)
        self.assertEqual(sub.state, "partial")
        self.assertEqual(sub.evidence[0].evidence_id.split(":")[2], "sub-list")
        self.assertNotIn("Techcombank", sub.text)
        assoc = adapter.answer("công ty liên kết MSN", ticker="MSN", auth=self.auth)
        self.assertEqual(assoc.state, "partial")
        self.assertEqual(assoc.evidence[0].evidence_id.split(":")[2], "assoc-list")
        self.assertNotIn("Techcombank", assoc.text)

    def test_conflicting_predicates_do_not_route_to_roster_extractor(self):
        planner = AutomaticRoutePlanner()
        for question in (
            "Lương của tổng giám đốc ACB là bao nhiêu?",
            "HĐQT ACB sở hữu bao nhiêu cổ phiếu?",
            "Trách nhiệm của kiểm toán viên ACB là gì?",
            "HĐQT ACB tại sao thay đổi?",
            "Thành viên HĐQT ACB từ chức khi nào?",
        ):
            decision = planner.plan(TurnRequest(question, "x", ticker="ACB"), has_ticker=True)
            self.assertNotEqual(decision.route_id, "R2", question)

    def test_conflicting_predicates_cannot_bypass_with_explicit_adapter(self):
        adapter = ExtractiveDocumentAdapter(
            _Repo("| Hội đồng quản trị | Ông A | Chủ tịch |"), corpus_id="c"
        )
        for question in (
            "Lương của tổng giám đốc ACB là bao nhiêu?",
            "HĐQT ACB sở hữu bao nhiêu cổ phiếu?",
            "HĐQT ACB tại sao thay đổi?",
            "Thành viên HĐQT ACB từ chức khi nào?",
        ):
            answer = adapter.answer(question, ticker="ACB", auth=self.auth)
            self.assertEqual(answer.state, "insufficient", question)
            self.assertEqual(answer.degradation, "qualitative_operation_unsupported")

    def test_narrative_mentions_do_not_publish_identity_answers(self):
        class Repo:
            def search_text(self, query, filters, *, limit=20):
                return (
                    SimpleNamespace(
                        chunk_id="mention",
                        document_version_id="v",
                        period_end="2025-12-31",
                        page_start=1,
                        page_end=1,
                        content=(
                            "Hội đồng quản trị được đề cập nhưng danh sách "
                            "thành viên không được trình bày."
                        ),
                    ),
                )

        answer = ExtractiveDocumentAdapter(Repo(), corpus_id="c").answer(
            "HĐQT ACB gồm ai?", ticker="ACB", auth=self.auth
        )
        self.assertEqual(answer.state, "insufficient")

        auditor = ExtractiveDocumentAdapter(
            _Repo(
                "## Trách nhiệm của kiểm toán viên\n"
                "Kiểm toán viên chịu trách nhiệm thực hiện thủ tục kiểm toán."
            ),
            corpus_id="c",
        ).answer("đơn vị kiểm toán ACB", ticker="ACB", auth=self.auth)
        self.assertEqual(auditor.state, "insufficient")

    def test_roster_role_description_without_person_fails_closed(self):
        content = (
            "| **Hội đồng quản trị** | Các thành viên chịu trách nhiệm giám sát |\n"
            "| **Ban kiểm soát** | Giám sát hoạt động |"
        )
        answer = ExtractiveDocumentAdapter(_Repo(content), corpus_id="c").answer(
            "HĐQT ACB gồm ai?", ticker="ACB", auth=self.auth
        )
        self.assertEqual(answer.state, "insufficient")

    def test_roster_description_in_person_cell_fails_closed(self):
        content = (
            "| **Hội đồng quản trị** | Chịu trách nhiệm giám sát | Thành viên |\n"
            "| **Ban kiểm soát** | Giám sát hoạt động | |"
        )
        answer = ExtractiveDocumentAdapter(_Repo(content), corpus_id="c").answer(
            "HĐQT ACB gồm ai?", ticker="ACB", auth=self.auth
        )
        self.assertEqual(answer.state, "insufficient")
