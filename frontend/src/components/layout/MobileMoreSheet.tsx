import { Link } from "react-router-dom";
import {
    Bot,
    CandlestickChart,
    Globe,
    LayoutGrid,
    PieChart,
    ScrollText,
    UserRound,
} from "lucide-react";
import { MobileSheet } from "../ui/mobile/MobileSheet";
import { t, useLanguageStore, type Language } from "../../lib/store/languageStore";
import { useRecentStore } from "../../lib/store/recentStore";
import { chartHref } from "../../lib/navigation/mobileRoutes";

interface MobileMoreSheetProps {
    open: boolean;
    onOpenChange: (open: boolean) => void;
}

function sectionLabel(labelKey: string | undefined, fallback: string, language: Language): string {
    return labelKey ? t(labelKey, language) || fallback : fallback;
}

export function MobileMoreSheet({ open, onOpenChange }: MobileMoreSheetProps) {
    const language = useLanguageStore((state) => state.language);
    const lastViewedTicker = useRecentStore((state) => state.lastViewedTicker);
    const links = [
        {
            to: chartHref(lastViewedTicker),
            labelKey: "nav.chartView",
            fallback: "Chart",
            icon: CandlestickChart,
        },
        {
            to: "/ai",
            labelKey: "nav.aiTools",
            fallback: "AI TOOLS",
            icon: Bot,
        },
        { to: "/statistics", labelKey: "nav.statistics", fallback: "Statistics", icon: PieChart },
        { to: "/macro", labelKey: "nav.macro", fallback: "Macro", icon: Globe },
        { to: "/snapshot", labelKey: "nav.bigSnapshot", fallback: "Big Snapshot", icon: LayoutGrid },
        { to: "/policy", labelKey: "nav.policy", fallback: "Policy", icon: ScrollText },
        { to: "/about", labelKey: "nav.aboutMe", fallback: "About", icon: UserRound },
    ];

    return (
        <MobileSheet
            open={open}
            onOpenChange={onOpenChange}
            title={t("mobile.more.title", language) || "Explore"}
            snapMode="height"
        >
            <nav
                id="mobile-more-sheet"
                aria-label={t("nav.more", language) || "More"}
                className="grid grid-cols-2 gap-2"
            >
                {links.map((item) => {
                    const Icon = item.icon;
                    return (
                        <Link
                            key={item.to}
                            to={item.to}
                            onClick={() => onOpenChange(false)}
                            className="mobile-touch-target flex items-center gap-2 border border-[#2a2a2a] bg-[#0c0f0f] px-3 py-3 text-sm font-semibold text-[#e2e2e2] active:border-[#ffb800] active:text-[#ffb800]"
                        >
                            <Icon className="h-4 w-4 shrink-0" />
                            <span className="min-w-0 truncate">
                                {sectionLabel(item.labelKey, item.fallback, language)}
                            </span>
                        </Link>
                    );
                })}
            </nav>
        </MobileSheet>
    );
}
