"""Pure unit tests for staged, read-only R4 source dependency diagnostics."""
import json
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from unittest import TestCase
from unittest.mock import Mock, patch

from ai_chat.infrastructure.research_source_diagnostics import (
    EXPECTED_DATABASE_NAME,
    EXPECTED_RELATIONS,
    probe_research_source,
)


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "diagnose_r4_source_dependency.py"


class _Cursor:
    def __init__(self, value):
        self.value = value

    def fetchone(self):
        return (self.value,)


class _DbError(Exception):
    def __init__(self, message, sqlstate=None):
        super().__init__(message)
        self.sqlstate = sqlstate


class _Connection:
    def __init__(self, *, read_only="on", missing=(), failures=None,
                 rollback_error=None, close_error=None):
        self.read_only = read_only
        self.missing = set(missing)
        self.failures = failures or {}
        self.rollback_error = rollback_error
        self.close_error = close_error
        self.calls = []
        self.rollback_calls = 0
        self.close_calls = 0

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        failure = self.failures.get(sql)
        if failure is not None:
            raise failure
        if sql == "SHOW transaction_read_only":
            return _Cursor(self.read_only)
        if sql == "SELECT to_regclass(%s)":
            relation = params[0]
            return _Cursor(None if relation in self.missing else relation)
        raise AssertionError("diagnostic executed an unexpected statement")

    def rollback(self):
        self.rollback_calls += 1
        if self.rollback_error:
            raise self.rollback_error

    def close(self):
        self.close_calls += 1
        if self.close_error:
            raise self.close_error


def _config(**changes):
    result = {
        "host": "127.0.0.1",
        "port": 15434,
        "dbname": EXPECTED_DATABASE_NAME,
        "user": "probe-user",
        "password": "PROBE_PASSWORD_SENTINEL",
    }
    result.update(changes)
    return result


