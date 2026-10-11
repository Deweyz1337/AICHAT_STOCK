"""Provider-free retrieval/admission. No synthesizer, run, reservation or answer."""
from datetime import timedelta
from uuid import uuid4

from ...domain.research_contracts import ResearchRequest, canonical_request_hash
from ...domain.research_evidence import digest, require
from ...domain.research_preparation import ResearchPreparationSnapshot
from ...domain.research_preparation_request import (ResearchPreparationRequest,
                                                    canonical_preparation_request_hash)
from .evidence import admit_observation, validate_source_grant


def _request_parts(request):
    if type(request) is ResearchRequest:
        from .live import requirements_for
        return request, requirements_for(request), canonical_request_hash(request)
    require(type(request) is ResearchPreparationRequest, "invalid_request", "Unsupported preparation request")
    from .preparation_catalog import requirements_for_preparation
    return request.to_research_request(), requirements_for_preparation(request), canonical_preparation_request_hash(request)


def policy_hash(source):
    # This adapter's pinned, server-owned policy is part of the immutable package.
    return digest(source.policy.__dict__)


def validate_preparation(snapshot, authority, source, *, now):
    require(type(snapshot) is ResearchPreparationSnapshot, "invalid_preparation", "Invalid source package")
    require(snapshot.prepared_at <= now < snapshot.expires_at, "source_expired", "Source package expired")
    require(snapshot.source_policy_hash == policy_hash(source), "source_changed", "Source policy changed")
    source_request, expected_requirements, request_hash = _request_parts(snapshot.request)
    require(snapshot.requirements == expected_requirements and snapshot.request_hash == request_hash,
            "invalid_preparation", "Requirements or request binding changed")
    source.validate_access(snapshot.requirements, authority=authority, source_authority=source, now=now)
    requirements = {item.obligation_id: item for item in snapshot.requirements}
    for item in snapshot.evidence:
        require(item.accepted_at <= now and snapshot.expires_at <= item.grant.valid_until,
                "source_expired", "Admission lifetime is invalid")
        ref = item.observation.reference
        # Re-run the consumer, including exact axes/as-of checks and current rights.
        current = admit_observation(item.observation, requirements[ref.obligation_id], source_request,
                                    authority, source, now=now)
        validate_source_grant(ref, item.grant, authority, now=now)
        require(current.grant.source_epoch == item.grant.source_epoch,
                "source_changed", "Source changed after preparation")
    return snapshot


def prepare_evidence(request, authority, source, *, clock):
    source_request, requirements, request_hash = _request_parts(request)
    started = clock()
    deadline = started + timedelta(seconds=60)
    source.validate_access(requirements, authority=authority, source_authority=source, now=started)
    evidence = []
    for requirement in requirements:
        require(clock() < deadline, "deadline_exceeded", "Source preparation exceeded its deadline")
        candidates = source.retrieve(requirement, request=source_request, authority=authority)
        require(type(candidates) is tuple and len(candidates) <= 32,
                "ambiguous_evidence", "Source preparation exceeded candidate bounds")
        for candidate in candidates:
            evidence.append(admit_observation(candidate, requirement, source_request, authority, source, now=clock()))
        require(len(evidence) <= 128, "invalid_preparation", "Source package exceeds bounds")
    prepared_at = clock()
    require(prepared_at < deadline, "deadline_exceeded", "Source preparation exceeded its deadline")
    covered = {item.observation.reference.obligation_id for item in evidence}
    expires_at = min([prepared_at + timedelta(hours=24), *(item.grant.valid_until for item in evidence)])
    snapshot = ResearchPreparationSnapshot(str(uuid4()), request, request_hash, policy_hash(source),
        prepared_at, expires_at, requirements, tuple(evidence),
        tuple(item.obligation_id for item in requirements if item.obligation_id not in covered))
    validate_preparation(snapshot, authority, source, now=clock())
    require(clock() < deadline, "deadline_exceeded", "Source preparation exceeded its deadline")
    return snapshot


