import { useEffect, useState } from "react";

import type { HealthScoreData } from "../../components/company/HealthScoreCard";
import { buildApiUrl } from "../../lib/api/base";
import type { Language } from "../../lib/store/languageStore";
import type { CompanyTabId } from "./companyTabsModel";
import type { OwnershipData } from "./CompanyProfileSection";

export function useCompanySupplementalData({
  ticker,
  activeTab,
  language,
}: {
  ticker: string;
  activeTab: CompanyTabId;
  language: Language;
}) {
  const [profileSubTab, setProfileSubTab] = useState<"main" | "ownership">("main");
  const [ownershipData, setOwnershipData] = useState<OwnershipData | null>(null);
  const [healthScoreData, setHealthScoreData] = useState<HealthScoreData | null>(null);
  const [healthScoreLoading, setHealthScoreLoading] = useState(false);
  const [healthPeriodType, setHealthPeriodType] = useState<"quarterly" | "yearly">("quarterly");
  const [healthYear, setHealthYear] = useState<number | null>(null);
  const [healthPeriod, setHealthPeriod] = useState<string | null>(null);
  const [availableHealthPeriods, setAvailableHealthPeriods] = useState<{ year: number; period: string }[]>([]);
  const [viewportHeight, setViewportHeight] = useState(900);

  useEffect(() => {
    if (typeof window === "undefined") return;

    const updateViewportHeight = () => setViewportHeight(window.innerHeight);
    updateViewportHeight();
    window.addEventListener("resize", updateViewportHeight);

    return () => window.removeEventListener("resize", updateViewportHeight);
  }, []);

  useEffect(() => {
    const fetchOwnershipData = async () => {
      if (!ticker || activeTab !== "profile") return;
      try {
        const response = await fetch(buildApiUrl(`/companies/${ticker}/ownership-data/`));
        if (response.ok) {
          const data = await response.json();
          setOwnershipData(data);
        }
      } catch (err) {
        console.error("Error fetching ownership data:", err);
      }
    };
    fetchOwnershipData();
  }, [ticker, activeTab]);

  useEffect(() => {
    const fetchPeriods = async () => {
      if (!ticker || activeTab !== "health") return;
      try {
        const params = new URLSearchParams({ period_type: healthPeriodType });
        const res = await fetch(buildApiUrl(`/companies/${ticker}/health-score-periods/?${params.toString()}`));
        if (res.ok) {
          const data: { year: number; period: string }[] = await res.json();
          setAvailableHealthPeriods(data);
        }
      } catch {
        // Health periods are optional; the card falls back to latest data.
      }
    };
    fetchPeriods();
  }, [ticker, activeTab, healthPeriodType]);

  useEffect(() => {
    const fetchHealthScoreData = async () => {
      if (!ticker || activeTab !== "health") return;

      try {
        setHealthScoreLoading(true);
        const params = new URLSearchParams({ period_type: healthPeriodType });
        if (healthYear) params.set("year", String(healthYear));
        if (healthPeriod && healthPeriodType === "quarterly") params.set("period", healthPeriod);
        const response = await fetch(buildApiUrl(`/companies/${ticker}/health-score/?${params.toString()}`));
        if (response.ok) {
          const data = await response.json();
          setHealthScoreData(data);
        } else {
          setHealthScoreData(null);
        }
      } catch (err) {
        console.error("Error fetching health score:", err);
        setHealthScoreData(null);
      } finally {
        setHealthScoreLoading(false);
      }
    };

    fetchHealthScoreData();
  }, [ticker, activeTab, healthPeriodType, healthYear, healthPeriod]);

  const formatHealthPeriodOption = (year: number, period: string) => {
    if (language === "cn" || language === "tw") return `${year}年第${period[1]}季度`;
    return `${period} ${year}`;
  };

  return {
    profileSubTab,
    setProfileSubTab,
    ownershipData,
    healthScoreData,
    healthScoreLoading,
    healthPeriodType,
    setHealthPeriodType,
    healthYear,
    setHealthYear,
    healthPeriod,
    setHealthPeriod,
    availableHealthPeriods,
    viewportHeight,
    formatHealthPeriodOption,
  };
}
