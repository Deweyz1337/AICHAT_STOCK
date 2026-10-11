"""Read-only R1/R2 adapters with pinned source policy and typed-cell binding."""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import json
import re
import unicodedata
from pathlib import Path

from ..domain.research_evidence import CandidateObservation, ResearchEvidenceReference, ResearchSourceGrant, digest, require
from ..domain.research_preparation_request import PREPARATION_OBJECTIVE_ORDER


def fold(text):
    text = str(text).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", text).casefold() if unicodedata.category(c) != "Mn")


@dataclass(frozen=True)
class ResearchSourcePolicy:
    corpus_id: str
    approved_versions: tuple[tuple[str, str], ...]
    principal_ids: tuple[str, ...]
    version: str = "r4-internal-source-policy/v1"
    external_processing: bool = False

    def __post_init__(self):
        require(bool(self.corpus_id) and bool(self.approved_versions) and bool(self.principal_ids)
                and type(self.external_processing) is bool, "source_forbidden", "Missing explicit source policy")
        require(len(dict(self.approved_versions)) == len(self.approved_versions)
                and all(re.fullmatch(r"[0-9a-f]{64}", value) for _, value in self.approved_versions),
                "source_forbidden", "Invalid pinned source policy")

    def admits(self, row, authority):
        metadata = row["source_metadata"]
        return (authority.allowed and authority.principal_id in self.principal_ids
                and authority.tenant_id == f"user:{authority.principal_id}"
                and row["tenant_key"] == "public" and row["corpus_id"] == self.corpus_id
                and dict(self.approved_versions).get(row["version_id"]) == row["source_sha256"]
                and row["is_active"] is True and row["lifecycle"] == "published"
                and all(row[key] == "accepted" for key in ("mechanical_acceptance", "retrieval_acceptance", "answer_acceptance"))
                and metadata.get("rights_status") not in {"internal-restricted", "revoked", "forbidden"}
                and metadata.get("revoked") is not True)


class ReadOnlyResearchWarehouse:
    def __init__(self, connection_config, *, connect=None):
        require(connection_config.get("host") in {"127.0.0.1", "localhost", "::1"},
                "source_forbidden", "This local profile only reads a loopback warehouse")
        self.config = dict(connection_config)
        self.config.update(connect_timeout=5, options="-c default_transaction_read_only=on -c statement_timeout=5000")
        self.connect = connect

    @contextmanager
    def connection(self):
        import psycopg
        from psycopg.rows import dict_row
        try:
            with (self.connect or psycopg.connect)(**self.config, row_factory=dict_row) as connection:
                require(connection.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"] == "on",
                        "source_forbidden", "Read-only source connection is required")
                yield connection
        except psycopg.Error:
            from ..domain.research_contracts import ResearchContractError
            raise ResearchContractError("dependency_error", "Read-only warehouse is unavailable") from None

    def rows(self, *, entity, metric, period_end, corpus_id):
        with self.connection() as connection:
            rows = connection.execute("""
                SELECT f.id AS projection_id, f.metric_key, f.value, f.unit, f.period_end AS fact_period,
                       f.consolidated AS fact_consolidated, f.source_sha256 AS projection_sha256,
                       f.cell_id, f.chunk_id, f.column_label, f.row_label, f.table_id,
                       c.content, c.content_sha256, c.metadata AS chunk_metadata, c.page_start, c.page_end,
                       c.searchable, p.content AS parent_content, p.content_sha256 AS parent_content_sha256,
                       d.id::text AS document_id, d.ticker, d.period_end AS document_period,
                       d.report_type, d.consolidated, d.tenant_key, d.corpus_id,
                       v.version_id, v.source_sha256, v.source_uri, v.source_metadata,
                       v.lifecycle, v.is_active, v.mechanical_acceptance, v.retrieval_acceptance, v.answer_acceptance
                FROM ai_chat_local_structured_financial_facts f
                JOIN ai_knowledge_document_versions v ON v.version_id=f.document_version_id
                JOIN ai_knowledge_documents d ON d.id=v.document_id
                JOIN ai_knowledge_chunks c ON c.chunk_id=f.chunk_id AND c.version_id=v.id
                LEFT JOIN ai_knowledge_chunks p ON p.chunk_id=c.metadata->>'parent_page_chunk_id' AND p.version_id=v.id
                WHERE f.tenant_key='public' AND f.corpus_id=%s AND d.corpus_id=f.corpus_id
                  AND f.ticker=%s AND d.ticker=f.ticker AND f.metric_key=%s AND f.period_end=%s
                  AND v.is_active AND v.lifecycle='published'
                ORDER BY v.version_id, f.cell_id LIMIT 33
                """, (corpus_id, entity, metric, period_end)).fetchall()
        root = Path(__file__).resolve().parents[3]
        documents = {}
        for row in rows:
            uri = row["source_uri"]
            if uri not in documents:
                try:
                    path = Path(uri)
                    if path.is_absolute() and path.resolve().is_relative_to(root) and path.suffix.lower() == ".md" and path.is_file() and path.stat().st_size <= 10485760:
                        data = path.read_bytes()
                        documents[uri] = (hashlib.sha256(data).hexdigest(), data.decode("utf-8").replace("\r\n", "\n"))
                    else:
                        documents[uri] = (None, "")
                except (OSError, UnicodeError):
                    documents[uri] = (None, "")
            source_hash, text = documents[uri]
            page = row.get("parent_content") or row["content"]
            row["source_document_verified"] = source_hash == row["source_sha256"] and page in text
        return tuple(rows)


