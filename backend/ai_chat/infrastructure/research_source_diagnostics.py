"""Bounded, read-only diagnostics for the configured R4 warehouse dependency."""
from __future__ import annotations

from collections.abc import Mapping
import re


SCHEMA_VERSION = "r4-source-diagnostic/v1"
EXPECTED_DATABASE_NAME = "tradingweb_knowledge_r2_evaluation_1103_20260829"
EXPECTED_RELATIONS = (
    "ai_chat_local_structured_financial_facts",
    "ai_knowledge_document_versions",
    "ai_knowledge_documents",
    "ai_knowledge_chunks",
)
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_CONFIG_KEYS = frozenset({"host", "port", "dbname", "user", "password"})
_STAGE_NAMES = ("connect", "read_only", "static_relations")
_SQLSTATE_RE = re.compile(r"[0-9A-Z]{5}\Z")


def _sqlstate_class(error: BaseException) -> str | None:
    try:
        state = getattr(error, "sqlstate", None)
    except Exception:
        return None
    if isinstance(state, str) and _SQLSTATE_RE.fullmatch(state):
        return state[:2]
    return None


def _error_family(error: BaseException) -> str:
    if _sqlstate_class(error) is not None:
        return "database"
    if isinstance(error, TimeoutError):
        return "timeout"
    return "unknown"


def _stage(name: str, status: str = "NOT_RUN", *, error_family: str | None = None,
           sqlstate_class: str | None = None, **details) -> dict:
    result = {
        "stage": name,
        "status": status,
        "error_family": error_family,
        "sqlstate_class": sqlstate_class,
    }
    result.update(details)
    return result


def _report(status: str = "NOT_RUN") -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "acceptance_scope": "connection_read_only_static_relations_only",
        "target": "configured_loopback",
        "stages": [_stage(name) for name in _STAGE_NAMES],
        "relation_availability": {name: None for name in EXPECTED_RELATIONS},
        "cleanup": _stage("cleanup"),
    }


def _mark(report: dict, name: str, status: str, *, error: BaseException | None = None,
          family: str | None = None, **details) -> None:
    stage = next(item for item in report["stages"] if item["stage"] == name)
    stage["status"] = status
    stage["error_family"] = family if family is not None else (_error_family(error) if error else None)
    stage["sqlstate_class"] = _sqlstate_class(error) if error else None
    stage.update(details)


def _valid_config(connection_config) -> bool:
    if not isinstance(connection_config, Mapping):
        return False
    if set(connection_config) != _CONFIG_KEYS:
        return False
    host = connection_config.get("host")
    if not isinstance(host, str) or host not in _LOOPBACK_HOSTS:
        return False
    if connection_config.get("dbname") != EXPECTED_DATABASE_NAME:
        return False
    return (
        type(connection_config.get("port")) is int
        and 1 <= connection_config["port"] <= 65535
        and all(type(connection_config.get(key)) is str and bool(connection_config[key])
                for key in ("dbname", "user", "password"))
    )


def _first_value(row):
    if row is None:
        return None
    if isinstance(row, Mapping):
        return next(iter(row.values()), None)
    try:
        return row[0]
    except (IndexError, KeyError, TypeError):
        return None


def probe_research_source(connection_config, *, connect=None) -> dict:
    """Probe connection, read-only mode, and static relation presence only.

    The caller supplies the R4 source profile's configured target. This function
    accepts loopback targets only, replaces connection/statement timeout options,
    reads no source rows, and never includes configuration or exception text in
    its result.
    """
    report = _report()
    if not _valid_config(connection_config):
        host = connection_config.get("host") if isinstance(connection_config, Mapping) else None
        dbname = connection_config.get("dbname") if isinstance(connection_config, Mapping) else None
        target_rejected = ((isinstance(host, str) and host not in _LOOPBACK_HOSTS)
                           or (isinstance(dbname, str) and dbname != EXPECTED_DATABASE_NAME))
        _mark(report, "connect", "NOT_RUN",
              family="target_rejected" if target_rejected else "configuration")
        report["target"] = "rejected_or_invalid"
        return report

    kwargs = {key: connection_config[key] for key in ("host", "port", "dbname", "user", "password")}
    kwargs.update(
        connect_timeout=5,
        options="-c default_transaction_read_only=on -c statement_timeout=5000",
    )
    connection = None
    failed = False
    try:
        connector = connect
        if connector is None:
            import psycopg
            connector = psycopg.connect
        connection = connector(**kwargs)
        _mark(report, "connect", "PASS")

        try:
            read_only = _first_value(
                connection.execute("SHOW transaction_read_only").fetchone()
            )
        except Exception as error:
            _mark(report, "read_only", "FAIL", error=error)
            failed = True
            return report
        if read_only != "on":
            _mark(report, "read_only", "FAIL", family="unknown")
            failed = True
            return report
        _mark(report, "read_only", "PASS")

        missing = []
        for relation in EXPECTED_RELATIONS:
            try:
                value = _first_value(
                    connection.execute("SELECT to_regclass(%s)", (relation,)).fetchone()
                )
            except Exception as error:
                _mark(report, "static_relations", "FAIL", error=error,
                      checked_relations=sum(value is not None for value in report["relation_availability"].values()))
                failed = True
                return report
            available = value is not None
            report["relation_availability"][relation] = available
            if not available:
                missing.append(relation)
        if missing:
            _mark(report, "static_relations", "FAIL", missing_relations=missing)
            failed = True
            return report
        _mark(report, "static_relations", "PASS")
    except Exception as error:
        _mark(report, "connect", "FAIL", error=error)
        failed = True
        return report
    finally:
        if connection is not None:
            cleanup_error = None
            try:
                connection.rollback()
            except Exception as error:
                cleanup_error = error
            try:
                connection.close()
            except Exception as error:
                if cleanup_error is None:
                    cleanup_error = error
            if cleanup_error is None:
                report["cleanup"] = _stage("cleanup", "PASS")
            else:
                report["cleanup"] = _stage("cleanup", "FAIL",
                    error_family=_error_family(cleanup_error),
                    sqlstate_class=_sqlstate_class(cleanup_error))
                failed = True
        if failed or any(stage["status"] != "PASS" for stage in report["stages"]):
            report["status"] = "FAIL"
        elif report["cleanup"]["status"] == "PASS":
            report["status"] = "PASS"
        else:
            report["status"] = "FAIL"
    return report
