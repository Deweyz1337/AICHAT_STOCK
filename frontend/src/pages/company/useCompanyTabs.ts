import { useState } from "react";

import { COMPANY_TABS, type CompanyTabId } from "./companyTabsModel";

export function useCompanyTabs(initialTab: CompanyTabId = "chart") {
  const [activeTab, setActiveTab] = useState<CompanyTabId>(initialTab);

  return { tabs: COMPANY_TABS, activeTab, setActiveTab };
}
