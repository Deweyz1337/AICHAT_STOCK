"""Compare public FRT Q1 PDF bytes with the stored source digest; read-only DB."""
import hashlib
import json
import os
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_chat_r2_e2e")
import django
django.setup()
from django.conf import settings
from ai_knowledge.models import KnowledgeDocumentVersion

database = settings.DATABASES["knowledge"]
if database["HOST"] != "127.0.0.1" or str(database["PORT"]) != "15434":
    raise SystemExit("Expected local knowledge database at 127.0.0.1:15434")
database.setdefault("OPTIONS", {})["connect_timeout"] = 5
print("Reading local source digest", flush=True)

version = KnowledgeDocumentVersion.objects.using("knowledge").get(
    version_id="sha256:3a873fd6eab413d066ab2f4f1817b28a5f67c96823bf3a72405b04f04bc12bbc"
)
results = []
for scope, url in (
    ("separate", "https://cdn.frt.vn/cms/20260428_FRT_Bao_cao_tai_chinh_rieng_Q1_2026_ec028fd8db.pdf"),
    ("consolidated", "https://cdn.frt.vn/cms/20260428_FRT_Bao_cao_tai_chinh_hop_nhat_Q1_2026_d4254b975e.pdf"),
):
    print(f"Checking official {scope} PDF", flush=True)
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    if not response.content.startswith(b"%PDF"):
        raise SystemExit("Source did not return a PDF")
    digest = hashlib.sha256(response.content).hexdigest()
    results.append({"scope": scope, "url": url, "sha256": digest,
                    "matches_stored_source": digest == version.source_sha256.removeprefix("sha256:")})
payload = {"version_id": version.version_id, "stored_source_sha256": version.source_sha256,
           "official_listing_date": "2026-04-28", "results": results}
output = Path(__file__).resolve().parents[1] / "evaluation/reports/frt_source_hash_check_20260908.json"
output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
print(json.dumps(payload, indent=2))
