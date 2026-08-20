import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { Search, X } from "lucide-react";
import { useRecentStore } from "../../lib/store/recentStore";
import { t, useLanguageStore } from "../../lib/store/languageStore";

interface MobileSearchOverlayProps {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    /** Always navigates to company page for a ticker. */
    mode?: "navigate";
}

export function MobileSearchOverlay({
    open,
    onOpenChange,
}: MobileSearchOverlayProps) {
    const navigate = useNavigate();
    const language = useLanguageStore((state) => state.language);
    const recentTickers = useRecentStore((state) => state.recentTickers);
    const lastViewedTicker = useRecentStore((state) => state.lastViewedTicker);
    const setLastViewedTicker = useRecentStore((state) => state.setLastViewedTicker);
    const [inputValue, setInputValue] = useState("");
    const inputRef = useRef<HTMLInputElement | null>(null);

    const recentList =
        recentTickers.length > 0
            ? recentTickers
            : lastViewedTicker
              ? [lastViewedTicker]
              : [];

    useEffect(() => {
        if (!open) return;
        const frame = window.requestAnimationFrame(() => inputRef.current?.focus());
        return () => window.cancelAnimationFrame(frame);
    }, [open]);

    useEffect(() => {
        if (!open) return;
        const onKeyDown = (event: KeyboardEvent) => {
            if (event.key === "Escape") onOpenChange(false);
        };
        document.addEventListener("keydown", onKeyDown);
        return () => document.removeEventListener("keydown", onKeyDown);
    }, [onOpenChange, open]);

    if (!open) return null;

    const submitTicker = (ticker: string) => {
        const term = ticker.trim().toUpperCase();
        if (!term) return;
        setLastViewedTicker(term);
        navigate(`/stocks/${term}`);
        onOpenChange(false);
    };

    const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
        event.preventDefault();
        submitTicker(inputValue);
    };

    return (
        <div className="fixed inset-0 z-[70] bg-[#0a0a0a]/95 text-foreground md:hidden" role="search">
            <div className="flex h-[48px] items-center gap-2 border-b border-[#2a2a2a] bg-[#121414] px-3 pt-safe">
                <form className="relative flex-1" onSubmit={handleSubmit}>
                    <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#d5c4ab]" />
                    <input
                        ref={inputRef}
                        type="search"
                        value={inputValue}
                        onChange={(event) => setInputValue(event.target.value.toUpperCase())}
                        placeholder={t("search.placeholder", language) || "Search..."}
                        className="h-10 w-full border border-[#2a2a2a] bg-[#0f1111] pl-10 pr-3 text-sm text-[#e2e2e2] outline-none focus:border-[#ffb800]"
                    />
                </form>
                <button
                    type="button"
                    className="mobile-touch-target flex items-center justify-center text-[#d5c4ab]"
                    aria-label={t("aria.closeSearch", language)}
                    onClick={() => onOpenChange(false)}
                >
                    <X className="h-5 w-5" />
                </button>
            </div>

            {recentList.length > 0 ? (
                <div className="px-4 py-4">
                    <div className="text-xs font-semibold uppercase text-[#d5c4ab]">
                        {t("mobile.search.recent", language) || "Recent"}
                    </div>
                    <ul className="mt-2 divide-y divide-[#2a2a2a]">
                        {recentList.map((ticker) => (
                            <li key={ticker}>
                                <button
                                    type="button"
                                    className="mobile-touch-target flex w-full items-center justify-between py-2 text-left text-mobile-data-primary text-[#e2e2e2]"
                                    onClick={() => submitTicker(ticker)}
                                >
                                    <span>{ticker}</span>
                                    <Search className="h-4 w-4 text-[#d5c4ab]" />
                                </button>
                            </li>
                        ))}
                    </ul>
                </div>
            ) : null}
        </div>
    );
}
