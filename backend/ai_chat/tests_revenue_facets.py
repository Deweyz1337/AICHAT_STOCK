from django.test import SimpleTestCase
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.domain.contracts import Obligation, TurnRequest
from ai_chat.infrastructure.canonical_retrieval import canonical_table_plan
from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2


class RevenueFacetAssignmentTests(SimpleTestCase):
    def test_recorded_qwen_aliases_assign_each_of_three_source_rows_once(self):
        text = 'Trong năm 2025, doanh thu bán hàng và cung cấp dịch vụ, các khoản giảm trừ doanh thu và doanh thu thuần của DGW theo BCTC hợp nhất lần lượt là bao nhiêu?'
        for concepts in [('revenue_gross','revenue_deductions','revenue_net'),('gross_revenue','sales_deductions','net_revenue')]:
            with self.subTest(concepts=concepts):
                items = tuple(Obligation(str(i),'structured_fact',('DGW',),concept_id=concept,operation='lookup',query_text=text) for i,concept in enumerate(concepts))
                result = normalize_obligations(TurnRequest(text,'revenue'),items)
                self.assertEqual(len(result),3)
                self.assertEqual([r.requirements.metric_keys for r in result],[(),(),('net_revenue',)])
                self.assertEqual([[f.facet_id for f in r.requirements.facets] for r in result],[['gross_revenue'],['revenue_deductions'],[]])
                self.assertTrue(all(not r.requirements.unresolved for r in result))
                for item in result:
                    plan = canonical_table_plan(FinancialQueryPlannerV2(), text, ticker='DGW',locale='vi',requirements=item.requirements,periods=('2025-12-31',))
                    expected_families = (
                        ('income_statement', 'revenue')
                        if item.requirements.metric_keys == ('net_revenue',)
                        else ('income_statement',)
                    )
                    self.assertEqual(plan.table_families, expected_families)
                    self.assertIn('annual',[c.value for c in plan.operands[0].column_dimensions if c.dimension=='period_kind'])

    def test_alias_does_not_invent_facet_absent_from_user_request(self):
        request = TurnRequest('Doanh thu thuần DGW năm 2025 là bao nhiêu?','revenue')
        item = Obligation('net','structured_fact',('DGW',),concept_id='revenue_net')
        result = normalize_obligations(request,(item,))
        self.assertEqual(result[0].requirements.metric_keys,('net_revenue',))
        self.assertEqual(result[0].requirements.facets,())
