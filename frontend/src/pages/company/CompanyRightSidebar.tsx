import { getLocalizedName, t, type Language } from "../../lib/store/languageStore";
import type { CompanyData } from "./useCompanyData";

interface CompanyRightSidebarProps {
  company: CompanyData | null;
  language: Language;
  formatNumber: (value: number, decimals?: number, abbreviate?: boolean) => string;
  formatFromVND: (value: number, options?: { decimalsVND?: number; decimalsFX?: number }) => string;
  formatMarketCapFromVND: (
    value: number,
    options: {
      vndBillionDecimals: number;
      vndTrillionDecimals: number;
      fxBillionDecimals: number;
      fxMillionDecimals: number;
    },
  ) => string;
}

export function CompanyRightSidebar({
  company,
  language,
  formatNumber,
  formatFromVND,
  formatMarketCapFromVND,
}: CompanyRightSidebarProps) {
  const panels = (
    <>
      <div className="flex flex-col rounded-none border border-[#2a2a2a] bg-[#111111]">
        <div className="flex h-[30px] items-center border-b border-[#2a2a2a] bg-[#181818] px-4">
          <h2 className="text-[11px] font-bold uppercase tracking-wide text-[#ffdca1]">
            {t("company.profile", language) || "Thông tin doanh nghiệp"}
          </h2>
        </div>
        <div className="divide-y divide-[#242424] bg-[#0a0a0a]">
          <div className="flex h-8 items-center justify-between gap-4 bg-[#111111] px-4 text-xs">
            <span className="text-muted-foreground">{t("profile.industry", language) || "Ngành"}</span>
            <span className="truncate text-right font-mono font-semibold text-foreground">
              {getLocalizedName(company?.icb_level1, language) ||
                getLocalizedName(company?.icb_level2, language) ||
                getLocalizedName(company?.icb_level3, language) ||
                getLocalizedName(company?.icb_level4, language) ||
                "-"}
            </span>
          </div>
          <div className="flex h-8 items-center justify-between gap-4 bg-[#141414] px-4 text-xs">
            <span className="text-muted-foreground">{t("stats.marketCap", language) || "Vốn hóa"}</span>
            <span className="text-right font-mono font-semibold text-foreground">
              {formatMarketCapFromVND(company?.marketCap || 0, {
                vndBillionDecimals: 0,
                vndTrillionDecimals: 2,
                fxBillionDecimals: 2,
                fxMillionDecimals: 2,
              })}
            </span>
          </div>
          <div className="flex h-8 items-center justify-between gap-4 bg-[#111111] px-4 text-xs">
            <span className="text-muted-foreground">{t("stats.avgVolume30d", language) || "KLGD TB 30 ngày"}</span>
            <span className="text-right font-mono font-semibold text-foreground">
              {company?.avgVolume30d ? formatNumber(company.avgVolume30d, 0, true) : "-"}
            </span>
          </div>
          <div className="flex h-8 items-center justify-between gap-4 bg-[#141414] px-4 text-xs">
            <span className="text-muted-foreground">{t("stats.foreignOwnership", language) || "Sở hữu nước ngoài"}</span>
            <span className="text-right font-mono font-semibold text-foreground">
              {company?.foreignOwnershipPct ? `${formatNumber(company.foreignOwnershipPct, 2)}%` : "-"}
            </span>
          </div>
          <div className="flex h-8 items-center justify-between gap-4 bg-[#111111] px-4 text-xs">
            <span className="text-muted-foreground">{t("stats.foreignRoom", language) || "Room Ngoại"}</span>
            <span className="text-right font-mono font-semibold text-foreground">
              {company?.foreignRoom ? formatNumber(company.foreignRoom, 0, true) : "-"}
            </span>
          </div>
        </div>
      </div>

      <div className="flex flex-col rounded-none border border-[#2a2a2a] bg-[#111111]">
        <div className="flex h-[30px] items-center border-b border-[#2a2a2a] bg-[#181818] px-4">
          <h2 className="text-[11px] font-bold uppercase tracking-wide text-[#ffdca1]">
            {t("report.financialRatios", language) || "Chỉ số chính"}
          </h2>
        </div>
        <div className="divide-y divide-[#242424] bg-[#0a0a0a]">
          <MetricRow label={t("stats.pe", language) || "P/E"} value={formatNumber(company?.pe || 0, 2)} />
          <MetricRow label={t("stats.pb", language) || "P/B"} value={formatNumber(company?.pb || 0, 2)} tone="alt" />
          <MetricRow
            label="ROE"
            value={company?.roe ? `${formatNumber(company.roe, 2)}%` : "-"}
            valueClassName="text-[#ff3b30]"
          />
          <MetricRow
            label="ROA"
            value={company?.roa ? `${formatNumber(company.roa, 2)}%` : "-"}
            tone="alt"
            valueClassName="text-[#ff3b30]"
          />
          <MetricRow
            label="EPS"
            value={company?.eps ? formatFromVND(company.eps, { decimalsVND: 0, decimalsFX: 2 }) : "-"}
          />
          <MetricRow
            label={t("stats.dividendYield", language) || "Tỷ suất cổ tức"}
            value={company?.dividendYield ? `${formatNumber(company.dividendYield, 2)}%` : "-"}
            tone="alt"
          />
          <MetricRow label="Beta" value={company?.beta ? formatNumber(company.beta, 2) : "-"} />
        </div>
      </div>
    </>
  );

  return (
    <aside className="flex w-full flex-col gap-4 font-sans lg:w-auto lg:sticky lg:top-4 lg:self-start">
      {/* Mobile: collapsed by default to avoid duplicating header metrics */}
      <details className="group rounded-none border border-[#2a2a2a] bg-[#111111] lg:hidden">
        <summary className="mobile-touch-target flex cursor-pointer list-none items-center justify-between px-4 py-3 text-xs font-bold uppercase tracking-wide text-[#ffdca1] marker:content-none [&::-webkit-details-marker]:hidden">
          <span>{t("company.moreInfo", language) || "Thông tin & chỉ số"}</span>
          <span className="text-[#d5c4ab] transition-transform group-open:rotate-180">▼</span>
        </summary>
        <div className="flex flex-col gap-4 border-t border-[#2a2a2a] p-0">{panels}</div>
      </details>

      {/* Desktop / large tablet: always expanded sticky rail */}
      <div className="hidden flex-col gap-4 lg:flex">{panels}</div>
    </aside>
  );
}

function MetricRow({
  label,
  value,
  tone = "base",
  valueClassName = "text-foreground",
}: {
  label: string;
  value: string;
  tone?: "base" | "alt";
  valueClassName?: string;
}) {
  return (
    <div
      className={`flex h-8 items-center justify-between gap-4 px-4 text-xs ${
        tone === "alt" ? "bg-[#141414]" : "bg-[#111111]"
      }`}
    >
      <span className="text-muted-foreground">{label}</span>
      <span className={`text-right font-mono font-semibold ${valueClassName}`}>{value}</span>
    </div>
  );
}