def source_table_and_line(row, cell):
    """Support both note-table chunks and canonical statement page chunks."""
    raw = row["chunk_metadata"].get("table_contract", {}).get("raw_markdown")
    if type(raw) is str and raw:
        source_text = row.get("parent_content") or row["content"]
        source_hash = row.get("parent_content_sha256") or row["content_sha256"]
        require(raw in source_text and hashlib.sha256(source_text.encode()).hexdigest() == source_hash,
                "source_changed", "Note table does not bind to the source page")
        lines = raw.splitlines()
        index = cell.get("row_index")
        require(type(index) is int and 0 <= index < len(lines), "evidence_mismatch", "Missing note-table row coordinate")
        return raw, lines[index]
    lines = row["content"].splitlines()
    line_number = cell.get("source_line")
    require(type(line_number) is int and 1 <= line_number <= len(lines)
            and lines[line_number - 1].strip().startswith("|"),
            "evidence_mismatch", "Missing statement-page row coordinate")
    begin = end = line_number - 1
    while begin > 0 and lines[begin - 1].strip().startswith("|"):
        begin -= 1
    while end + 1 < len(lines) and lines[end + 1].strip().startswith("|"):
        end += 1
    return "\n".join(lines[begin:end + 1]), lines[line_number - 1]


def bind_cell(row, requirement):
    """A projection is an index; prove its value and axes against the R2 cell."""
    require(row["fact_period"] == requirement.period_end == row["document_period"]
            and row["ticker"] == requirement.entity_id
            and row["consolidated"] == row["fact_consolidated"] == (requirement.scope == "consolidated")
            and row["unit"] == requirement.unit and row["projection_sha256"] == row["source_sha256"]
            and row["searchable"] is True, "evidence_mismatch", "Projection/source coordinates differ")
    require(hashlib.sha256(row["content"].encode()).hexdigest() == row["content_sha256"],
            "source_changed", "Source chunk hash mismatch")
    require(row.get("source_document_verified") is True, "source_changed", "Immutable original document hash/page binding required")
    contract = row["chunk_metadata"].get("typed_table_contract_v2", {})
    cells = [cell for cell in contract.get("cells", ()) if cell.get("cell_id") == row["cell_id"]]
    require(len(cells) == 1 and contract.get("table_id") == row["table_id"],
            "evidence_mismatch", "Typed source cell is missing or ambiguous")
    cell = cells[0]
    source_table, source_line = source_table_and_line(row, cell)
    column_index = cell.get("column_index")
    require(type(column_index) is int, "evidence_mismatch", "Raw column coordinate is missing")
    fields = [part.strip().replace("**", "") for part in source_line.strip().strip("|").split("|")]
    raw_value = str(cell.get("raw_value") or "").strip().replace("**", "")
    require(0 <= column_index < len(fields) and fields[column_index] == raw_value
            and re.fullmatch(r"\(?-?\d+(?:\.\d{3})*(?:,\d+)?\)?", raw_value) is not None,
            "evidence_mismatch", "Raw cell does not bind to the source table")
    numeric = raw_value.replace(".", "").replace(",", ".")
    if numeric.startswith("(") and numeric.endswith(")"):
        numeric = "-" + numeric[1:-1]
    require(Decimal(numeric) == row["value"], "evidence_mismatch", "Coordinated numeric metadata changes cannot replace the raw source cell")
    metric_terms = {"dividends_paid": ("co tuc", "da tra"), "repayments_of_borrowings": ("tra no", "goc"),
                    "margin_lending": ("cho vay", "ky quy"), "net_revenue": ("doanh thu", "thuan"),
                    "total_assets": ("tong", "tai san")}
    row_text = fold(" ".join(cell.get("row_path", ())))
    require(row["metric_key"] in metric_terms and all(term in row_text for term in metric_terms[row["metric_key"]]),
            "evidence_mismatch", "Metric does not bind to the source row meaning")
    require(cell.get("role") == "data" and cell.get("status") == "numeric"
            and cell.get("unit") == requirement.unit and cell.get("period") == requirement.period_end.isoformat()
            and Decimal(str(cell.get("normalized_value"))) == row["value"],
            "evidence_mismatch", "Typed source value does not bind to projection")
    column = fold(" / ".join(cell.get("column_path", ())))
    require(not any(term in column for term in ("nam truoc", "dau nam", "opening", "previous", "fair value", "gia tri hop ly")),
            "evidence_mismatch", "Previous period or different measure cannot answer this request")
    if requirement.period_kind == "instant":
        require(cell.get("position") == "closing", "evidence_mismatch", "Closing coordinate required")
    else:
        require(requirement.period_kind == "year" and "annual" in row["report_type"]
                and ("nam nay" in column or str(requirement.period_end.year) in column)
                and not any(term in column for term in ("quy", "luy ke", "quarter")),
                "evidence_mismatch", "Annual current-period basis is unproved")
    if row["metric_key"] == "margin_lending":
        require(cell.get("measure") == "carrying_amount" and cell.get("position") == "closing"
                and contract.get("table_family") == "loans_and_credit_quality"
                and "ky quy" in fold(" ".join(cell.get("row_path", ()))),
                "evidence_mismatch", "Margin carrying-amount coordinate required")
    published = row["source_metadata"].get("official_published_at")
    require(type(published) is str and len(published) == 10, "source_time_unverified", "Official publication day is required")
    try:
        known = date.fromisoformat(published)
    except ValueError as exc:
        from ..domain.research_contracts import ResearchContractError
        raise ResearchContractError("source_time_unverified", "Invalid publication day") from exc
    return cell, known


