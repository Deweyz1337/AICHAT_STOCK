import ast
import inspect

from django.test import SimpleTestCase

from ai_knowledge.application import (
    grounded_generation,
    table_execution,
    verified_claims,
)


class FinancialQaArchitectureTests(SimpleTestCase):
    def test_execution_and_claim_layers_do_not_import_infrastructure(self):
        for module in (table_execution, verified_claims, grounded_generation):
            tree = ast.parse(inspect.getsource(module))
            imported = {
                node.module or ""
                for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom)
            }
            self.assertFalse(
                any(
                    name.startswith("ai_knowledge.infrastructure")
                    for name in imported
                ),
                module.__name__,
            )

    def test_renderer_does_not_create_verified_financial_claims(self):
        tree = ast.parse(inspect.getsource(grounded_generation))
        forbidden_calls = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            target = node.func
            if (
                isinstance(target, ast.Attribute)
                and target.attr in {"create", "from_execution"}
                and isinstance(target.value, ast.Name)
                and target.value.id
                in {"VerifiedFinancialClaim", "VerifiedClaimLedger"}
            ):
                forbidden_calls.append(
                    f"{target.value.id}.{target.attr}"
                )
        self.assertEqual(forbidden_calls, [])
