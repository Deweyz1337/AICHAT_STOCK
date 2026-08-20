from __future__ import annotations

import argparse
import json
import math
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render a bounded R2 source-PDF visual review pack.")
    parser.add_argument("--audit", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--pdftoppm", required=True, type=Path)
    parser.add_argument("--dpi", type=int, default=110)
    parser.add_argument("--max-documents", type=int)
    parser.add_argument(
        "--source-status",
        action="append",
        dest="source_statuses",
        help=(
            "Source status to include; repeat for multiple statuses. "
            "Defaults to image_pdf_visual_review_required for backward compatibility."
        ),
    )
    return parser.parse_args()


def render_page(pdftoppm: Path, pdf: Path, page: int, output_prefix: Path, dpi: int) -> Path:
    subprocess.run(
        [
            str(pdftoppm),
            "-f",
            str(page),
            "-l",
            str(page),
            "-r",
            str(dpi),
            "-png",
            "-singlefile",
            str(pdf),
            str(output_prefix),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return output_prefix.with_suffix(".png")


def make_contact_sheet(images: list[tuple[Path, str]], output: Path) -> None:
    columns = 2
    cell_width = 900
    cell_height = 1300
    label_height = 34
    rows = math.ceil(len(images) / columns)
    canvas = Image.new("RGB", (columns * cell_width, rows * (cell_height + label_height)), "white")
    draw = ImageDraw.Draw(canvas)
    for index, (path, label) in enumerate(images):
        image = Image.open(path).convert("RGB")
        image.thumbnail((cell_width - 20, cell_height - 20))
        column = index % columns
        row = index // columns
        x = column * cell_width + (cell_width - image.width) // 2
        y = row * (cell_height + label_height) + label_height + (cell_height - image.height) // 2
        draw.text((column * cell_width + 10, row * (cell_height + label_height) + 8), label, fill="black")
        canvas.paste(image, (x, y))
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output, optimize=True)


def main() -> int:
    args = parse_args()
    audit = json.loads(args.audit.resolve().read_text(encoding="utf-8"))
    pdftoppm = args.pdftoppm.resolve()
    if not pdftoppm.is_file():
        raise SystemExit(f"pdftoppm not found: {pdftoppm}")
    output_dir = args.output_dir.resolve() / audit["batch_id"]
    output_dir.mkdir(parents=True, exist_ok=True)
    source_statuses = set(args.source_statuses or ["image_pdf_visual_review_required"])
    documents = [
        document
        for document in audit["documents"]
        if document.get("source_check", {}).get("status") in source_statuses
    ]
    if args.max_documents is not None:
        documents = documents[: args.max_documents]

    review_rows = []
    for document in documents:
        source = document["source_check"]
        pdf = Path(source["selected_pdf"])
        stem = Path(document["output_file"]).stem
        rendered = []
        page_rows = []
        for sample in source["sample_pages"]:
            page = sample["page"]
            category = sample["category"]
            prefix = output_dir / f"{stem}__p{page:03d}"
            png = render_page(pdftoppm, pdf, page, prefix, args.dpi)
            rendered.append((png, f"page {page} - {category}"))
            page_rows.append(
                {
                    "page": page,
                    "category": category,
                    "rendered_png": str(png),
                    "review_status": "pending",
                }
            )
        contact = output_dir / f"{stem}__contact.png"
        make_contact_sheet(rendered, contact)
        review_rows.append(
            {
                "output_file": document["output_file"],
                "document_version_id": document["document_version_id"],
                "ticker": document["ticker"],
                "period_end": document["period_end"],
                "expected_scope": "consolidated" if document["consolidated"] else "separate",
                "source_pdf": str(pdf),
                "source_pdf_sha256": source["pdf_sha256"],
                "source_page_count": source["pdf_page_count"],
                "contact_sheet": str(contact),
                "pages": page_rows,
                "review_status": "pending",
                "review_findings": None,
            }
        )

    manifest = {
        "schema": "ai-knowledge-visual-review-pack/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "batch_id": audit["batch_id"],
        "corpus_id": audit["corpus_id"],
        "corpus_fingerprint": audit["corpus_fingerprint"],
        "summary": {
            "document_count": len(review_rows),
            "rendered_page_count": sum(len(row["pages"]) for row in review_rows),
            "reviewed_document_count": 0,
            "accepted_document_count": 0,
            "status": "human_visual_review_required",
            "included_source_statuses": sorted(source_statuses),
        },
        "documents": review_rows,
    }
    manifest_path = output_dir / f"{audit['batch_id']}_visual_review_pack.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
