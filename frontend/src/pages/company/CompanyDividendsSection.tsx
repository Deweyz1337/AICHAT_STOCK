import { CompanyDividendsTab } from "../../components/company/tabs/CompanyDividendsTab";

export function CompanyDividendsSection({
  ticker,
  locale,
}: {
  ticker: string;
  locale: string;
}) {
  return <CompanyDividendsTab ticker={ticker} locale={locale} />;
}
