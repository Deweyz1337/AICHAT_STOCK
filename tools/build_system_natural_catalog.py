"""Export and validate the hand-authored system acceptance catalog.

This is an artifact builder, not a chatbot evaluator. No network or DB access.
Run from any directory with the repository's Python environment.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "evaluation/question_catalogs"
REPORTS = ROOT / "evaluation/reports"
SOURCE_ROOT = ROOT / "data/ai_knowledge/vn100_markdown"
INPUT = CATALOG / "system_natural_160_vi.md"
GROUP_COUNTS = dict(zip("ABCDEFGHIJK", (12, 16, 20, 16, 16, 12, 16, 10, 10, 12, 20)))
POLICIES = {
    "E": {"preferred": "R1", "capability": "stable_education", "condition": "Supported education registry; unknown topic is a capability gap, not an automatic R4 call."},
    "S": {"preferred": "R1", "allowed_alternative": "R2", "condition": "Exact structured obligations/operands; document fallback only if business-compatible and source-eligible."},
    "D": {"preferred": "R2", "condition": "Admitted document evidence satisfies requested table, narrative, period and scope."},
    "G": {"preferred": "R3", "allowed_alternative": "R2", "condition": "Graph needs active release, compatible relations and completeness for exhaustive claims; document fallback needs sufficient evidence."},
    "F": {"preferred": "R3+R2", "allowed_alternative": "R2", "condition": "Relations plus documentary explanation; a sufficient document answer does not require an empty graph step."},
    "M": {"preferred": "R1", "condition": "Requires capability-specific market/macro/event/profile/factor feed; financial statements cannot supply missing market prices."},
    "R": {"preferred": "R4", "condition": "Research/news admission under actual capability gate; unavailable runtime is a capability gap, not successful research."},
    "C": {"preferred": "clarify_or_correct_premise", "condition": "Resolve ambiguity/source mismatch before executing appropriate route; preserve any independently answerable obligation."},
    "P": {"preferred": "context_dependent", "condition": "Use verified prior conversation state/evidence, applying explicit subject, period and metric changes."},
}
# Ranges are Markdown lines actually inspected, not PDF page coordinates.
# The literal anchor must exist; hashes bind review notes to this local copy.
SOURCES = {
    "ACB25": ("ACB", "banking", "2025-12-31", "ANNUAL_AUDITED", [(1936, 2013)], "425.070.500"),
    "ACB26Q1": ("ACB", "banking", "2026-03-31", "QUARTERLY", [(360, 379)], "06/GPHĐKD"),
    "SSI25": ("SSI", "securities", "2025-12-31", "ANNUAL_AUDITED", [(144, 191), (1630, 1679), (2754, 2815)], "23.527.706.400"),
    "MWG25": ("MWG", "retail", "2025-12-31", "ANNUAL_AUDITED", [(1058, 1117)], "27.266.851.974.258"),
    "VNM25": ("VNM", "dairy", "2025-12-31", "ANNUAL_AUDITED", [(431, 478), (590, 615), (666, 713), (908, 916), (1168, 1204)], "8.668.137.048.520"),
    "REE25": ("REE", "infrastructure_energy", "2025-12-31", "ANNUAL_AUDITED", [(320, 320), (455, 519), (538, 561)], "2.710.883.355.362"),
    "GMD25": ("GMD", "ports_logistics", "2025-12-31", "ANNUAL_AUDITED", [(602, 691)], "46,00% | 46,00% | 54,00% | 54,00%"),
    "PVD25": ("PVD", "drilling_services", "2025-12-31", "ANNUAL_AUDITED", [(480, 540)], "PT PVD Indo | 40/100"),
    "HPG25": ("HPG", "steel", "2025-12-31", "ANNUAL_AUDITED", [(463, 504), (532, 552), (1169, 1208)], "8.300.890.304.205"),
    "BVH25": ("BVH", "insurance", "2025-12-31", "ANNUAL_AUDITED", [(785, 868), (1289, 1353)], "1.000.000.000.000"),
    "DPM25": ("DPM", "fertilizer", "2025-12-31", "ANNUAL_AUDITED", [(211, 213), (1025, 1069)], "863.220.978.143"),
    "VHC25": ("VHC", "seafood", "2025-12-31", "ANNUAL_AUDITED", [(144, 144), (990, 1034)], "2.608.925.552"),
    "FPT25": ("FPT", "technology", "2025-12-31", "ANNUAL_AUDITED", [(161, 186), (480, 545)], "49,52% | 80,15%"),
}


def number(value: str, *source_literals: str, unit: str = "VND") -> dict:
    return {"type": "numeric", "value": value, "unit": unit, "source_literals": list(source_literals)}


def difference(left: str, right: str, value: str, *source_literals: str, unit: str = "VND") -> dict:
    assert Decimal(left) - Decimal(right) == Decimal(value)
    return {**number(value, *source_literals, unit=unit), "operator": "difference", "operands": [left, right]}


GOLD = {
    "B01": number("40074851708537", "40.074.851.708.537"),
    "B02": number("8668137048520", "8.668.137.048.520"),
    "B03": number("8300890304205", "8.300.890.304.205"),
    "B04": number("27266851974258", "27.266.851.974.258"),
    "B09": number("311507363285", "311.507.363.285"),
    "B10": number("3225801463887", "3.225.801.463.887"),
    "B13": number("2007396516503", "2.007.396.516.503"),
    "B14": number("3519717447917", "3.519.717.447.917"),
    "C01": number("10436921442796", "10.436.921.442.796"),
    "C02": number("425070500", "425.070.500", unit="million_VND"),
    "C03": number("5190347", "5.190.347", unit="million_VND"),
    "C04": number("17843944", "17.843.944", unit="million_VND"),
    "C06": number("21394", "21.394 tỷ VND", unit="billion_VND"),
    "C07": number("1747", "1.747 tỷ VND", unit="billion_VND"),
    "C09": number("2472232575635", "2.472.232.575.635"),
    "C11": number("23527706400", "23.527.706.400"),
    "D02": difference("10436921442796", "6308558850359", "4128362592437", "10.436.921.442.796", "6.308.558.850.359"),
    "D03": difference("649924475", "3610185", "646314290", "649.924.475", "3.610.185"),
    "D04": {**number("6725367", "764.791", "770.229", "5.190.347", unit="million_VND"), "operator": "sum", "operands": ["764791", "770229", "5190347"]},
    "D05": {**number("1794879718871", "1.133.258.842", "1.629.746.460.029", "164.000.000.000"), "operator": "sum", "operands": ["1133258842", "1629746460029", "164000000000"]},
    "D07": number("1373248013263", "1.373.248.013.263"),
    "D08": number("21569837", "21.569.837", unit="million_VND"),
    "D09": difference("2710883355362", "2022498310795", "688385044567", "2.710.883.355.362", "2.022.498.310.795"),
    "D11": difference("3225801463887", "3091121577023", "134679886864", "3.225.801.463.887", "3.091.121.577.023"),
    "D13": difference("3137405004938", "2403092258057", "734312746881", "3.137.405.004.938", "2.403.092.258.057"),
    "I02": number("2439246", "2.439.246", unit="million_VND"),
    "K07": {**number("12475709858417", "10.436.921.442.796", "2.038.788.415.621"), "operator": "sum", "operands": ["10436921442796", "2038788415621"]},
    "K08": {**number("7703416195259", "6.308.558.850.359", "1.394.857.344.900"), "operator": "sum", "operands": ["6308558850359", "1394857344900"]},
    "K18": difference("3485997093", "2608925552", "877071541", "3.485.997.093", "2.608.925.552"),
}


def normalize(text: str) -> str:
    text = text.casefold().replace("đ", "d")
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", text))


def write_json(path: Path, obj: object) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    sources, contents = {}, {}
    for key, (ticker, sector, period, report_type, ranges, anchor) in SOURCES.items():
        path = SOURCE_ROOT / f"{ticker}__{period}__HN__{report_type}.md"
        raw = path.read_bytes()
        content = raw.decode("utf-8-sig")
        lines = content.splitlines()
        assert anchor in content, f"Missing anchor: {key}"
        assert all(1 <= start <= end <= len(lines) for start, end in ranges)
        sources[key] = {
            "ticker": ticker, "sector": sector, "period_end": period,
            "consolidated": True, "report_type": report_type,
            "path": path.relative_to(ROOT).as_posix(),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "reviewed_markdown_line_ranges": ranges,
            "anchor": anchor,
            "anchor_line": next(i for i, line in enumerate(lines, 1) if anchor in line),
            "review_level": "converted_markdown_sections_read_not_pdf_verified",
            "serving_eligibility": "must_check_active_published_acceptance_at_run_time",
        }
        contents[key] = content

    cases = []
    for line in INPUT.read_text(encoding="utf-8").splitlines():
        if not re.match(r"^\| [A-K]\d{2} \|", line):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        assert len(cells) == 5, line
        case_id, question, route, refs, criteria = cells
        assert route in POLICIES and question and criteria
        source_ids = [] if refs == "CONTRACT" else refs.split(",")
        assert all(key in sources for key in source_ids), refs
        group, sequence = case_id[0], int(case_id[1:])
        conversation = f"K{(sequence - 1) // 4 + 1:02d}" if group == "K" else None
        gold = GOLD.get(case_id)
        if gold:
            source_text = "\n".join(contents[key] for key in source_ids)
            assert all(literal in source_text for literal in gold["source_literals"]), case_id
            if gold.get("operator") == "sum":
                assert sum(map(Decimal, gold["operands"])) == Decimal(gold["value"]), case_id
        cases.append({
            "schema_version": "system_natural_case.v1", "case_id": case_id,
            "group": group, "question": question, "route_policy_code": route,
            "route_policy": POLICIES[route], "acceptance_criteria_vi": criteria,
            "source_ids": source_ids,
            "gold_maturity": "source_anchored" if gold else "requires_gold_review" if source_ids else "contract_only",
            "gold": gold,
            "gold_limit": "Numeric anchor alone does not grade semantics, completeness, citations or eligibility; PDF verification pending." if gold else None,
            "conversation_group": conversation,
            "turn_index": (sequence - 1) % 4 + 1 if conversation else 1,
            "depends_on": [f"K{sequence - 1:02d}"] if conversation and (sequence - 1) % 4 else [],
            "request_mode": "automatic", "input_must_not_be_rewritten": True,
            "clock_for_relative_dates": "2026-09-05T12:00:00+07:00",
            "evaluation_status": "not_run",
        })

    assert len(cases) == 160
    assert Counter(case["group"] for case in cases) == Counter(GROUP_COUNTS)
    assert len({case["case_id"] for case in cases}) == 160
    for group, count in GROUP_COUNTS.items():
        assert {case["case_id"] for case in cases if case["group"] == group} == {f"{group}{i:02d}" for i in range(1, count + 1)}
    normalized = [normalize(case["question"]) for case in cases]
    assert len(set(normalized)) == len(normalized), "Duplicate normalized question"
    near = []
    for i, left in enumerate(cases):
        for j in range(i + 1, len(cases)):
            score = SequenceMatcher(None, normalized[i], normalized[j]).ratio()
            if score >= 0.78:
                near.append({"left": left["case_id"], "right": cases[j]["case_id"], "similarity": round(score, 3)})
    existing_matches = []
    for path in sorted(CATALOG.glob("*.txt")):
        if path.name.startswith("system_natural_"):
            continue
        old = {normalize(re.sub(r"^\d+\.\s*", "", line.strip())) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()}
        for case, norm in zip(cases, normalized):
            if norm in old:
                existing_matches.append({"case_id": case["case_id"], "catalog": path.name})
    report = {
        "catalog_count": len(cases), "single_turn_count": 140,
        "multi_turn_count": 20, "conversation_groups": 5,
        "source_documents": len(sources),
        "source_companies": len({s["ticker"] for s in sources.values()}),
        "source_sectors": len({s["sector"] for s in sources.values()}),
        "group_counts": dict(Counter(case["group"] for case in cases)),
        "route_policy_counts": dict(Counter(case["route_policy_code"] for case in cases)),
        "gold_maturity_counts": dict(Counter(case["gold_maturity"] for case in cases)),
        "exact_normalized_duplicates": 0, "existing_catalog_exact_matches": existing_matches,
        "near_text_pairs_for_semantic_review": near,
        "semantic_dedup_limit": "Text similarity is not semantic proof. Intentional regression and context variations require human review.",
        "numeric_anchor_and_arithmetic_checks": "passed",
        "chat_evaluation": "not_run",
    }
    (CATALOG / "system_natural_160_vi.jsonl").write_text("".join(json.dumps(case, ensure_ascii=False) + "\n" for case in cases), encoding="utf-8")
    singles = [case for case in cases if not case["conversation_group"]]
    (CATALOG / "system_natural_160_single_turn_vi.txt").write_text("".join(f"{i}. {case['question']}\n" for i, case in enumerate(singles, 1)), encoding="utf-8")
    write_json(CATALOG / "system_natural_160_sources.json", sources)
    write_json(REPORTS / "system_natural_160_validation.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
