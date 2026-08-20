from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_knowledge_local")

import django  # noqa: E402

django.setup()

from pypdf import PdfReader  # noqa: E402

from ai_knowledge.application.ingestion import parse_financial_markdown  # noqa: E402


PAGE_MARKER_RE = re.compile(r"<!-- page:\s*(\d+);[^>]+-->")
NUMBER_RE = re.compile(r"(?<!\d)\d[\d.,()\-]{2,}(?!\d)")
HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)


def parse_args():
    parser = argparse.ArgumentParser(description="Audit all versioned VN100 R2 Markdown/PDF batches.")
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--batch-plan", required=True, type=Path)
    parser.add_argument("--pdf-inventory", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--source-decisions", type=Path)
    parser.add_argument("--visual-source-decisions", type=Path, action="append")
    parser.add_argument("--sample-pages", type=int, default=5)
    return parser.parse_args()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def fold(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    return " ".join(
        re.sub(r"[^a-z0-9]+", " ", "".join(char for char in normalized if not unicodedata.combining(char))).split()
    )


def tokens(value: str) -> set[str]:
    return {token for token in fold(value).split() if len(token) >= 3}


def numbers(value: str) -> set[str]:
    return {
        re.sub(r"\D", "", match)
        for match in NUMBER_RE.findall(value)
        if len(re.sub(r"\D", "", match)) >= 3
    }


def split_pages(body: str) -> dict[int, str]:
    markers = list(PAGE_MARKER_RE.finditer(body))
    pages = {}
    for index, marker in enumerate(markers):
        stop = markers[index + 1].start() if index + 1 < len(markers) else len(body)
        pages[int(marker.group(1))] = body[marker.start() : stop]
    return pages


def classify_page(content: str) -> str:
    headings = " ".join(match.group(1) for match in HEADING_RE.finditer(content))
    value = fold(headings or content)
    if "bao cao ket qua" in value or "ket qua hoat dong kinh doanh" in value or "bao cao thu nhap" in value:
        return "income_statement"
    if "bao cao tinh hinh tai chinh" in value or "bang can doi" in value:
        return "balance_sheet"
    if "bao cao luu chuyen tien" in value or "luu chuyen tien te" in value:
        return "cash_flow"
    if "thuyet minh bao cao tai chinh" in value or "ban thuyet minh" in value:
        return "financial_notes"
    return "other"


def choose_sample_pages(pages: dict[int, str], limit: int) -> list[int]:
    chosen = [1] if 1 in pages else []
    for category in ("balance_sheet", "income_statement", "cash_flow", "financial_notes"):
        match = next((page for page, content in pages.items() if classify_page(content) == category), None)
        if match is not None and match not in chosen:
            chosen.append(match)
    if len(chosen) < limit:
        for page in (min(pages), max(pages)) if pages else ():
            if page not in chosen:
                chosen.append(page)
    return chosen[:limit]


def candidate_source_names(source_file: str) -> list[str]:
    return [Path(value.strip()).name for value in re.split(r"\s+\+\s+", source_file) if value.strip()]


def build_pdf_index(inventory_path: Path) -> dict[str, list[Path]]:
    by_name: dict[str, list[Path]] = defaultdict(list)
    for raw in inventory_path.read_text(encoding="utf-8-sig").splitlines():
        if raw.strip():
            path = Path(raw.strip())
            if path.is_file():
                by_name[path.name.casefold()].append(path)
    return by_name


def select_pdf(paths: list[Path]) -> tuple[Path | None, list[str], bool]:
    if not paths:
        return None, [], False
    hashes = {sha256_file(path) for path in paths}
    if len(hashes) != 1:
        return None, sorted(hashes), True
    selected = sorted(paths, key=lambda path: ("_jobs" in str(path).casefold(), len(str(path)), str(path)))[0]
    return selected, sorted(hashes), False


def composite_source_hash(component_hashes: list[str]) -> str:
    """Return an order-sensitive identity for a declared multi-PDF source."""
    payload = "ai-knowledge-composite-pdf/v1\n" + "\n".join(component_hashes)
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


def page_comparison(md_text: str, pdf_text: str) -> dict:
    md_tokens = tokens(md_text)
    pdf_tokens = tokens(pdf_text)
    md_numbers = numbers(md_text)
    pdf_numbers = numbers(pdf_text)
    token_recall = len(md_tokens & pdf_tokens) / len(md_tokens) if md_tokens else 0.0
    numeric_recall = len(md_numbers & pdf_numbers) / len(md_numbers) if md_numbers else None
    text_available = len(pdf_tokens) >= 8
    passed = text_available and (token_recall >= 0.28 or (numeric_recall is not None and numeric_recall >= 0.5))
    return {
        "pdf_text_available": text_available,
        "md_token_count": len(md_tokens),
        "pdf_token_count": len(pdf_tokens),
        "token_recall": round(token_recall, 6),
        "md_number_count": len(md_numbers),
        "pdf_number_count": len(pdf_numbers),
        "numeric_recall": round(numeric_recall, 6) if numeric_recall is not None else None,
        "passed": passed,
    }


def suggested_missing_sources(ticker: str, period_end: str, pdf_index: dict[str, list[Path]]) -> list[str]:
    year = period_end[:4]
    matches = []
    for paths in pdf_index.values():
        for path in paths[:1]:
            name = path.name.casefold()
            if ticker.casefold() in name and year in name:
                matches.append(path.name)
    return sorted(set(matches))[:10]


def first_heading(content: str) -> str | None:
    for match in HEADING_RE.finditer(content):
        heading = re.sub(r"[*_`]", "", match.group(1)).strip()
        if len(heading) >= 8:
            return heading[:240]
    for line in content.splitlines():
        if line.startswith("|"):
            cells = [re.sub(r"[*_`]", "", cell).strip() for cell in line.strip("|").split("|")]
            label = next((cell for cell in cells if len(cell) >= 8 and not set(cell) <= {"-", ":"}), None)
            if label:
                return label[:240]
    return None


def main() -> int:
    args = parse_args()
    root = args.corpus_root.resolve()
    batches = json.loads(args.batch_plan.resolve().read_text(encoding="utf-8"))
    pdf_index = build_pdf_index(args.pdf_inventory.resolve())
    evidence_path = root / "manifest" / "fixture_source_evidence.jsonl"
    prior_evidence = {}
    if evidence_path.is_file():
        for raw in evidence_path.read_text(encoding="utf-8").splitlines():
            if raw.strip():
                row = json.loads(raw)
                if row.get("output_file"):
                    prior_evidence[row["output_file"]] = row
    source_decisions = {}
    if args.source_decisions:
        decision_payload = json.loads(args.source_decisions.resolve().read_text(encoding="utf-8"))
        source_decisions = {
            (row["output_file"], row["source_pdf_sha256"]): row
            for row in decision_payload.get("decisions", [])
        }
    visual_source_decisions = {}
    for visual_decision_path in args.visual_source_decisions or []:
        visual_payload = json.loads(visual_decision_path.resolve().read_text(encoding="utf-8"))
        if visual_payload.get("corpus_id") != batches.get("corpus_id"):
            raise ValueError("Visual source decisions do not belong to the current corpus_id")
        for row in visual_payload.get("decisions", []):
            row = dict(row)
            row.setdefault("verification_scope", visual_payload.get("verification_scope"))
            key = (row["output_file"], row["source_pdf_sha256"])
            if key in visual_source_decisions:
                raise ValueError(f"Duplicate visual source decision: {key}")
            visual_source_decisions[key] = row
    args.output_dir.mkdir(parents=True, exist_ok=True)

    tax_codes: dict[str, set[str]] = defaultdict(set)
    parsed_cache = {}
    for batch in batches["batches"]:
        for document in batch["documents"]:
            source = root / document["output_file"]
            parsed = parse_financial_markdown(source.read_bytes(), source.name)
            parsed_cache[source.name] = parsed
            tax_code = str(parsed.metadata.get("tax_code") or "").strip()
            if tax_code:
                tax_codes[str(parsed.metadata["ticker"])].add(tax_code)
    inconsistent_tax = {ticker: sorted(values) for ticker, values in tax_codes.items() if len(values) > 1}

    aggregate_batches = []
    aggregate_documents = []
    visual_samples = []
    for batch in batches["batches"]:
        document_results = []
        judgments = []
        batch_visual = None
        for document in batch["documents"]:
            source = root / document["output_file"]
            parsed = parsed_cache[source.name]
            pages = split_pages(parsed.body)
            page_categories = {page: classify_page(content) for page, content in pages.items()}
            body_folded = fold(parsed.body)
            structure = {
                "balance_sheet": any(term in body_folded for term in ("bao cao tinh hinh tai chinh", "bang can doi")),
                "income_statement": any(term in body_folded for term in ("bao cao ket qua", "ket qua hoat dong kinh doanh", "bao cao thu nhap")),
                "cash_flow": "luu chuyen tien" in body_folded,
                "financial_notes": "thuyet minh" in body_folded,
                "table_line_count": sum(
                    1 for content in pages.values() for line in content.splitlines() if line.strip().startswith("|")
                ),
            }
            structure["passed"] = all(structure[key] for key in ("balance_sheet", "income_statement", "cash_flow", "financial_notes"))
            source_names = candidate_source_names(str(parsed.metadata["source_file"]))
            matched_paths = []
            selected_pdfs = []
            component_hashes = []
            ambiguous = False
            for name in source_names:
                component_paths = list(dict.fromkeys(pdf_index.get(name.casefold(), [])))
                matched_paths.extend(component_paths)
                selected_component, hashes, component_ambiguous = select_pdf(component_paths)
                ambiguous = ambiguous or component_ambiguous
                if selected_component is not None:
                    selected_pdfs.append(selected_component)
                    component_hashes.append(hashes[0])
            complete_composite = len(selected_pdfs) == len(source_names) and not ambiguous
            selected_pdf = selected_pdfs[0] if complete_composite and len(selected_pdfs) == 1 else None
            source_hash = (
                component_hashes[0]
                if complete_composite and len(component_hashes) == 1
                else composite_source_hash(component_hashes)
                if complete_composite
                else None
            )
            source_check = {
                "declared_source_file": parsed.metadata["source_file"],
                "candidate_source_names": source_names,
                "match_count": len(matched_paths),
                "duplicate_content_identical": len(source_names) == 1 and len(matched_paths) > 1 and not ambiguous,
                "ambiguous_different_content": ambiguous,
                "source_mode": "composite" if len(source_names) > 1 else "single",
                "selected_pdf": str(selected_pdf) if selected_pdf else None,
                "selected_pdfs": [str(path) for path in selected_pdfs] if complete_composite else [],
                "component_pdf_sha256": component_hashes if complete_composite else [],
                "pdf_sha256": source_hash,
                "pdf_page_count": None,
                "page_count_match": False,
                "sample_pages": [],
                "sample_pass_count": 0,
                "sample_failure_count": 0,
                "extraction_mode": None,
                "status": "source_missing" if not complete_composite else "review_required",
            }
            if complete_composite:
                try:
                    readers = [PdfReader(str(path)) for path in selected_pdfs]
                    pdf_pages = [page for reader in readers for page in reader.pages]
                    source_check["component_page_counts"] = [len(reader.pages) for reader in readers]
                    source_check["pdf_page_count"] = len(pdf_pages)
                    source_check["page_count_match"] = len(pdf_pages) == int(parsed.metadata["page_count"])
                    for page_number in choose_sample_pages(pages, args.sample_pages):
                        extraction_error = None
                        try:
                            pdf_text = (
                                pdf_pages[page_number - 1].extract_text() or ""
                                if page_number <= len(pdf_pages)
                                else ""
                            )
                        except Exception as exc:
                            pdf_text = ""
                            extraction_error = f"{type(exc).__name__}: {str(exc)[:300]}"
                        comparison = page_comparison(pages[page_number], pdf_text)
                        comparison.update({"page": page_number, "category": page_categories[page_number]})
                        if extraction_error:
                            comparison["extraction_error"] = extraction_error
                        source_check["sample_pages"].append(comparison)
                    source_check["sample_pass_count"] = sum(row["passed"] for row in source_check["sample_pages"])
                    source_check["sample_failure_count"] = sum(not row["passed"] for row in source_check["sample_pages"])
                    text_samples = [row for row in source_check["sample_pages"] if row["pdf_text_available"]]
                    core_samples = [row for row in text_samples if row["category"] != "other"]
                    source_check["extraction_mode"] = "text" if text_samples else "image_only"
                    evidence = prior_evidence.get(source.name)
                    evidence_valid = bool(
                        evidence
                        and evidence.get("status") == "verified"
                        and evidence.get("source_sha256") == source_check["pdf_sha256"]
                        and evidence.get("source_page_count") == source_check["pdf_page_count"]
                    )
                    source_check["prior_source_evidence"] = (
                        {
                            "fixture_id": evidence.get("fixture_id"),
                            "verified_pages": evidence.get("verified_pages"),
                            "verification_scope": evidence.get("verification_scope"),
                        }
                        if evidence_valid
                        else None
                    )
                    if evidence_valid:
                        source_check["status"] = "prior_sampled_source_verified"
                    elif not source_check["page_count_match"]:
                        source_check["status"] = "page_count_mismatch"
                    elif not text_samples:
                        source_check["status"] = "image_pdf_visual_review_required"
                    elif core_samples and all(row["passed"] for row in core_samples):
                        source_check["status"] = "sampled_source_match"
                    else:
                        source_check["status"] = "source_review_required"

                    visual_decision = visual_source_decisions.get(
                        (source.name, source_check.get("pdf_sha256"))
                    )
                    visual_decision_valid = bool(
                        visual_decision
                        and visual_decision.get("decision") == "verified"
                        and visual_decision.get("source_page_count") == source_check["pdf_page_count"]
                        and visual_decision.get("reviewed_pages")
                    )
                    if visual_decision_valid:
                        reviewed_pages = [int(page) for page in visual_decision["reviewed_pages"]]
                        if any(page < 1 or page > source_check["pdf_page_count"] for page in reviewed_pages):
                            raise ValueError(
                                f"Visual decision page is outside the immutable PDF for {source.name}"
                            )
                        source_check["status"] = "prior_sampled_source_verified"
                        source_check["prior_source_evidence"] = {
                            "fixture_id": visual_decision.get("review_id"),
                            "verified_pages": reviewed_pages,
                            "verification_scope": visual_decision.get("verification_scope"),
                        }
                        source_check["manual_visual_decision"] = visual_decision
                except Exception as exc:
                    source_check["status"] = "pdf_read_failed"
                    source_check["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
            else:
                source_check["suggested_local_candidates"] = suggested_missing_sources(
                    str(parsed.metadata["ticker"]), str(parsed.metadata["period_end"]), pdf_index
                )
            source_decision = source_decisions.get((source.name, source_check.get("pdf_sha256")))
            if source_decision:
                source_check["status"] = source_decision["decision"]
                source_check["manual_source_decision"] = source_decision

            ticker = str(parsed.metadata["ticker"])
            entity_warnings = []
            if ticker in inconsistent_tax:
                entity_warnings.append(
                    {"code": "inconsistent_tax_code", "values": inconsistent_tax[ticker], "graph_blocking": True}
                )
            if not parsed.metadata.get("tax_code"):
                entity_warnings.append({"code": "missing_tax_code", "graph_blocking": True})
            if str(parsed.metadata.get("tax_code") or "") == "0123456789":
                entity_warnings.append({"code": "placeholder_tax_code", "graph_blocking": True})
            source_ready = source_check["status"] in {"sampled_source_match", "prior_sampled_source_verified"}
            retrieval_judgment_ready = source_ready and structure["passed"]
            result = {
                "output_file": source.name,
                "document_version_id": document["document_version_id"],
                "ticker": ticker,
                "period_end": str(parsed.metadata["period_end"]),
                "report_type": parsed.metadata["report_type"],
                "consolidated": parsed.metadata["consolidated"],
                "page_count": parsed.metadata["page_count"],
                "mechanical_status": "passed",
                "structure": structure,
                "source_check": source_check,
                "entity_warnings": entity_warnings,
                "retrieval_judgment_ready": retrieval_judgment_ready,
                "retrieval_acceptance": "pending",
                "answer_acceptance": "pending",
            }
            document_results.append(result)
            aggregate_documents.append({"batch_id": batch["batch_id"], **result})

            if retrieval_judgment_ready:
                if source_check["status"] == "prior_sampled_source_verified":
                    evidence_pages = set(source_check["prior_source_evidence"]["verified_pages"])
                else:
                    evidence_pages = {
                        row["page"] for row in source_check["sample_pages"] if row["passed"]
                    }
                preferred = []
                for category in (
                    "income_statement",
                    "financial_notes",
                    "balance_sheet",
                    "cash_flow",
                    "other",
                ):
                    page = next(
                        (
                            number
                            for number, value in page_categories.items()
                            if value == category and number in evidence_pages and first_heading(pages[number])
                        ),
                        None,
                    )
                    if page is not None and page not in preferred:
                        preferred.append(page)
                for index, page in enumerate(preferred[:2], 1):
                    heading = first_heading(pages[page])
                    if not heading:
                        continue
                    version_key = document["document_version_id"].removeprefix("sha256:")[:12]
                    judgments.append(
                        {
                            "query_id": (
                                f"{batch['batch_id']}-{ticker.lower()}-"
                                f"{str(parsed.metadata['period_end'])}-{version_key}-{index}"
                            ),
                            "review_status": "candidate_review_required",
                            "query_type": "source_backed_exact_heading",
                            "query": f"{ticker} {parsed.metadata['period_end']}: {heading}",
                            "filters": {
                                "tenant_key": "public",
                                "corpus_id": batches["corpus_id"],
                                "ticker": ticker,
                                "period_end": str(parsed.metadata["period_end"]),
                                "report_type": parsed.metadata["report_type"],
                                "consolidated": parsed.metadata["consolidated"],
                            },
                            "relevant_document_version_id": document["document_version_id"],
                            "relevant_pages": [page],
                            "source_pdf_sha256": source_check["pdf_sha256"],
                            "basis": (
                                "Exact heading from a Markdown page covered by immutable-hash prior visual source evidence; human query review still required."
                                if source_check["status"] == "prior_sampled_source_verified"
                                else "Exact heading from a Markdown page that passed sampled PDF text/numeric comparison; human query review still required."
                            ),
                        }
                    )
            if batch_visual is None and selected_pdf:
                evidence_pages = (source_check.get("prior_source_evidence") or {}).get("verified_pages") or []
                chosen_pages = list(dict.fromkeys(evidence_pages + [row["page"] for row in source_check["sample_pages"]]))[:3]
                batch_visual = {
                    "batch_id": batch["batch_id"],
                    "output_file": source.name,
                    "pdf": str(selected_pdf),
                    "pages": chosen_pages,
                }

        summary = {
            "document_count": len(document_results),
            "mechanical_pass_count": sum(row["mechanical_status"] == "passed" for row in document_results),
            "structure_pass_count": sum(row["structure"]["passed"] for row in document_results),
            "source_sample_pass_count": sum(row["source_check"]["status"] in {"sampled_source_match", "prior_sampled_source_verified"} for row in document_results),
            "source_missing_count": sum(row["source_check"]["status"] == "source_missing" for row in document_results),
            "source_review_required_count": sum(row["source_check"]["status"] not in {"sampled_source_match", "prior_sampled_source_verified", "source_missing"} for row in document_results),
            "graph_entity_warning_document_count": sum(bool(row["entity_warnings"]) for row in document_results),
            "judgment_candidate_count": len(judgments),
        }
        summary["batch_acceptance_status"] = (
            "source_and_retrieval_review_required"
            if summary["source_sample_pass_count"] != summary["document_count"]
            or summary["structure_pass_count"] != summary["document_count"]
            else "human_judgment_review_required"
        )
        audit_payload = {
            "schema": "ai-knowledge-corpus-batch-audit/v1",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "batch_id": batch["batch_id"],
            "corpus_id": batches["corpus_id"],
            "corpus_fingerprint": batches["corpus_fingerprint"],
            "summary": summary,
            "documents": document_results,
        }
        judgment_payload = {
            "schema": "ai-knowledge-retrieval-judgment-candidates/v1",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "batch_id": batch["batch_id"],
            "corpus_id": batches["corpus_id"],
            "status": "candidate_review_required",
            "judgments": judgments,
        }
        (args.output_dir / f"{batch['batch_id']}_audit.json").write_text(
            json.dumps(audit_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (args.output_dir / f"{batch['batch_id']}_retrieval_judgment_candidates.json").write_text(
            json.dumps(judgment_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        aggregate_batches.append({"batch_id": batch["batch_id"], **summary})
        if batch_visual:
            visual_samples.append(batch_visual)
        print(json.dumps({"batch_id": batch["batch_id"], **summary}, ensure_ascii=False))

    aggregate = {
        "schema": "ai-knowledge-corpus-all-batch-audit/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "corpus_id": batches["corpus_id"],
        "corpus_fingerprint": batches["corpus_fingerprint"],
        "summary": {
            "batch_count": len(aggregate_batches),
            "document_count": len(aggregate_documents),
            "mechanical_pass_count": sum(row["mechanical_status"] == "passed" for row in aggregate_documents),
            "structure_pass_count": sum(row["structure"]["passed"] for row in aggregate_documents),
            "source_sample_pass_count": sum(row["source_check"]["status"] in {"sampled_source_match", "prior_sampled_source_verified"} for row in aggregate_documents),
            "source_missing_count": sum(row["source_check"]["status"] == "source_missing" for row in aggregate_documents),
            "source_review_required_count": sum(row["source_check"]["status"] not in {"sampled_source_match", "prior_sampled_source_verified", "source_missing"} for row in aggregate_documents),
            # Source-ready batches still require explicit human judgment review.
            # Audit generation must never promote them to accepted implicitly.
            "batch_acceptance_pass_count": 0,
            "retrieval_acceptance_promoted_count": 0,
            "answer_acceptance_promoted_count": 0,
        },
        "inconsistent_tax_codes": inconsistent_tax,
        "batches": aggregate_batches,
        "visual_samples": visual_samples,
    }
    (args.output_dir / "all_batches_audit_summary.json").write_text(
        json.dumps(aggregate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(aggregate["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
