from __future__ import annotations

from django.test import SimpleTestCase

from ai_knowledge.application.bctc_markdown import recognize_statement_families
from ai_knowledge.application.ingestion import (
    IngestionError,
    build_chunks,
    parse_financial_markdown,
)
from ai_knowledge.application.reporting_profiles import (
    detect_financial_reporting_profile,
)


def exported_quarterly_markdown(
    *,
    source_file: str = "VNS_BCTC_HN_Q1_2026.pdf",
    company_name: str = "C\u00d4NG TY CP \u00c1NH D\u01af\u01a0NG VI\u1ec6T NAM",
    period_end: str = "2026-03-31",
) -> str:
    return f'''---
schema: "bctc-full-md/v1"
source_file: "{source_file}"
job_id: "synthetic-q1-2026"
page_count: 4
language: "vi"
transcription: "full"
company_name: "{company_name}"
ticker: null
tax_code: "0302035520"
report_title: "B\u00c1O C\u00c1O T\u00c0I CH\u00cdNH H\u1ee2P NH\u1ea4T"
report_type: "Q1"
consolidated: true
period_label: "QU\u00dd I/2026"
period_end: "{period_end}"
---
<!-- page: 1; source: page_001.png -->

# B\u00c1O C\u00c1O T\u00ccNH H\u00ccNH T\u00c0I CH\u00cdNH H\u1ee2P NH\u1ea4T
M\u1eabu s\u1ed1 B 01 - DN

| M\u00e3 s\u1ed1 | T\u00c0I S\u1ea2N | 31/03/2026 |
|---|---|---:|
| 100 | T\u00c0I S\u1ea2N NG\u1eaeN H\u1ea0N | 1.000 |

<!-- page: 2; source: page_002.png; printed_page: 1 -->

# B\u00c1O C\u00c1O K\u1ebeT QU\u1ea2 HO\u1ea0T \u0110\u1ed8NG KINH DOANH H\u1ee2P NH\u1ea4T
M\u1eabu s\u1ed1 B02-DN

| M\u00e3 s\u1ed1 | Ch\u1ec9 ti\u00eau | Qu\u00fd I/2026 |
|---|---|---:|
| 01 | Doanh thu | 100 |

<!-- page: 3; source: page_003.png -->

# B\u00c1O C\u00c1O L\u01afU CHUY\u1ec2N TI\u1ec0N T\u1ec6 H\u1ee2P NH\u1ea4T
M\u1eabu s\u1ed1 B03-DN

| M\u00e3 s\u1ed1 | Ch\u1ec9 ti\u00eau | Qu\u00fd I/2026 |
|---|---|---:|
| 20 | L\u01b0u chuy\u1ec3n ti\u1ec1n thu\u1ea7n | (10) |

<!-- page: 4; source: page_004.png -->

# THUY\u1ebeT MINH B\u00c1O C\u00c1O T\u00c0I CH\u00cdNH H\u1ee2P NH\u1ea4T
M\u1eabu s\u1ed1 B09-DN
'''


def exported_annual_markdown(
    *,
    ticker: str = "DRL",
    source_file: str = "DRL_BCTC_KT_2025.pdf",
    company_name: str = "C\u00d4NG TY C\u1ed4 PH\u1ea6N TH\u1ee6Y \u0110I\u1ec6N",
    period_end: str = "2025-12-31",
) -> str:
    return f'''---
schema: "bctc-full-md/v1"
source_file: "{source_file}"
page_count: 1
language: "vi"
transcription: "full"
company_name: "{company_name}"
ticker: null
tax_code: "5800000000"
report_title: "B\u00c1O C\u00c1O T\u00c0I CH\u00cdNH \u0110\u00c3 \u0110\u01af\u1ee2C KI\u1ec2M TO\u00c1N"
report_type: "audited"
consolidated: false
period_label: "N\u0102M 2025"
period_end: "{period_end}"
---
<!-- page: 1; source: page_001.png -->

# B\u00c1O C\u00c1O T\u00ccNH H\u00ccNH T\u00c0I CH\u00cdNH
M\u1eabu s\u1ed1 B01-DN
'''


