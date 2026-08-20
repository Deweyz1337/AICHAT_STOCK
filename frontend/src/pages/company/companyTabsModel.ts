export type CompanyTabId =
  | "chart"
  | "fundamentals"
  | "financials"
  | "health"
  | "profile"
  | "dividends"
  | "events";

export interface CompanyTabDefinition {
  id: CompanyTabId;
  label: string;
}

export const COMPANY_TABS: CompanyTabDefinition[] = [
  { id: "chart", label: "Chart" },
  { id: "fundamentals", label: "Fundamentals" },
  { id: "financials", label: "Financials" },
  { id: "health", label: "Health" },
  { id: "profile", label: "Profile" },
  { id: "dividends", label: "Dividends" },
  { id: "events", label: "Events" },
];

export function getCompanyTabById(id: string): CompanyTabDefinition | undefined {
  return COMPANY_TABS.find((tab) => tab.id === id);
}
