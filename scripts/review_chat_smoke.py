"""Adjudicate saved HTTP outputs without trusting the model's full/verified label.

Checks known reviewed values and structural completeness; it is not an oracle
for the financial truth of every corpus claim. No service or provider calls.
"""
import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path

try:  # Works when imported from the repository root and when run directly.
    from scripts.chat_eval_contract import score_case_gold
except ModuleNotFoundError:  # pragma: no cover - direct ``python scripts/...``
    from chat_eval_contract import score_case_gold


def decimal(value):
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def review(case, result):
    snapshot = result.get('snapshot') if isinstance(result, dict) else {}
    body = snapshot.get('body', {}) if isinstance(snapshot, dict) else {}
    if not isinstance(body, dict):
        body = {}
    answer = body.get('answer') or {}
    if not isinstance(answer, dict):
        answer = {}
    claims = answer.get('claims') or []
    if not isinstance(claims, list):
        claims = []
    claims = [claim for claim in claims if isinstance(claim, dict)]
    state = answer.get('state')
    evidence = body.get('evidence') or []
    if not isinstance(evidence, list):
        evidence = []
    sources = {
        str(receipt.get('evidence_id'))
        for receipt in evidence
        if isinstance(receipt, dict) and receipt.get('evidence_id') is not None
    }
    failures, gaps = [], []
    if body.get('status') != 'completed':
        failures.append('transport_not_completed')
    for claim in claims:
        if claim.get('value') is not None:
            ids = {str(item) for item in (claim.get('evidence_ids') or [])}
            if not ids or not ids.issubset(sources):
                failures.append('numeric_claim_missing_receipt')
        operation = claim.get('operation')
        operands = claim.get('operands') or []
        if operation in {'percentage_change', 'difference', 'ratio', 'sum', 'average'} and (
            len(operands) != 2 or not all(isinstance(operand, dict) for operand in operands)
        ):
            failures.append('derived_operands_unverified')
        if (
            operation in {'percentage_change', 'difference', 'ratio'}
            and len(operands) == 2
            and all(isinstance(operand, dict) for operand in operands)
        ):
            a, b = (decimal(o.get('value')) for o in operands)
            actual = decimal(claim.get('value'))
            if a is not None and b is not None and actual is not None:
                if operation == 'difference':
                    expected = a - b
                elif b == 0:
                    failures.append('division_by_zero_published')
                    continue
                elif operation == 'ratio':
                    expected = a / b
                else:
                    expected = (a - b) / b * 100
                if abs(actual - expected) > Decimal('0.00000001'):
                    failures.append('arithmetic_inconsistent_with_operands')
    if case.get('expected_operation'):
        if not any(c.get('operation') == case['expected_operation'] for c in claims):
            (failures if state == 'full' else gaps).append('requested_calculation_missing')
    if case.get('expected_periods'):
        periods = {
            c.get('period_end') or c.get('period')
            for c in claims
        }
        if not set(case['expected_periods']).issubset(periods):
            (failures if state == 'full' else gaps).append('requested_period_missing')
    gold = score_case_gold(case, answer, evidence)
    gold_status = gold.get('gold_status')
    gold_pass = None
    strict_gold_pass = bool(gold.get('strong_financial_pass'))
    if gold_status == 'weak_baseline':
        # Preserve the old field for consumers of the smoke artifact, while
        # the explicit level below prevents this value-only check from being
        # reported as independent financial truth.
        gold_pass = gold.get('legacy_baseline_pass')
        if not gold_pass:
            (failures if state in {'full', 'conditional', 'partial'} else gaps).append('reviewed_value_or_unit_missing')
    elif gold_status == 'graded':
        if not strict_gold_pass:
            stages = set(gold.get('stage_counts') or {})
            metadata_gap_stages = {
                'period_kind_missing', 'operation_missing', 'scope_missing',
                'basis_missing', 'claim_kind_missing', 'derived_gold_missing',
                'derived_operands_ungraded', 'derived_operands_unverified',
                'derived_operand_source_missing', 'derived_operand_source_needs_review',
            }
            if not gold.get('complete_gold'):
                stages.add('gold_incomplete')
            if gold.get('unmatched_goal_count'):
                if gold.get('fact_unmatched_goal_count') or not gold.get('goal_count'):
                    stages.add('gold_goal_unmatched')
            for stage in sorted(stages):
                # A different or repeated source location can still carry the
                # right fact.  Keep that source adjudication separate from a
                # semantic/value failure; a truly incompatible source remains
                # a failure stage.
                target = gaps if stage in metadata_gap_stages or stage in {'source_missing', 'source_needs_review'} else (failures if state in {'full', 'conditional', 'partial'} else gaps)
                target.append(f'gold_{stage}')
    elif gold_status == 'missing':
        gaps.append('gold_missing')
    if case['id'] in {'Q013', 'Q014', 'Q015'} and 'Chưa xác minh được dữ liệu mới nhất' in answer.get('text', ''):
        failures.append('current_in_metric_misread_as_latest')
    if case['id'] in {'Q035', 'Q037', 'Q038', 'Q039'} and state == 'full':
        failures.append('negative_case_needs_review')
    answerable_goal_count = gold.get('answerable_goal_count')
    answerable_matched_goal_count = gold.get('answerable_matched_goal_count')
    false_full = bool(
        gold_status == 'graded'
        and state == 'full'
        and answerable_goal_count
        and (gold.get('answerable_fact_matched_goal_count') or 0) != answerable_goal_count
    )
    # A reviewed PDF fact being answerable does not prove that the current
    # runtime corpus/provider could answer it.  Without an independent
    # capability-answerability gold axis, this label is unavailable rather
    # than a misleading green refusal result.
    false_insufficient = None
    # Transport, receipt, arithmetic, and other structural failures veto the
    # strict financial result.  The answer state itself is diagnostic only.
    strict_gold_pass = strict_gold_pass and not failures
    gold_pass = (
        gold.get('legacy_baseline_pass')
        if gold_status == 'weak_baseline'
        else strict_gold_pass
        if gold_status == 'graded'
        else None
    )
    return dict(
        id=case['id'],
        family=case['family'],
        state=state,
        # Compatibility field; inspect gold_level/strong_financial_pass for
        # the independent result.
        gold_pass=gold_pass,
        gold_status=gold_status,
        gold_level=gold.get('gold_level'),
        expected_operation=gold.get('expected_operation'),
        operation_status=gold.get('operation_status'),
        operation_stages=gold.get('operation_stages', []),
        strong_financial_pass=strict_gold_pass,
        legacy_baseline_pass=gold.get('legacy_baseline_pass'),
        goal_count=gold.get('goal_count', 0),
        matched_goal_count=gold.get('matched_goal_count', 0),
        unmatched_goal_count=gold.get('unmatched_goal_count', 0),
        fact_matched_goal_count=gold.get('fact_matched_goal_count', 0),
        source_matched_goal_count=gold.get('source_matched_goal_count', 0),
        source_needs_review_goal_count=gold.get('source_needs_review_goal_count', 0),
        source_missing_goal_count=gold.get('source_missing_goal_count', 0),
        metadata_ungraded_goal_count=gold.get('metadata_ungraded_goal_count', 0),
        answerable_goal_count=answerable_goal_count,
        answerable_matched_goal_count=answerable_matched_goal_count,
        answerable_fact_matched_goal_count=gold.get('answerable_fact_matched_goal_count'),
        answerable_goal_completion=gold.get('answerable_goal_completion'),
        answerable_fact_completion=gold.get('answerable_fact_completion'),
        unanswered_answerable_goal_count=(
            max(0, (answerable_goal_count or 0) - (gold.get('answerable_fact_matched_goal_count') or 0))
            if answerable_goal_count is not None else None
        ),
        goal_results=gold.get('goal_results', []),
        gold_stage_counts=gold.get('stage_counts', {}),
        false_full_against_gold=false_full,
        false_insufficient_against_gold=false_insufficient,
        failures=sorted(set(failures)),
        gaps=sorted(set(gaps)),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_dir', type=Path)
    parser.add_argument('--catalog', type=Path, default=Path('scripts/fixtures/chat_system_smoke.v1.jsonl'))
    parser.add_argument(
        '--gold',
        type=Path,
        default=None,
        help='Optional independent gold JSON fixture; cases are joined by id.',
    )
    parser.add_argument(
        '--output-dir',
        type=Path,
        default=None,
        help='Directory for adjudication.json (defaults to run_dir for compatibility).',
    )
    args = parser.parse_args()
    cases = [json.loads(line) for line in args.catalog.read_text(encoding='utf-8').splitlines() if line.strip()]
    if args.gold is not None:
        gold_document = json.loads(args.gold.read_text(encoding='utf-8'))
        gold_cases = gold_document.get('cases', []) if isinstance(gold_document, dict) else []
        gold_by_id = {
            str(item.get('id')): item
            for item in gold_cases
            if isinstance(item, dict) and item.get('id') is not None
        }
        cases = [
            {**case, 'gold': gold_by_id[str(case.get('id'))].get('gold')}
            if str(case.get('id')) in gold_by_id and isinstance(case, dict)
            else case
            for case in cases
        ]
    rows = []
    for case in cases:
        path = args.run_dir / (case['id'] + '.json')
        if path.exists():
            rows.append(review(case, json.loads(path.read_text(encoding='utf-8'))))
    graded_rows = [row for row in rows if row.get('gold_status') == 'graded']
    answerable_goal_count = sum(row.get('answerable_goal_count') or 0 for row in graded_rows)
    answerable_matched_goal_count = sum(row.get('answerable_matched_goal_count') or 0 for row in graded_rows)
    answerable_fact_matched_goal_count = sum(row.get('answerable_fact_matched_goal_count') or 0 for row in graded_rows)
    output = dict(
        recorded=len(rows),
        expected=len(cases),
        states=dict(Counter(r['state'] for r in rows)),
        gold_status_counts=dict(Counter(r.get('gold_status') for r in rows)),
        # Legacy summary fields are retained for old smoke consumers.  They
        # describe weak value controls, never independent financial truth.
        reviewed_value_checks=sum(r.get('gold_level') == 'weak_baseline' for r in rows),
        reviewed_value_passes=sum(r.get('legacy_baseline_pass') is True for r in rows),
        weak_baseline_checks=sum(r.get('gold_level') == 'weak_baseline' for r in rows),
        weak_baseline_passes=sum(r.get('legacy_baseline_pass') is True for r in rows),
        structured_gold_checks=len(graded_rows),
        strong_financial_checks=sum(r.get('gold_level') == 'independent' for r in rows),
        strong_financial_passes=sum(r.get('strong_financial_pass') is True for r in rows),
        gold_goal_count=sum(r.get('goal_count') or 0 for r in graded_rows),
        gold_matched_goal_count=sum(r.get('matched_goal_count') or 0 for r in graded_rows),
        gold_unmatched_goal_count=sum(r.get('unmatched_goal_count') or 0 for r in graded_rows),
        operation_status_counts=dict(Counter(r.get('operation_status') for r in graded_rows)),
        metadata_ungraded_goal_count=sum(r.get('metadata_ungraded_goal_count') or 0 for r in rows),
        answerable_goal_count=answerable_goal_count,
        answerable_matched_goal_count=answerable_matched_goal_count,
        answerable_fact_matched_goal_count=answerable_fact_matched_goal_count,
        answerable_goal_completion=(
            answerable_matched_goal_count / answerable_goal_count
            if answerable_goal_count else None
        ),
        answerable_fact_completion=(
            answerable_fact_matched_goal_count / answerable_goal_count
            if answerable_goal_count else None
        ),
        false_full_against_gold=sum(row.get('false_full_against_gold', False) for row in rows),
        false_insufficient_against_gold=None,
        false_insufficient_status='unavailable_without_independent_capability_answerability_gold',
        unanswered_answerable_goal_count=sum(row.get('unanswered_answerable_goal_count') or 0 for row in rows),
        failure_counts=dict(Counter(f for r in rows for f in r['failures'])),
        gap_counts=dict(Counter(f for r in rows for f in r['gaps'])),
        cases=rows,
        limitation=(
            'Independent financial passes require explicit structured gold with '
            'issuer, metric, period/end, scope, unit, value, and reviewed source '
            'coordinates. Legacy expected_verified_value rows are weak value/unit '
            'baselines; ungraded or missing gold is not a financial failure. '
            'Answerability metrics use only explicit gold, never runtime coverage. '
            'Calculation gold requires independently bound operands and a recomputed '
            'Decimal result; source coordinates must come from evidence receipts. '
            'False-insufficient classification is unavailable without independent '
            'capability-answerability gold; unanswered explicit goals are counted separately.'
        ),
    )
    output_dir = args.output_dir or args.run_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / 'adjudication.json').write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k:v for k,v in output.items() if k != 'cases'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