def render_preparation(snapshot):
    request_label = "Mục tiêu dữ kiện" if type(snapshot.request) is ResearchPreparationRequest else "Câu hỏi"
    lines = ["Bộ nguồn đã kiểm tra — chưa tạo báo cáo bằng mô hình",
             f"{request_label}: {snapshot.request.question}", f"Ngày giới hạn dữ liệu: {snapshot.request.as_of}",
             f"Thời điểm chuẩn bị: {snapshot.prepared_at.isoformat()}",
             "Số lần gọi mô hình: 0. Phạm vi kiểm tra chỉ gồm các ô và trích đoạn yêu cầu."]
    for item in snapshot.evidence:
        observation, ref = item.observation, item.observation.reference
        lines.extend(["", observation.text, f"Nguồn: {ref.locator}",
                      f"Ngày công bố: {ref.known_as_of}; đơn vị: {ref.unit}; phạm vi: {ref.scope}.",
                      f"Phiên bản: {ref.source_version}; SHA-256: {ref.source_hash}"])
    if type(snapshot.request) is ResearchPreparationRequest:
        from .preparation_catalog import OBJECTIVE_CATALOG
        covered = {
            item.observation.reference.obligation_id for item in snapshot.evidence
        }
        missing = set(snapshot.missing_obligations)
        requirement_ids = {item.obligation_id for item in snapshot.requirements}
        lines.extend(["", "Trạng thái theo mục tiêu:"])
        for objective_id in snapshot.request.objective_ids:
            roots = [
                f"{kind}:{entity}:{objective_id}"
                for entity in snapshot.request.entity_ids
                for kind in ("metric", "excerpt")
                if f"{kind}:{entity}:{objective_id}" in requirement_ids
            ]
            objective_coverage = sum(root in covered for root in roots)
            state = ("Đủ bằng chứng" if roots and objective_coverage == len(roots)
                     else "Có một phần bằng chứng" if objective_coverage else "Chưa có bằng chứng")
            lines.append(f"- {OBJECTIVE_CATALOG[objective_id].label}: {state}")
        if snapshot.missing_obligations:
            lines.extend(["", "Chưa có bằng chứng đạt yêu cầu:"])
            for objective_id in snapshot.request.objective_ids:
                for entity in snapshot.request.entity_ids:
                    kinds = [
                        kind for kind in ("metric", "excerpt")
                        if f"{kind}:{entity}:{objective_id}" in missing
                    ]
                    if kinds:
                        labels = [
                            "giá trị" if kind == "metric" else "trích đoạn"
                            for kind in kinds
                        ]
                        lines.append(
                            f"- {OBJECTIVE_CATALOG[objective_id].label} · {entity}: thiếu "
                            + " và ".join(labels)
                        )
        lines.extend(["", "Trạng thái theo mục tiêu và đơn vị:"])
        for objective_id in snapshot.request.objective_ids:
            for entity in snapshot.request.entity_ids:
                roots = [
                    f"{kind}:{entity}:{objective_id}"
                    for kind in ("metric", "excerpt")
                    if f"{kind}:{entity}:{objective_id}" in requirement_ids
                ]
                pair_coverage = sum(root in covered for root in roots)
                pair_state = (
                    "Đủ bằng chứng" if roots and pair_coverage == len(roots)
                    else "Có một phần bằng chứng" if pair_coverage
                    else "Chưa có bằng chứng"
                )
                lines.append(f"- {OBJECTIVE_CATALOG[objective_id].label} · {entity}: {pair_state}")
    elif snapshot.missing_obligations:
        lines.extend(["", "Chưa có bằng chứng đạt yêu cầu cho:", *snapshot.missing_obligations])
    lines.extend(["", "Đây là bộ nguồn để kiểm tra và tiếp tục xử lý; không phải kết luận nghiên cứu.",
                  "Không chứng nhận toàn bộ báo cáo, nguồn hiện tại hoặc triển vọng đầu tư."])
    return "\n".join(lines)
