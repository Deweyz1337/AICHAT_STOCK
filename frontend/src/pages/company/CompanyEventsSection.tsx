import { CompanyCorporateEventsTab } from "../../components/company/tabs/CompanyCorporateEventsTab";

export function CompanyEventsSection({ ticker }: { ticker: string }) {
  return <CompanyCorporateEventsTab ticker={ticker} />;
}
