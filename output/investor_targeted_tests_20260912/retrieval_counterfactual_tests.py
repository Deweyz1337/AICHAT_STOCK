"""Twelve bounded, read-only R2 counterfactuals; no LLM or backend edits."""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from dataclasses import asdict, replace
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings_chat_r2_e2e"
import django
django.setup()

from django.conf import settings
from django.db import connections, transaction
from ai_chat.domain.contracts import Obligation
from ai_chat.infrastructure.knowledge import (
    DjangoFinancialNoteKnowledgeRepositoryV2,
    _requested_consolidation, _requested_document_period, _requested_report_type,
)
from ai_knowledge.application.ports import RetrievalFilter
from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
from ai_knowledge.application.typed_query import QueryPlanningContext
from ai_knowledge.application.typed_tables import TypedFinancialTable
from ai_knowledge.application.table_candidates import (
    HierarchicalTableCandidateBuilder, candidate_table_families, _fold,
)
from ai_knowledge.application.coordinate_resolver import FinancialCoordinateResolver
from ai_knowledge.infrastructure.repository import DjangoKnowledgeSearchRepository

OUT = Path(__file__).resolve().parent
BASE = ROOT / "output/investor_precision_50_20260912"
repo = DjangoKnowledgeSearchRepository(database_alias="knowledge")
planner = FinancialQueryPlannerV2()
builder = HierarchicalTableCandidateBuilder()
resolver = FinancialCoordinateResolver(builder)


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def load_case(case_id):
    saved = json.loads((BASE / f"{case_id}.json").read_text(encoding="utf-8"))
    trace = [json.loads(line) for line in (BASE / "traces" / f"{saved['turn_id']}.jsonl").read_text(encoding="utf-8").splitlines()]
    probe_call = next(x for x in trace if x["method"].endswith(".probe_coverage") and x["event"] == "call")
    obligation = probe_call["arguments"]["obligation"]
    for key in ("entities", "action_types", "relation_predicates"):
        obligation[key] = tuple(obligation.get(key) or ())
    return saved, Obligation(**obligation)


def cell_brief(table, cell):
    return {
        "table_id": table.table_id, "document_version_id": table.document_version_id,
        "source_locator": table.source_locator, "table_family": table.table_family,
        "table_title": table.table_title, "note_title": table.note_title,
        "ticker": table.ticker, "document_period": table.report_period,
        "report_type": table.report_type, "consolidated": table.consolidated,
        **cell.as_dict(),
    }


def corpus_inventory(ticker):
    filters = RetrievalFilter(tenant_key="public", corpus_id=settings.AI_KNOWLEDGE_CORPUS_ID,
        ticker=ticker, answer_eligible_only=True)
    qs = repo._eligible_queryset(filters, database_alias="knowledge")
    docs = {}
    tables = []
    for chunk in qs.order_by("chunk_id").iterator(chunk_size=100):
        d = chunk.version.document
        key = chunk.version.version_id
        docs.setdefault(key, {"document_version_id": key, "period_end": str(d.period_end),
            "report_type": d.report_type, "consolidated": d.consolidated,
            "source_uri": chunk.version.source_uri, "source_file": chunk.version.source_file,
            "searchable_chunks": 0, "typed_tables": 0})["searchable_chunks"] += 1
        payload = (chunk.metadata or {}).get("typed_table_contract_v2")
        if isinstance(payload, dict):
            docs[key]["typed_tables"] += 1
            table = TypedFinancialTable.from_dict(payload)
            if table.searchable:
                tables.append(table)
    patterns = {
        "DGW": ("doanh thu ban hang", "giam tru doanh thu", "doanh thu thuan"),
        "MWG": ("doanh thu thuan",),
        "REE": ("tien va cac khoan tuong duong tien", "tien va tuong duong tien"),
        "VHM": ("vingroup", "cho vay", "lai cho vay"),
    }[ticker]
    hits = []
    for table in tables:
        for cell in table.cells:
            if any(p in _fold(" ".join(cell.row_path)) for p in patterns):
                if cell.status.value not in ("missing", "reference_only", "not_applicable"):
                    hits.append(cell_brief(table, cell))
    return {"documents": sorted(docs.values(), key=lambda d:(d["period_end"],str(d["consolidated"]),d["document_version_id"])),
        "searchable_typed_tables": len(tables),
        "table_family_counts": dict(Counter(t.table_family for t in tables)),
        "target_label_cell_count": len(hits),
        "target_label_cells": hits,
        "target_label_match_rules": list(patterns),
        "warning": "Label matches are corpus diagnostics, not validated answers or gold. Document and cell periods are separate."}


