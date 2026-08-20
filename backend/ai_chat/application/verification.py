from __future__ import annotations

from dataclasses import replace

from ai_chat.domain.contracts import Answer


class UnverifiedClaims(ValueError):
    pass


def bind_verified_claims(answer: Answer) -> Answer:
    """Bind every published claim to one or more admitted evidence receipts.

    Existing deterministic handlers either emit one receipt for the whole
    result set or emit receipts in the same order as their claims.  Handlers
    with more complex provenance must provide ``evidence_ids`` explicitly.
    """
    if not answer.claims:
        return answer
    if not answer.evidence:
        raise UnverifiedClaims("claims_without_evidence")

    evidence_ids = [receipt.evidence_id for receipt in answer.evidence]
    if any(not evidence_id for evidence_id in evidence_ids):
        raise UnverifiedClaims("empty_evidence_id")
    if len(set(evidence_ids)) != len(evidence_ids):
        raise UnverifiedClaims("duplicate_evidence_id")
    accepted = set(evidence_ids)

    bound_claims: list[dict[str, object]] = []
    for index, original in enumerate(answer.claims):
        claim = dict(original)
        explicit = claim.get("evidence_ids")
        if explicit is not None:
            if not isinstance(explicit, (list, tuple)) or not explicit:
                raise UnverifiedClaims("invalid_claim_evidence_ids")
            bound = [str(value) for value in explicit]
            if len(set(bound)) != len(bound):
                raise UnverifiedClaims("duplicate_claim_evidence_id")
            if not set(bound).issubset(accepted):
                raise UnverifiedClaims("unknown_claim_evidence_id")
            expected_scope = claim.get("claim_scope") or claim.get("claim_id")
            if expected_scope is not None:
                matching = {
                    receipt.evidence_id
                    for receipt in answer.evidence
                    if receipt.claim_scope == str(expected_scope)
                }
                if not set(bound).issubset(matching):
                    raise UnverifiedClaims("claim_evidence_scope_mismatch")
        elif claim.get("claim_id"):
            claim_id = str(claim["claim_id"])
            source_cells_raw = claim.get("source_cell_ids")
            if source_cells_raw is not None and not isinstance(
                source_cells_raw,
                (list, tuple),
            ):
                raise UnverifiedClaims("invalid_source_cell_ids")
            source_cells = [str(value) for value in (source_cells_raw or ())]
            if source_cells:
                expected_ids = {f"{claim_id}:{cell_id}" for cell_id in source_cells}
                matching_ids = {
                    receipt.evidence_id
                    for receipt in answer.evidence
                    if receipt.claim_scope == claim_id
                }
                if not expected_ids.issubset(matching_ids):
                    raise UnverifiedClaims("missing_claim_cell_evidence")
                bound = sorted(expected_ids)
            else:
                bound = [
                    receipt.evidence_id
                    for receipt in answer.evidence
                    if receipt.claim_scope == claim_id
                ]
            if not bound:
                raise UnverifiedClaims("claim_scope_without_evidence")
        elif len(evidence_ids) == 1:
            bound = [evidence_ids[0]]
        elif len(evidence_ids) == len(answer.claims):
            bound = [evidence_ids[index]]
        else:
            raise UnverifiedClaims("ambiguous_claim_evidence_mapping")
        claim["evidence_ids"] = bound
        claim["verification_status"] = "verified"
        bound_claims.append(claim)

    return replace(answer, claims=tuple(bound_claims))
