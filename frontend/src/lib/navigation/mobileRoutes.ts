export type MarketView = "market";
export type MobileMainTab = MarketView | "screener" | "company" | "more" | null;

/** Destinations reached via the More sheet (not primary bottom tabs). */
const MORE_PATHS = new Set([
  "/statistics",
  "/macro",
  "/snapshot",
  "/policy",
  "/about",
  "/profile",
  "/login",
  "/register",
  "/ai",
  "/chart",
]);

export function getMarketViewFromSearch(search: string): MarketView | null {
  const view = new URLSearchParams(search).get("view");
  return view === "market" ? view : null;
}

export function marketHref(view: MarketView): string {
  return `/market?view=${view}`;
}

export function companyHref(lastViewedTicker: string | null | undefined): string {
  const ticker = (lastViewedTicker || "FPT").trim().toUpperCase() || "FPT";
  return `/stocks/${ticker}`;
}

export function chartHref(lastViewedTicker: string | null | undefined): string {
  const ticker = (lastViewedTicker || "").trim().toUpperCase();
  return ticker ? `/chart/${ticker}` : "/chart";
}

export function getMobileMainTab(pathname: string, search: string): MobileMainTab {
  if (pathname === "/market" || pathname === "/") {
    return getMarketViewFromSearch(search) ?? "market";
  }
  if (pathname === "/screener") return "screener";
  if (pathname.startsWith("/stocks/")) return "company";
  if (pathname === "/chart" || pathname.startsWith("/chart/")) return "more";
  if (pathname === "/ai" || pathname.startsWith("/ai/")) return "more";
  if (MORE_PATHS.has(pathname)) return "more";
  return null;
}
