"""Exact allowlist for the three human-approved, inactive G2 UI snapshots."""

from __future__ import annotations

APPROVED_MANIFESTS = {
    "approved_vsh_manifest001.json": {
        "sha256": "448dc54e596f6b4639a7dfe192281c1aab7277cf3e53cd2aa96509fdf11024e3",
        "ticker": "VSH",
        "business_codes": ("QT02", "QT05"),
        "unit_key": "qt02_qt05",
        "report_type": "g2_test_snapshot",
        "version_tag": "",
    },
    "approved_vsh_qt01_manifest001.json": {
        "sha256": "48c49d9eb9e15cb3745e532ad42d01589767974b64d556da1c005b9331ca4c3a",
        "ticker": "VSH",
        "business_codes": ("QT01",),
        "unit_key": "qt01",
        "report_type": "g2_test_snapshot_qt01",
        "version_tag": "1",
    },
    "approved_fpt_qt01_manifest001.json": {
        "sha256": "9349e0647236bb78423631204044443657796669dde6cd5fcc17d4bf20441746",
        "ticker": "FPT",
        "business_codes": ("QT01",),
        "unit_key": "qt01",
        "report_type": "g2_test_snapshot_qt01",
        "version_tag": "1",
    },
}


def approved_manifest_rule(*, filename: str, sha256: str | None = None) -> dict | None:
    rule = APPROVED_MANIFESTS.get(str(filename))
    if rule is None or (sha256 is not None and rule["sha256"] != str(sha256).lower()):
        return None
    return rule