def run_branch(case_id, name, query, obligation, *, ticker=None, force_scope=None, clear_title=False):
    actual_ticker = ticker or obligation.entities[0]
    scope = _requested_consolidation(query) if force_scope is None else force_scope
    plan = planner.plan(query, QueryPlanningContext(ticker=actual_ticker, consolidated=scope))
    if force_scope is not None:
        plan = replace(plan, consolidated=force_scope)
    if clear_title:
        # Only the explicit hard requirement changes; soft title terms remain intact.
        plan = replace(plan, explicit_table_title_terms=())
    branch_obligation = replace(obligation, entities=(actual_ticker,), query_text=query)
    if clear_title or force_scope is not None:
        class FixedPlanner:
            def plan(self, *args, **kwargs):
                return plan
        probe_adapter = DjangoFinancialNoteKnowledgeRepositoryV2(repository=repo, planner=FixedPlanner())
    else:
        probe_adapter = DjangoFinancialNoteKnowledgeRepositoryV2(repository=repo)
    probe_result = probe_adapter.probe_coverage(branch_obligation)
    requested_period = _requested_document_period(query)
    filters = RetrievalFilter(tenant_key="public", corpus_id=settings.AI_KNOWLEDGE_CORPUS_ID,
        ticker=plan.ticker or actual_ticker, period_end=requested_period,
        report_type=plan.report_type or _requested_report_type(query),
        consolidated=plan.consolidated if plan.consolidated is not None else scope,
        answer_eligible_only=True, section_types=("financial_note_table",),
        period_end_from=min(date.fromisoformat(p) for p in plan.periods) if plan.periods and requested_period is None else None,
        latest_period_only=not plan.periods and not plan.explicit_table_title_terms)
    families = () if plan.explicit_table_title_terms else candidate_table_families(plan.table_families)
    tables = repo.iter_typed_tables(filters, limit=50, table_families=families, table_title_terms=plan.table_title_terms)
    candidates = builder.build(plan, tables)
    eligible = [c for c in candidates.cell_candidates if all((c.matches_required_dimensions,c.matches_measure,c.matches_period,c.matches_scope))]
    resolution = resolver.resolve(plan,tables)
    qs = repo._eligible_queryset(filters,database_alias="knowledge").filter(metadata__has_key="typed_table_contract_v2")
    return {"case_id":case_id,"branch":name,"query":query,
        "intervention":{"ticker":ticker,"forced_scope":force_scope,"clear_explicit_title_only":clear_title},
        "resolved_query":plan.as_dict(),"probe_coverage":probe_result,
        "retrieval_filter":asdict(filters),"retrieval_table_families":list(families),
        "eligible_typed_chunk_count_before_family":qs.count(),"retrieved_tables":len(tables),
        "table_count_passing_plan":sum(builder._table_eligibility(plan,t) is not None for t in tables),
        "candidate_tables_capped_10":len(candidates.table_candidates),
        "candidate_cells_capped_250":len(candidates.cell_candidates),
        "cells_matching_all_candidate_flags_capped_250":len(eligible),
        "resolver_status":resolution.status.value,"resolver_reason":resolution.reason,
        "missing_dimensions":list(resolution.missing_dimensions),
        "eligible_candidate_samples":[cell_brief(c.table,c.cell) for c in eligible[:12]],
        "candidate_samples":[{**cell_brief(c.table,c.cell),"flags":{"required":c.matches_required_dimensions,
            "measure":c.matches_measure,"period":c.matches_period,"scope":c.matches_scope}} for c in candidates.cell_candidates[:12]],
        "table_samples":[{k:v for k,v in t.as_dict().items() if k not in ("cells","row_axis","column_axis")} for t in tables[:12]]}


def main():
    output = {"generated_at":datetime.now(timezone.utc).isoformat(),"settings":"config.settings_chat_r2_e2e",
        "corpus_id":settings.AI_KNOWLEDGE_CORPUS_ID,"scope":"4 cases, 12 branches, no LLM, no ingestion, no backend change",
        "database_read_only":True,"cases":[],"inventories":{},"limitations":[
            "Component counterfactuals, not an end-to-end answer rerun.",
            "Candidate flags are implementation eligibility, not financial correctness.",
            "Corpus inventory reads published and accepted chunks only; no external PDF gold verification.",
            "Metadata filters use document dates; candidate cells may refer to other dates."]}
    try:
        with transaction.atomic(using="knowledge"):
            with connections["knowledge"].cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                cur.execute("SHOW transaction_read_only")
                output["transaction_read_only_setting"] = cur.fetchone()[0]
            for case_id, ticker in (("Q02","DGW"),("Q07","MWG"),("Q12","REE"),("Q31","VHM")):
                saved, obligation = load_case(case_id)
                query = saved["question"]
                branches = [run_branch(case_id,"original",query,obligation)]
                if case_id == "Q02":
                    branches.append(run_branch(case_id,"clear_explicit_title_only",query,obligation,clear_title=True))
                    branches.append(run_branch(case_id,"remove_initial_Trong",query.removeprefix("Trong "),obligation))
                elif case_id == "Q07":
                    branches.append(run_branch(case_id,"correct_ticker_only",query,obligation,ticker=ticker))
                    branches.append(run_branch(case_id,"correct_ticker_and_numeric_quarter",query.replace("quý III/2025","quý 3/2025"),obligation,ticker=ticker))
                elif case_id == "Q12":
                    branches.append(run_branch(case_id,"standalone_scope_branch",query.replace("BCTC riêng và BCTC hợp nhất","BCTC riêng lẻ"),obligation,force_scope=False))
                    branches.append(run_branch(case_id,"consolidated_scope_branch",query.replace("BCTC riêng và BCTC hợp nhất","BCTC hợp nhất"),obligation,force_scope=True))
                elif case_id == "Q31":
                    branches.append(run_branch(case_id,"force_standalone_only",query,obligation,force_scope=False))
                    branches.append(run_branch(case_id,"standalone_and_clear_title",query,obligation,force_scope=False,clear_title=True))
                output["cases"].append({"case_id":case_id,"ticker":ticker,"original_obligation":asdict(obligation),"branches":branches})
                output["inventories"][ticker] = corpus_inventory(ticker)
                dump(OUT / "retrieval_counterfactual_raw.json",output)
                print(case_id, [(b["branch"],b["probe_coverage"],b["retrieved_tables"],b["table_count_passing_plan"],b["cells_matching_all_candidate_flags_capped_250"],b["resolver_status"]) for b in branches],flush=True)
        output["branch_count"] = sum(len(c["branches"]) for c in output["cases"])
        assert output["branch_count"] == 12
    except Exception as exc:
        output["blocker"] = {"exception_class":type(exc).__name__,"message":str(exc)}
        raise
    finally:
        dump(OUT / "retrieval_counterfactual_raw.json",output)


if __name__ == "__main__":
    main()
