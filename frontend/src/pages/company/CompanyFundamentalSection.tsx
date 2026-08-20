import { FundamentalTab } from "../../components/company/FundamentalTab";

export function CompanyFundamentalSection({ ticker }: { ticker: string }) {
  return <FundamentalTab ticker={ticker} />;
}
