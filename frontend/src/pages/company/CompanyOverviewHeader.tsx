import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ChevronRight, Eye, EyeOff } from "lucide-react";

import { exchangeColors } from "../../lib/utils";
import { useAuthStore } from "../../lib/store/authStore";
import { useWatchlistStore } from "../../lib/store/watchlistStore";
import {
  getCompanyDisplayName,
  getLocalizedName,
  t,
  type Language,
} from "../../lib/store/languageStore";
import type { CompanyTabId } from "./companyTabsModel";
import type { CompanyData } from "./useCompanyData";

interface CompanyOverviewHeaderProps {
  company: CompanyData | null;
  ticker: string;
  language: Language;
  formatTradingPrice: (value: number) => string;
  formatNumber: (value: number, decimals?: number, abbreviate?: boolean) => string;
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

interface CompanyTabItem {
  id: CompanyTabId;
  labelFull: ReactNode;
  labelMobile: ReactNode;
}

export function getCompanyTabLabels(id: CompanyTabId, language: Language, healthTabLabel: string) {
  switch (id) {
    case "chart":
      return { labelFull: t("company.chartView", language) || "Xem biểu đồ", labelMobile: language === "vi" ? <span>Xem<br />biểu đồ</span> : t("company.chartView", language) || "Chart" };
    case "fundamentals":
      return { labelFull: t("company.fundamental", language) || "Phân tích cơ bản", labelMobile: language === "vi" ? <span>Phân tích<br />cơ bản</span> : t("company.fundamental", language) || "Fundamentals" };
    case "financials":
      return { labelFull: t("company.financials", language) || "Financials", labelMobile: language === "vi" ? <span>Báo cáo<br />tài chính</span> : t("company.financials", language) || "Financials" };
    case "health":
      return { labelFull: healthTabLabel, labelMobile: language === "vi" ? <span>Đánh giá<br />sức khỏe</span> : healthTabLabel };
    case "dividends":
      return { labelFull: t("company.dividends", language) || "Cổ tức", labelMobile: t("company.dividends", language) || "Cổ tức" };
    case "events":
      return { labelFull: t("company.corporateEvents", language) || "Sự kiện doanh nghiệp", labelMobile: language === "vi" ? <span>Sự kiện<br />DN</span> : t("company.corporateEvents", language) || "Events" };
    case "profile":
      return { labelFull: t("company.profile", language) || "Profile", labelMobile: language === "vi" ? <span>Hồ sơ<br />doanh nghiệp</span> : t("company.profile", language) || "Profile" };
    default:
      return { labelFull: id, labelMobile: id };
  }
}

function WatchlistButton({ ticker, language }: { ticker: string; language: Language }) {
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const isWatched = useWatchlistStore((state) => state.tickers.has(ticker));
  const toggleTicker = useWatchlistStore((state) => state.toggleTicker);

  if (!isAuthenticated || !ticker) return null;

  return (
    <button
      onClick={() => toggleTicker(ticker)}
      className={`inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-all cursor-pointer ${isWatched
        ? "bg-amber-500/15 text-amber-500 border border-amber-500/30"
        : "bg-primary text-primary-foreground hover:bg-primary/90"
        }`}
    >
      {isWatched
        ? <><EyeOff className="w-4 h-4" />{t("action.removeWatchlist", language) || "Remove from watchlist"}</>
        : <><Eye className="w-4 h-4" />{t("action.addWatchlist", language) || "Add to watchlist"}</>
      }
    </button>
  );
}

export function CompanyLoadingState({ language }: { language: Language }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-background">
      <div className="flex min-h-0 flex-1 items-center justify-center">
        <div className="flex items-center gap-2">
          <div className="h-5 w-5 animate-spin rounded-full border-2 border-primary border-t-transparent" />
          <span className="text-muted-foreground">
            {t("company.loadingInfo", language) || t("action.loading", language) || "Loading..."}
          </span>
        </div>
      </div>
    </div>
  );
}

export function CompanyBreadcrumb({ ticker, language }: { ticker: string; language: Language }) {
  return (
    <nav className="flex items-center gap-2 text-xs text-[#d5c4ab] mb-5">
      <Link to={`/stocks/${ticker}`} className="hover:text-[#ffb800] transition-colors">
        {t("nav.company", language) || "Company"}
      </Link>
      <ChevronRight className="w-3.5 h-3.5 text-[#514532]" />
      <span className="text-[#e2e2e2] font-semibold">{ticker}</span>
    </nav>
  );
}