class BctcFullMarkdownAdapterTests(SimpleTestCase):
    def test_normalizes_export_metadata_and_preserves_page_provenance(self):
        parsed = parse_financial_markdown(
            exported_quarterly_markdown().encode("utf-8"),
            "VNS_2026_Q1_FULL.md",
        )

        self.assertEqual(parsed.metadata["ticker"], "VNS")
        self.assertEqual(
            parsed.metadata["report_type"],
            "quarterly_financial_statement",
        )
        self.assertEqual(parsed.metadata["source_report_type"], "Q1")
        self.assertEqual(parsed.metadata["filename_contract"], "full_export_v1")
        self.assertEqual(parsed.metadata["period_end"], "2026-03-31")
        self.assertTrue(parsed.metadata["consolidated"])
        self.assertEqual(parsed.metadata["company_name"], "C\u00d4NG TY CP \u00c1NH D\u01af\u01a0NG VI\u1ec6T NAM")
        self.assertEqual(parsed.metadata["tax_code"], "0302035520")
        self.assertEqual(parsed.metadata["language"], "vi")
        self.assertEqual(parsed.metadata["page_count"], 4)
        self.assertEqual(parsed.page_markers[1].source, "page_002.png")
        self.assertEqual(parsed.page_markers[1].printed_page, "1")

    def test_chunks_recognize_all_core_statement_families_and_form_codes(self):
        parsed = parse_financial_markdown(
            exported_quarterly_markdown().encode("utf-8"),
            "VNS_2026_Q1_FULL.md",
        )
        chunks = build_chunks(parsed, "sha256:synthetic-bctc")

        self.assertEqual(
            [chunk.section_type for chunk in chunks],
            [
                "balance_sheet",
                "income_statement",
                "cash_flow",
                "financial_note",
            ],
        )
        self.assertEqual(
            [chunk.metadata["statement_form_codes"][0] for chunk in chunks],
            ["B01-DN", "B02-DN", "B03-DN", "B09-DN"],
        )
        self.assertEqual(chunks[1].metadata["source_page_file"], "page_002.png")
        self.assertEqual(chunks[1].metadata["printed_page"], "1")

    def test_normalizes_audited_annual_export_and_derives_ticker(self):
        parsed = parse_financial_markdown(
            exported_annual_markdown().encode("utf-8"),
            "DRL_2025_FULL.md",
        )

        self.assertEqual(parsed.metadata["ticker"], "DRL")
        self.assertEqual(
            parsed.metadata["report_type"],
            "annual_audited_financial_statement",
        )
        self.assertEqual(parsed.metadata["source_report_type"], "audited")
        self.assertEqual(parsed.metadata["period_end"], "2025-12-31")
        self.assertFalse(parsed.metadata["consolidated"])

    def test_recognizes_securities_company_form_variant(self):
        content = """# B\u00c1O C\u00c1O T\u00ccNH H\u00ccNH T\u00c0I CH\u00cdNH
M\u1eabu s\u1ed1 B01-CTCK
"""
        families = recognize_statement_families(content)
        profile = detect_financial_reporting_profile(content, period_end="2025-12-31")
        parsed = parse_financial_markdown(
            exported_annual_markdown(
                ticker="VPX",
                source_file="VPX_BCTC_KT_2025.pdf",
                company_name="C\u00d4NG TY CH\u1ee8NG KHO\u00c1N VPX",
            )
            .replace("B01-DN", "B01-CTCK")
            .encode("utf-8"),
            "VPX_2025_FULL.md",
        )
        chunk = build_chunks(parsed, "sha256:synthetic-ctck")[0]

        self.assertEqual(families[0].family, "balance_sheet")
        self.assertEqual(families[0].form_code, "B01-CTCK")
        self.assertEqual(profile.industry_family, "securities_company")
        self.assertEqual(profile.form_code, "B01-CTCK")
        self.assertEqual(
            chunk.metadata["reporting_profile"]["industry_family"],
            "securities_company",
        )

    def test_rejects_conflicting_source_and_export_tickers(self):
        with self.assertRaises(IngestionError) as caught:
            parse_financial_markdown(
                exported_quarterly_markdown(
                    source_file="VPX_BCTC_HN_Q1_2026.pdf",
                ).encode("utf-8"),
                "VNS_2026_Q1_FULL.md",
            )

        self.assertEqual(caught.exception.code, "identity_mismatch")

    def test_rejects_missing_company_identity(self):
        with self.assertRaises(IngestionError) as caught:
            parse_financial_markdown(
                exported_quarterly_markdown(company_name="").encode("utf-8"),
                "VNS_2026_Q1_FULL.md",
            )

        self.assertEqual(caught.exception.code, "missing_identity")

    def test_rejects_missing_or_filename_inconsistent_period(self):
        with self.assertRaises(IngestionError) as missing:
            parse_financial_markdown(
                exported_quarterly_markdown(period_end="").encode("utf-8"),
                "VNS_2026_Q1_FULL.md",
            )
        with self.assertRaises(IngestionError) as inconsistent:
            parse_financial_markdown(
                exported_quarterly_markdown(period_end="2026-06-30").encode(
                    "utf-8"
                ),
                "VNS_2026_Q1_FULL.md",
            )

        self.assertEqual(missing.exception.code, "missing_period")
        self.assertEqual(
            inconsistent.exception.code,
            "metadata_filename_mismatch",
        )

    def test_rejects_report_title_and_consolidation_scope_conflicts(self):
        consolidated_title_with_false_flag = exported_quarterly_markdown(
            source_file="VNS_BCTC_Q1_2026.pdf",
        ).replace("consolidated: true", "consolidated: false")
        separate_title_with_true_flag = (
            exported_annual_markdown()
            .replace(
                "B\u00c1O C\u00c1O T\u00c0I CH\u00cdNH \u0110\u00c3 \u0110\u01af\u1ee2C KI\u1ec2M TO\u00c1N",
                "B\u00c1O C\u00c1O T\u00c0I CH\u00cdNH RI\u00caNG",
            )
            .replace("consolidated: false", "consolidated: true")
        )

        for source, filename in (
            (consolidated_title_with_false_flag, "VNS_2026_Q1_FULL.md"),
            (separate_title_with_true_flag, "DRL_2025_FULL.md"),
        ):
            with self.subTest(filename=filename):
                with self.assertRaises(IngestionError) as caught:
                    parse_financial_markdown(source.encode("utf-8"), filename)
                self.assertEqual(
                    caught.exception.code,
                    "metadata_title_mismatch",
                )