class GovernedResearchSourceAdapter:
    """Evidence port and authority port; every grant re-reads the source."""
    fixture = False

    def __init__(self, warehouse, policy, *, policy_loader=None):
        self.warehouse, self.policy = warehouse, policy
        self.policy_loader = policy_loader

    def _eligible(self, requirement, authority):
        if self.policy_loader is not None:
            require(self.policy_loader() == self.policy, "source_changed", "Source policy changed during execution")
        obligation_id = requirement.obligation_id
        kind = obligation_id.partition(":")[0]
        require(kind in {"metric", "excerpt"},
                "unsupported_scope", "Unknown source requirement kind")
        prefix = f"{kind}:{requirement.entity_id}:"
        require(obligation_id.startswith(prefix),
                "unsupported_scope", "Source requirement entity does not match its root")
        metric = obligation_id[len(prefix):]
        require(metric in PREPARATION_OBJECTIVE_ORDER,
                "unsupported_scope", "Unknown source objective")
        rows = self.warehouse.rows(entity=requirement.entity_id, metric=metric,
                                   period_end=requirement.period_end, corpus_id=self.policy.corpus_id)
        require(len(rows) <= 32, "ambiguous_evidence", "Source result exceeded bounds")
        selected = []
        from ..domain.research_contracts import ResearchContractError
        for row in rows:
            if not self.policy.admits(row, authority):
                continue
            try:
                cell, known = bind_cell(row, requirement)
            except (ResearchContractError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError):
                continue
            selected.append((row, cell, known))
        # Conflicting cells remain a gap; do not choose one by recency or order.
        if len({(row["value"], row["unit"], known) for row, _, known in selected}) > 1:
            return ()
        return tuple(selected[:1])

    def validate_access(self, requirements, *, authority, source_authority, now):
        if self.policy_loader is not None:
            require(self.policy_loader() == self.policy, "source_changed", "Source policy changed before I/O")
        require(authority.allowed and authority.principal_id in self.policy.principal_ids,
                "source_forbidden", "Owner has no source grant")

    def retrieve(self, requirement, *, request, authority):
        result = []
        for row, cell, known in self._eligible(requirement, authority):
            if known > request.as_of:
                continue
            requirement_kind = requirement.obligation_id.partition(":")[0]
            excerpt = requirement_kind == "excerpt"
            # Explicit note coordinates stay document evidence, even if an R1
            # projection supplied the candidate cell pointer.
            kind = "document" if excerpt or row["metric_key"] == "margin_lending" else "structured"
            cell_identity = f"{row['cell_id']}:{'excerpt' if excerpt else 'value'}"
            evidence_id = "r4-" + digest({"root": requirement.obligation_id, "cell": cell_identity})[:32]
            locator = f"cell={row['cell_id']}|chunk={row['chunk_id']}|page={row['page_start']}|source={row['source_uri']}"
            reference = ResearchEvidenceReference(evidence_id, requirement.obligation_id, requirement.entity_id,
                kind, row["document_id"], row["version_id"], row["source_sha256"], locator,
                requirement.period_start, requirement.period_end, requirement.period_kind, known,
                requirement.scope, requirement.unit, "exact")
            if excerpt:
                raw, _ = source_table_and_line(row, cell)
                require(type(raw) is str and raw and len(raw) <= 6000,
                        "evidence_mismatch", "Source table excerpt exceeds bounds")
                text = f"Trích đoạn nguồn {requirement.entity_id}, trang {row['page_start']}:\n{raw}"
                value = None
            else:
                axes = " / ".join(cell["column_path"])
                text = (f"{requirement.entity_id}: {row['row_label']} — {row['value']} {row['unit']}; "
                        f"cột {axes}; kỳ {requirement.period_end}; phạm vi {requirement.scope}.")
                value = row["value"]
            result.append(CandidateObservation(reference, text, value))
        return tuple(result)

    def current_grant(self, reference, *, authority, now):
        from ..domain.research_evidence import ResearchEvidenceRequirement
        requirement = ResearchEvidenceRequirement(reference.obligation_id, reference.entity_id, reference.period_start,
            reference.period_end, reference.period_kind, reference.scope, reference.unit)
        candidates = self._eligible(requirement, authority)
        selected = [(row, cell, known) for row, cell, known in candidates
                    if row["document_id"] == reference.source_id and row["version_id"] == reference.source_version
                    and row["source_sha256"] == reference.source_hash
                    and f"cell={row['cell_id']}|chunk={row['chunk_id']}|page={row['page_start']}|source={row['source_uri']}" == reference.locator
                    and known == reference.known_as_of]
        require(len(selected) == 1, "source_forbidden", "Source is no longer admitted")
        row, cell, _ = selected[0]
        epoch = int(digest({"policy": self.policy.__dict__, "metadata": row["source_metadata"],
                            "chunk_metadata": row["chunk_metadata"], "content": row["content_sha256"],
                            "parent_content_hash": row.get("parent_content_sha256"),
                            "cell": cell, "value": str(row["value"])})[:15], 16)
        return ResearchSourceGrant(authority.tenant_id, authority.principal_id, reference.source_id,
            reference.source_version, reference.source_hash, authority.authorization_epoch, authority.policy_epoch,
            epoch, now + timedelta(hours=24), True, False, True, True, True, True, True, False)
