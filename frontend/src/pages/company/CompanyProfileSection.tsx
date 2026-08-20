import { OwnershipPieChart } from "../../components/company/OwnershipPieChart";
import { getLocalizedName, t, type Language } from "../../lib/store/languageStore";
import type { CompanyData } from "./useCompanyData";

export interface OwnershipData {
  subsidiaries: { name: string; charter_capital: number | null; ownership_ratio: number; currency: string; report_date: string }[];
  subsidiaries_date: string | null;
  shareholders: { name: string; shares: number; ownership_ratio: number; report_date: string }[];
  shareholders_date: string | null;
  ownership: { type_name: string; type_code: string; ratio: number; shares: number; report_date: string }[];
  ownership_date: string | null;
}

interface CompanyProfileSectionProps {
  company: CompanyData | null;
  ticker: string;
  language: Language;
  locale: string;
  profileSubTab: "main" | "ownership";
  onProfileSubTabChange: (tab: "main" | "ownership") => void;
  ownershipData: OwnershipData | null;
  millionUnitLabel: string;
}

export function CompanyProfileSection({
  company,
  ticker,
  language,
  locale,
  profileSubTab,
  onProfileSubTabChange,
  ownershipData,
  millionUnitLabel,
}: CompanyProfileSectionProps) {
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-1.5">
        {[
          { value: "main", label: t("company.mainInfo", language) || "Main Info" },
          { value: "ownership", label: t("company.ownershipStructure", language) || "Ownership" },
        ].map((opt) => (
          <button
            key={opt.value}
            onClick={() => onProfileSubTabChange(opt.value as "main" | "ownership")}
            className={`px-4 py-1.5 rounded-none text-xs sm:text-sm font-medium transition border
            ${profileSubTab === opt.value
                ? "bg-[#ffb800] text-[#0a0a0a] font-bold border-[#ffb800]"
                : "bg-[#111111] text-foreground border-[#2a2a2a] hover:bg-[#1a1c1c]"}`}
          >
            {opt.label}
          </button>
        ))}
      </div>

      {profileSubTab === "main" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
          <div className="space-y-8 pr-4 border-r border-border/30">
            <div>
              <h2 className="text-2xl font-bold text-foreground mb-4 tracking-wide border-l-4 border-primary pl-3">
                {t("profile.mainProducts", language) || "Main Products & Services"}
              </h2>
              <div
                className="text-muted-foreground leading-relaxed text-sm space-y-2 company-html-content"
                dangerouslySetInnerHTML={{ __html: company?.description || t("company.noDescription", language) || "No description." }}
              />
            </div>

            <div>
              <h3 className="text-xl font-bold text-foreground tracking-wider mb-4 border-b border-border/30 pb-2">
                {t("profile.basicInfo", language) || "Basic Info"}
              </h3>
              <div className="space-y-3">
                <InfoRow label={t("profile.ticker", language) || "Ticker"} value={ticker} strong />
                <InfoRow label={t("profile.exchange", language) || "Exchange"} value={company?.exchange || "-"} strong />
                <InfoRow label={t("profile.icbLevel1", language) || "ICB L1"} value={getLocalizedName(company?.icb_level1, language) || "-"} />
                <InfoRow label={t("profile.icbLevel2", language) || "ICB L2"} value={getLocalizedName(company?.icb_level2, language) || "-"} />
                <InfoRow label={t("profile.icbLevel3", language) || "ICB L3"} value={getLocalizedName(company?.icb_level3, language) || "-"} />
                <InfoRow label={t("profile.icbLevel4", language) || "ICB L4"} value={getLocalizedName(company?.icb_level4, language) || "-"} />
              </div>
            </div>

            {ownershipData && ownershipData.subsidiaries.length > 0 && (
              <div>
                <h3 className="text-xl font-bold text-foreground tracking-wider mb-4 border-b border-border/30 pb-2">
                  {t("profile.subsidiaries", language) || "Subsidiaries"}
                </h3>
                <div className="max-h-[300px] overflow-y-auto pr-1 [scrollbar-gutter:stable]">
                  <div className="flex items-center py-2 border-b border-border/80 font-semibold text-base text-muted-foreground">
                    <span className="flex-1">{t("profile.companyName", language) || "Company Name"}</span>
                    <span className="w-28 text-right">{t("profile.charterCapital", language) || "Charter Capital"}</span>
                    <span className="w-20 text-right">{t("profile.ownershipRatio", language) || "Ownership %"}</span>
                  </div>
                  {ownershipData.subsidiaries.map((sub, idx) => (
                    <div key={idx} className="flex items-center py-2 border-b border-border/20 border-dashed">
                      <span className="flex-1 text-sm text-foreground truncate pr-2" title={sub.name}>
                        {sub.name}
                      </span>
                      <span className="w-28 text-right text-sm text-foreground">
                        {formatCharterCapital(sub.charter_capital, locale, millionUnitLabel)}
                      </span>
                      <span className="w-20 text-right text-sm font-semibold text-foreground">
                        {parseFloat(String(sub.ownership_ratio || 0)).toFixed(2)}%
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="space-y-4 pl-4">
            <h2 className="text-2xl font-bold text-foreground mb-4 tracking-wide border-l-4 border-amber-500 pl-3">
              {t("profile.history", language) || "History"}
            </h2>
            <div
              className="text-muted-foreground leading-relaxed text-sm space-y-2 company-html-content max-h-[600px] overflow-y-auto pr-2"
              dangerouslySetInnerHTML={{ __html: company?.history || t("company.noHistory", language) || "No history." }}
            />
          </div>
        </div>
      )}

      {profileSubTab === "ownership" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
          <div>
            <h3 className="text-lg font-semibold text-foreground mb-4">
              {t("shareholders.majorShareholders", language) || "Major Shareholders"}
            </h3>
            {ownershipData && ownershipData.shareholders.length > 0 ? (
              <div className="bg-card rounded-lg border border-border overflow-hidden">
                <table className="w-full text-base">
                  <thead className="bg-muted/50">
                    <tr>
                      <th className="text-left px-4 py-3 text-muted-foreground font-big">{t("shareholders.name", language) || "Shareholder"}</th>
                      <th className="text-right px-4 py-3 text-muted-foreground font-big">{t("shareholders.shares", language) || "Shares"}</th>
                      <th className="text-right px-4 py-3 text-muted-foreground font-big">{t("shareholders.ratio", language) || "Ratio"}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ownershipData.shareholders.map((shareholder, idx) => (
                      <tr key={idx} className="border-t border-border/50 hover:bg-muted/30 transition-colors">
                        <td className="px-4 py-3 text-foreground" title={shareholder.name}>{shareholder.name}</td>
                        <td className="px-4 py-3 text-right text-foreground">
                          {shareholder.shares.toLocaleString(locale, { maximumFractionDigits: 0 })}
                        </td>
                        <td className="px-4 py-3 text-right font-semibold text-foreground">
                          {parseFloat(String(shareholder.ownership_ratio || 0)).toFixed(2)}%
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {ownershipData.shareholders_date && (
                  <div className="px-4 py-2 text-xs text-muted-foreground bg-muted/30">
                    * {t("shareholders.updatedAt", language) || "Updated"} {new Date(ownershipData.shareholders_date).toLocaleDateString(locale)}
                  </div>
                )}
              </div>
            ) : (
              <div className="text-center py-8 text-muted-foreground">
                {t("shareholders.noData", language) || "No shareholder data"}
              </div>
            )}
          </div>

          <div>
            {ownershipData && ownershipData.ownership.length > 0 ? (
              <OwnershipPieChart
                data={ownershipData.ownership}
                reportDate={ownershipData.ownership_date || undefined}
              />
            ) : (
              <div className="text-center py-8 text-muted-foreground">
                {t("ownership.noData", language) || "No ownership data"}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function InfoRow({ label, value, strong = false }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className="flex justify-between py-2 border-b border-border/30 border-dashed">
      <span className="text-muted-foreground text-sm">{label}</span>
      <span className={strong ? "font-bold text-foreground" : "font-medium text-foreground"}>{value}</span>
    </div>
  );
}

function formatCharterCapital(value: number | null, locale: string, millionUnitLabel: string) {
  const charterCapital = Number(value);
  if (!Number.isFinite(charterCapital) || charterCapital <= 0 || charterCapital === -1) return "-";
  return `${(charterCapital / 1_000_000).toLocaleString(locale)} (${millionUnitLabel})`;
}
