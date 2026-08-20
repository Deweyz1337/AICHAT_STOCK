import type { ThemeBasket } from "./types";

export const THEME_BASKETS: ThemeBasket[] = [
    {
        id: "ftse_eligible_2026_watchlist",
        labelKey: "theme.basket.ftseEligible2026",
        source: "FTSE/LSEG public updates and Vietnam market coverage",
        asOf: "2026-07-05",
        updatePolicy: "Review after FTSE publishes September 2026 review list.",
        tickers: [
            "VIC", "HPG", "VHM", "FPT", "MSN", "SSI", "VNM", "STB", "VCB", "VJC",
            "VRE", "VIX", "NVL", "VCI", "SHB", "GEX", "VND", "KBC", "KDH", "BID",
            "DGC", "BSR", "GEE", "SAB", "DPM", "HUT", "DIG", "EIB", "DXG", "PDR",
            "FRT", "KDC",
        ],
    },
    {
        id: "vietnam_listed_banks_liquid",
        labelKey: "theme.basket.banksLiquid",
        source: "Curated listed bank liquidity basket",
        asOf: "2026-07-05",
        updatePolicy: "Review quarterly or when bank listing universe changes.",
        tickers: ["VCB", "BID", "CTG", "TCB", "MBB", "ACB", "VPB", "HDB", "STB", "TPB", "VIB", "SHB", "SSB", "LPB"],
    },
    {
        id: "vietnam_securities_liquid",
        labelKey: "theme.basket.securitiesLiquid",
        source: "Curated listed brokerage liquidity basket",
        asOf: "2026-07-05",
        updatePolicy: "Review quarterly or when brokerage liquidity leadership changes.",
        tickers: ["SSI", "VND", "VCI", "HCM", "SHS", "MBS", "FTS", "BSI", "CTS", "VIX"],
    },
    {
        id: "public_investment_contractors",
        labelKey: "theme.basket.publicInvestmentContractors",
        source: "Curated public investment contractor basket",
        asOf: "2026-07-05",
        updatePolicy: "Review semi-annually or when project exposure changes materially.",
        tickers: ["VCG", "HHV", "CII", "LCG", "FCN", "C4G", "HUT", "CTI"],
    },
    {
        id: "construction_materials",
        labelKey: "theme.basket.constructionMaterials",
        source: "Curated construction materials basket",
        asOf: "2026-07-05",
        updatePolicy: "Review semi-annually.",
        tickers: ["HPG", "HSG", "NKG", "HT1", "BCC", "BMP", "DHA", "KSB", "VLB"],
    },
    {
        id: "industrial_parks",
        labelKey: "theme.basket.industrialParks",
        source: "Curated industrial park basket",
        asOf: "2026-07-05",
        updatePolicy: "Review semi-annually or when land-bank disclosure changes materially.",
        tickers: ["KBC", "BCM", "IDC", "SZC", "SIP", "VGC", "LHG", "NTC", "TIP", "PHR"],
    },
    {
        id: "ports_logistics",
        labelKey: "theme.basket.portsLogistics",
        source: "Curated ports and logistics basket",
        asOf: "2026-07-05",
        updatePolicy: "Review semi-annually.",
        tickers: ["GMD", "HAH", "VSC", "SCS", "DVP", "PVT", "VTP"],
    },
    {
        id: "industrial_support",
        labelKey: "theme.basket.industrialSupport",
        source: "Curated industrial support infrastructure basket",
        asOf: "2026-07-05",
        updatePolicy: "Review semi-annually.",
        tickers: ["REE", "POW", "NT2", "PC1", "TV2", "BWE", "TDM"],
    },
    {
        id: "domestic_consumption",
        labelKey: "theme.basket.domesticConsumption",
        source: "Curated domestic consumption basket",
        asOf: "2026-07-05",
        updatePolicy: "Review quarterly.",
        tickers: ["MWG", "FRT", "PNJ", "MSN", "VNM", "SAB", "KDC", "MCH", "QNS", "DGW", "PET", "IMP", "DHG"],
    },
    {
        id: "electrical_equipment_grid",
        labelKey: "theme.basket.electricalEquipmentGrid",
        source: "Curated electrical equipment and grid construction basket",
        asOf: "2026-07-05",
        updatePolicy: "Review semi-annually.",
        tickers: ["GEE", "PC1", "TV2", "REE", "SAM"],
    },
    {
        id: "stable_power",
        labelKey: "theme.basket.stablePower",
        source: "Curated stable power generation basket",
        asOf: "2026-07-05",
        updatePolicy: "Review semi-annually.",
        tickers: ["POW", "NT2", "QTP", "PPC", "VSH", "SBA"],
    },
    {
        id: "selective_renewables",
        labelKey: "theme.basket.selectiveRenewables",
        source: "Curated selective renewables basket",
        asOf: "2026-07-05",
        updatePolicy: "Review semi-annually.",
        tickers: ["GEG", "HDG", "BCG", "TTA"],
    },
];

export const BASKETS_BY_ID = new Map(THEME_BASKETS.map((basket) => [basket.id, basket]));

export function getThemeBasket(id: string): ThemeBasket | undefined {
    return BASKETS_BY_ID.get(id);
}

export function getBasketTickers(ids: string[] = []): string[] {
    return Array.from(new Set(ids.flatMap((id) => getThemeBasket(id)?.tickers ?? []))).sort();
}