class ResearchSourceDiagnosticTests(TestCase):
    def test_all_stages_pass_with_static_metadata_only_and_bounded_options(self):
        connection = _Connection()
        kwargs_seen = {}

        def connect(**kwargs):
            kwargs_seen.update(kwargs)
            return connection

        result = probe_research_source(_config(), connect=connect)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual([stage["stage"] for stage in result["stages"]],
                         ["connect", "read_only", "static_relations"])
        self.assertTrue(all(stage["status"] == "PASS" for stage in result["stages"]))
        self.assertEqual(tuple(result["relation_availability"]), EXPECTED_RELATIONS)
        self.assertTrue(all(result["relation_availability"].values()))
        self.assertEqual(kwargs_seen["connect_timeout"], 5)
        self.assertIn("statement_timeout=5000", kwargs_seen["options"])
        self.assertEqual(connection.calls[0][0], "SHOW transaction_read_only")
        self.assertEqual([call[0] for call in connection.calls[1:]],
                         ["SELECT to_regclass(%s)"] * len(EXPECTED_RELATIONS))
        self.assertEqual([call[1][0] for call in connection.calls[1:]], list(EXPECTED_RELATIONS))
        self.assertEqual(connection.rollback_calls, 1)
        self.assertEqual(connection.close_calls, 1)
        self.assertNotIn("PROBE_PASSWORD_SENTINEL", json.dumps(result))

    def test_non_loopback_target_is_refused_before_connect(self):
        connector = Mock()
        result = probe_research_source(_config(host="192.0.2.44"), connect=connector)
        self.assertEqual(result["status"], "NOT_RUN")
        self.assertEqual(result["stages"][0]["error_family"], "target_rejected")
        connector.assert_not_called()
        self.assertNotIn("192.0.2.44", json.dumps(result))

    def test_loopback_host_spellings_are_accepted_by_probe_boundary(self):
        for host in ("localhost", "::1"):
            with self.subTest(host=host):
                connection = _Connection()
                result = probe_research_source(_config(host=host),
                                               connect=lambda **kwargs: connection)
                self.assertEqual(result["status"], "PASS")

    def test_invalid_profile_shape_is_refused_without_echoing_values(self):
        connector = Mock()
        result = probe_research_source(_config(port="PORT_SECRET_SENTINEL"), connect=connector)
        self.assertEqual(result["status"], "NOT_RUN")
        self.assertEqual(result["stages"][0]["error_family"], "configuration")
        connector.assert_not_called()
        self.assertNotIn("PORT_SECRET_SENTINEL", json.dumps(result))

        unknown_database = "UNKNOWN_DATABASE_SENTINEL"
        result = probe_research_source(_config(dbname=unknown_database), connect=connector)
        self.assertEqual(result["status"], "NOT_RUN")
        self.assertEqual(result["stages"][0]["error_family"], "target_rejected")
        connector.assert_not_called()
        self.assertNotIn(unknown_database, json.dumps(result))

    def test_extra_connection_options_are_rejected(self):
        connector = Mock()
        result = probe_research_source(_config(options="SECRET_SENTINEL"), connect=connector)
        self.assertEqual(result["status"], "NOT_RUN")
        self.assertEqual(result["stages"][0]["error_family"], "configuration")
        connector.assert_not_called()
        self.assertNotIn("SECRET_SENTINEL", json.dumps(result))

    def test_connection_error_without_sqlstate_stays_unknown(self):
        def connect(**kwargs):
            raise RuntimeError("DB_PASSWORD_SENTINEL")

        result = probe_research_source(_config(), connect=connect)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["stages"][0]["stage"], "connect")
        self.assertEqual(result["stages"][0]["error_family"], "unknown")
        self.assertIsNone(result["stages"][0]["sqlstate_class"])
        self.assertNotIn("DB_PASSWORD_SENTINEL", json.dumps(result))

    def test_connection_sqlstate_is_reduced_to_class(self):
        def connect(**kwargs):
            raise _DbError("secret connection detail", "08001")

        result = probe_research_source(_config(), connect=connect)
        stage = result["stages"][0]
        self.assertEqual(stage["error_family"], "database")
        self.assertEqual(stage["sqlstate_class"], "08")
        self.assertNotIn("08001", json.dumps(result))
        self.assertNotIn("secret connection detail", json.dumps(result))

    def test_read_only_query_failure_stops_before_relation_checks(self):
        connection = _Connection(failures={
            "SHOW transaction_read_only": _DbError("permission detail", "42501")
        })
        result = probe_research_source(_config(), connect=lambda **kwargs: connection)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["stages"][1]["status"], "FAIL")
        self.assertEqual(result["stages"][1]["sqlstate_class"], "42")
        self.assertTrue(all(value is None for value in result["relation_availability"].values()))
        self.assertEqual(len(connection.calls), 1)
        self.assertEqual(connection.rollback_calls, 1)
        self.assertEqual(connection.close_calls, 1)
        self.assertNotIn("permission detail", json.dumps(result))

    def test_connection_not_marked_read_only_blocks_relation_checks(self):
        connection = _Connection(read_only="off")
        result = probe_research_source(_config(), connect=lambda **kwargs: connection)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["stages"][1]["status"], "FAIL")
        self.assertEqual(result["stages"][1]["error_family"], "unknown")
        self.assertEqual(len(connection.calls), 1)
        self.assertEqual(connection.close_calls, 1)

    def test_missing_static_relation_is_reported_as_availability_not_query_error(self):
        missing = EXPECTED_RELATIONS[2]
        connection = _Connection(missing=(missing,))
        result = probe_research_source(_config(), connect=lambda **kwargs: connection)
        self.assertEqual(result["status"], "FAIL")
        relation_stage = result["stages"][2]
        self.assertEqual(relation_stage["status"], "FAIL")
        self.assertEqual(relation_stage["missing_relations"], [missing])
        self.assertIsNone(relation_stage["error_family"])
        self.assertFalse(result["relation_availability"][missing])
        self.assertEqual(connection.close_calls, 1)

    def test_relation_query_error_reports_only_stage_family_and_sqlstate_class(self):
        connection = _Connection(failures={
            "SELECT to_regclass(%s)": _DbError("relation secret", "42P01")
        })
        result = probe_research_source(_config(), connect=lambda **kwargs: connection)
        self.assertEqual(result["status"], "FAIL")
        stage = result["stages"][2]
        self.assertEqual(stage["error_family"], "database")
        self.assertEqual(stage["sqlstate_class"], "42")
        self.assertNotIn("relation secret", json.dumps(result))
        self.assertNotIn("42P01", json.dumps(result))
        self.assertEqual(connection.close_calls, 1)

    def test_malformed_sqlstate_is_not_emitted(self):
        connection = _Connection(failures={
            "SHOW transaction_read_only": _DbError("opaque", "SECRET")
        })
        result = probe_research_source(_config(), connect=lambda **kwargs: connection)
        stage = result["stages"][1]
        self.assertEqual(stage["error_family"], "unknown")
        self.assertIsNone(stage["sqlstate_class"])
        self.assertNotIn("SECRET", json.dumps(result))

    def test_timeout_family_is_bounded_without_error_text(self):
        def connect(**kwargs):
            raise TimeoutError("target-specific timeout detail")

        result = probe_research_source(_config(), connect=connect)
        self.assertEqual(result["stages"][0]["error_family"], "timeout")
        self.assertIsNone(result["stages"][0]["sqlstate_class"])
        self.assertNotIn("target-specific timeout detail", json.dumps(result))

    def test_cleanup_failure_fails_probe_and_still_attempts_close(self):
        connection = _Connection(rollback_error=RuntimeError("rollback secret"))
        result = probe_research_source(_config(), connect=lambda **kwargs: connection)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["cleanup"]["status"], "FAIL")
        self.assertEqual(result["cleanup"]["error_family"], "unknown")
        self.assertEqual(connection.rollback_calls, 1)
        self.assertEqual(connection.close_calls, 1)
        self.assertNotIn("rollback secret", json.dumps(result))

    def test_non_sql_error_during_relation_check_preserves_unknown_classification(self):
        connection = _Connection(failures={
            "SELECT to_regclass(%s)": RuntimeError("unclassified secret")
        })
        result = probe_research_source(_config(), connect=lambda **kwargs: connection)
        self.assertEqual(result["stages"][2]["error_family"], "unknown")
        self.assertIsNone(result["stages"][2]["sqlstate_class"])
        self.assertNotIn("unclassified secret", json.dumps(result))

    def test_cli_requires_opt_in_and_does_not_echo_unrecognized_arguments(self):
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "--password", "CLI_SECRET_SENTINEL"],
            cwd=ROOT, capture_output=True, text=True, timeout=10, check=False,
        )
        self.assertNotEqual(completed.returncode, 0)
        self.assertNotIn("CLI_SECRET_SENTINEL", completed.stdout + completed.stderr)
        self.assertNotIn("--password", completed.stdout + completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["status"], "NOT_RUN")

    def test_cli_without_live_read_does_not_load_profile_or_probe(self):
        completed = subprocess.run(
            [sys.executable, str(SCRIPT)],
            cwd=ROOT, capture_output=True, text=True, timeout=10, check=False,
        )
        self.assertNotEqual(completed.returncode, 0)
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["status"], "NOT_RUN")
        self.assertEqual(payload["reason"], "explicit_live_read_required")

    def test_cli_profile_loader_uses_only_r4_warehouse_assignment(self):
        spec = importlib.util.spec_from_file_location("r4_source_dependency_cli", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        values = {
            "R4_KNOWLEDGE_HOST": "localhost",
            "R4_KNOWLEDGE_PORT": "5432",
            "R4_KNOWLEDGE_DB": EXPECTED_DATABASE_NAME,
            "R4_KNOWLEDGE_USER": "probe-user",
            "R4_KNOWLEDGE_PASSWORD": "IN_MEMORY_ONLY_SENTINEL",
        }
        with patch.dict(os.environ, values):
            config = module._load_configured_r4_target()
        self.assertEqual(config["host"], "localhost")
        self.assertEqual(config["port"], 5432)
        self.assertEqual(config["dbname"], EXPECTED_DATABASE_NAME)
        self.assertEqual(config["user"], "probe-user")
        self.assertEqual(config["password"], "IN_MEMORY_ONLY_SENTINEL")