export function CompanyOverviewHeader({
  company,
  ticker,
  language,
  formatTradingPrice,
  formatNumber,
  formatMarketCapFromVND,
}: CompanyOverviewHeaderProps) {
  return (
    <section className="bg-[#111111] border border-[#2a2a2a] rounded-none mb-4">
      <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_560px]">
        <div className="px-4 py-4 sm:px-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b xl:border-b-0 xl:border-r border-[#2a2a2a]">
          <div className="min-w-0">
            <div className="flex flex-wrap items-baseline gap-3">
              <h1 className="text-3xl sm:text-4xl font-bold text-foreground leading-none">{company?.ticker}</h1>
              <span className="text-sm text-[#d5c4ab] truncate max-w-full">{getCompanyDisplayName(company, language, company?.ticker || "")}</span>
              <span className={`inline-flex items-center px-1.5 py-0.5 text-xs font-medium border rounded-none ${exchangeColors[company?.exchange || "HOSE"]}`}>
                {company?.exchange}
              </span>
            </div>
            <div className="flex flex-wrap items-baseline gap-3 mt-3">
              <span className="font-mono text-2xl sm:text-3xl font-bold text-foreground">
                {company?.currentPrice ? formatTradingPrice(company.currentPrice) : "-"}
              </span>
              <span className={`flex items-center gap-0.5 text-sm font-semibold ${(company?.priceChangePercent || 0) > 0 ? "text-[#ff3b30]" : (company?.priceChangePercent || 0) < 0 ? "text-[#00c853]" : "text-gray-400"}`}>
                {(company?.priceChangePercent || 0) > 0 ? "+" : ""}{formatNumber(company?.priceChangePercent || 0, 2, true)}%
              </span>
            </div>
          </div>
          <WatchlistButton ticker={ticker} language={language} />
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-2">
          <div className="px-4 py-3 border-r border-b border-[#2a2a2a] xl:border-r">
            <div className="text-[11px] text-muted-foreground">{t("stats.marketCap", language) || "Vốn hóa"}</div>
            <div className="mt-1 font-mono text-sm font-semibold text-foreground">
              {formatMarketCapFromVND(company?.marketCap || 0, { vndBillionDecimals: 0, vndTrillionDecimals: 2, fxBillionDecimals: 2, fxMillionDecimals: 2 })}
            </div>
          </div>
          <div className="px-4 py-3 border-b border-[#2a2a2a] sm:border-r xl:border-r-0">
            <div className="text-[11px] text-muted-foreground">{t("profile.industry", language) || "Ngành"}</div>
            <div className="mt-1 font-mono text-sm font-semibold text-foreground truncate">
              {getLocalizedName(company?.icb_level1, language) ||
                getLocalizedName(company?.icb_level2, language) ||
                getLocalizedName(company?.icb_level3, language) ||
                getLocalizedName(company?.icb_level4, language) || "-"}
            </div>
          </div>
          <div className="px-4 py-3 border-r border-[#2a2a2a]">
            <div className="text-[11px] text-muted-foreground">{t("stats.avgVolume30d", language) || "KLGD TB 30 ngày"}</div>
            <div className="mt-1 font-mono text-sm font-semibold text-foreground">
              {company?.avgVolume30d ? formatNumber(company.avgVolume30d, 0, true) : "-"}
            </div>
          </div>
          <div className="px-4 py-3">
            <div className="text-[11px] text-muted-foreground">{t("stats.foreignOwnership", language) || "Sở hữu nước ngoài"}</div>
            <div className="mt-1 font-mono text-sm font-semibold text-foreground">
              {company?.foreignOwnershipPct ? `${formatNumber(company.foreignOwnershipPct, 2)}%` : "-"}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

export function CompanyTabsBar({
  tabs,
  activeTab,
  onSelectTab,
}: {
  tabs: CompanyTabItem[];
  activeTab: CompanyTabId;
  onSelectTab: (tab: CompanyTabId) => void;
}) {
  return (
    <div className="sticky top-0 z-20 mb-4 w-full rounded-none border border-[#2a2a2a] bg-[#111111]">
      {/* Overflow scroll keeps all tabs reachable; native scrollbar stays visible. */}
      <div className="flex h-[40px] overflow-x-auto" role="tablist">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            role="tab"
            aria-selected={activeTab === tab.id}
            onClick={() => onSelectTab(tab.id)}
            className={`flex h-full min-w-[112px] shrink-0 items-center justify-center whitespace-nowrap rounded-none border-b-2 px-4 text-xs font-bold transition-colors md:min-w-0 ${activeTab === tab.id
              ? "border-[#ffb800] bg-[#1a1c1c] text-[#ffb800]"
              : "border-transparent text-[#d5c4ab] hover:bg-[#1a1c1c] hover:text-[#e2e2e2]"
              }`}
          >
            {/* Align label density with app shell md breakpoint (not sm). */}
            <span className="hidden md:inline">{tab.labelFull}</span>
            <span className="leading-tight md:hidden">{tab.labelMobile}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
