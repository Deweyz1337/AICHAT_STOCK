import { useState } from "react";
import { useLocation, Link } from "react-router-dom";
import {
    BarChart3,
    Building2,
    Menu,
    SlidersHorizontal,
} from "lucide-react";
import { useLanguageStore, t } from "../../lib/store/languageStore";
import { useRecentStore } from "../../lib/store/recentStore";
import {
    companyHref,
    getMobileMainTab,
    marketHref,
    type MobileMainTab,
} from "../../lib/navigation/mobileRoutes";
import { MobileMoreSheet } from "./MobileMoreSheet";

interface MobileBottomTabsProps {
    className?: string;
}

export function MobileBottomTabs({ className = "" }: MobileBottomTabsProps) {
    const location = useLocation();
    const language = useLanguageStore((state) => state.language);
    const lastViewedTicker = useRecentStore((state) => state.lastViewedTicker);
    const [isMoreOpen, setIsMoreOpen] = useState(false);
    const activeTab = getMobileMainTab(location.pathname, location.search);

    const linkTabs: Array<{
        id: Exclude<MobileMainTab, "more" | null>;
        to: string;
        label: string;
        icon: typeof BarChart3;
    }> = [
        {
            id: "market",
            to: marketHref("market"),
            label: t("nav.market", language) || "Market",
            icon: BarChart3,
        },
        {
            id: "screener",
            to: "/screener",
            label: t("nav.screener", language) || "Screener",
            icon: SlidersHorizontal,
        },
        {
            id: "company",
            to: companyHref(lastViewedTicker),
            label: t("nav.company", language) || "Company",
            icon: Building2,
        },
    ];

    return (
        <>
            <nav
                role="navigation"
                aria-label="Main navigation"
                className={`z-40 border-t border-[#2a2a2a] bg-[#0c0f0f] pb-safe ${className}`}
                style={{ minHeight: 64 }}
            >
                <div className="flex h-16 items-center justify-around">
                    {linkTabs.map((tab) => {
                        const Icon = tab.icon;
                        const isActive = activeTab === tab.id;
                        return (
                            <Link
                                key={tab.id}
                                to={tab.to}
                                aria-current={isActive ? "page" : undefined}
                                className={`mobile-touch-target flex flex-1 flex-col items-center justify-center gap-0.5 transition-colors ${
                                    isActive
                                        ? "text-[#ffb800]"
                                        : "text-[#d5c4ab] active:text-[#e2e2e2]"
                                }`}
                            >
                                <Icon className="h-5 w-5" />
                                <span className="text-mobile-tab font-medium leading-tight">
                                    {tab.label}
                                </span>
                            </Link>
                        );
                    })}
                    <button
                        type="button"
                        className={`mobile-touch-target flex flex-1 flex-col items-center justify-center gap-0.5 transition-colors ${
                            activeTab === "more" || isMoreOpen
                                ? "text-[#ffb800]"
                                : "text-[#d5c4ab] active:text-[#e2e2e2]"
                        }`}
                        aria-expanded={isMoreOpen}
                        aria-controls="mobile-more-sheet"
                        onClick={() => setIsMoreOpen(true)}
                    >
                        <Menu className="h-5 w-5" />
                        <span className="text-mobile-tab font-medium leading-tight">
                            {t("nav.more", language) || "More"}
                        </span>
                    </button>
                </div>
            </nav>
            <MobileMoreSheet open={isMoreOpen} onOpenChange={setIsMoreOpen} />
        </>
    );
}
