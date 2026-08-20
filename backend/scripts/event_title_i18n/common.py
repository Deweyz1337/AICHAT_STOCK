from __future__ import annotations

import csv
import hashlib
import json
import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

LANGUAGES = ("en", "cn", "tw")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_title(value: str | None) -> str:
    return " ".join((value or "").strip().split())


def title_hash(value: str | None) -> str:
    normalized = normalize_title(value).casefold()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def extract_title_prefix(value: str | None) -> str:
    title = normalize_title(value)
    if "-" not in title:
        return ""
    prefix = title.split("-", 1)[0].strip()
    if not re.fullmatch(r"[A-Z0-9 .()]+", prefix):
        return ""
    return prefix


def extract_numeric_tokens(value: str | None) -> list[str]:
    text = normalize_title(value)
    ratio_tokens = [match.group(0).replace(" ", "") for match in re.finditer(r"\d+\s*:\s*\d+", text)]
    scrubbed = re.sub(r"\d+\s*:\s*\d+", " ", text)
    numeric_tokens = [match.group(0) for match in re.finditer(r"\d+(?:[.,]\d+)*(?:%)?", scrubbed)]
    return ratio_tokens + numeric_tokens


def normalize_numeric_for_compare(value: str) -> str:
    return (
        value.replace(" ", "")
        .replace(".", "")
        .replace(",", "")
        .replace("：", ":")
        .replace("％", "%")
    )


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                value = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number} is not valid JSON: {exc}") from exc
            if not isinstance(value, dict):
                raise ValueError(f"{path}:{line_number} must be a JSON object")
            rows.append(value)
    return rows


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True))
            handle.write("\n")


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def date_to_iso(value: Any) -> str:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return "" if value is None else str(value)


def int_or_none(value: Any) -> int | None:
    if value is None:
        return None
    return int(value)


def build_connection_kwargs() -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "host": os.getenv("POSTGRES_HOST", "127.0.0.1"),
        "port": int(os.getenv("POSTGRES_PORT", "15432")),
        "dbname": os.getenv("POSTGRES_DB", "openclaw"),
        "user": os.getenv("POSTGRES_USER", "claw_readonly"),
    }
    password = os.getenv("POSTGRES_PASSWORD")
    if password:
        kwargs["password"] = password
    return kwargs


def source_row_from_db(row: dict[str, Any]) -> dict[str, Any]:
    event_title = normalize_title(row.get("event_title"))
    timeline_id = int(row["timeline_id"])
    numeric_tokens = extract_numeric_tokens(event_title)
    return {
        "translation_id": f"timeline-{timeline_id}",
        "timeline_id": timeline_id,
        "action_id": int_or_none(row.get("action_id")),
        "symbol": row.get("symbol") or "",
        "event_date": date_to_iso(row.get("event_date")),
        "event_type": row.get("event_type") or "",
        "event_code": row.get("event_code") or "",
        "event_title_vi": event_title,
        "title_hash": title_hash(event_title),
        "numeric_tokens": "|".join(numeric_tokens),
        "source": row.get("source") or "",
    }
