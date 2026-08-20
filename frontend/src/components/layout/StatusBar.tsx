import { useEffect, useState } from "react";
import { useLanguageStore, t } from "../../lib/store/languageStore";

interface StatusBarProps {
    className?: string;
    totalStocks?: number;
    upCount?: number;
    downCount?: number;
    flatCount?: number;
}

/**
 * Desktop chrome footer. Always shows left-side status so the bar reads as
 * intentional UI (not an empty black strip blending into page background).
 */
export function StatusBar({
    className = "",
    totalStocks,
    upCount,
    downCount,
    flatCount,
}: StatusBarProps) {
    const language = useLanguageStore((state) => state.language);
    const [timestamp, setTimestamp] = useState(() => formatTimestamp(new Date()));

    useEffect(() => {
        const interval = setInterval(() => {
            setTimestamp(formatTimestamp(new Date()));
        }, 60_000);
        return () => clearInterval(interval);
    }, []);

    return (
        <footer
            className={`h-[28px] shrink-0 border-t border-[#2a2a2a] bg-[#0c0f0f] items-center justify-between px-4 ${className}`}
        >
            <div className="flex min-w-0 items-center gap-3 font-data-secondary text-[#d5c4ab]">
                <span className="flex items-center gap-1.5 text-[#e2e2e2]">
                    <span className="inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-[#00c853]" aria-hidden />
                    {t("status.connected", language) || "Connected"}
                </span>
                <span className="hidden sm:inline">
                    {t("status.dataClaw", language) || "Data: CLAW"}
                </span>
                {totalStocks !== undefined && (
                    <span>
                        Total: <span className="text-[#e2e2e2]">{totalStocks}</span>
                    </span>
                )}
                {upCount !== undefined && (
                    <span className="flex items-center gap-1">
                        <span className="h-1.5 w-1.5 rounded-full bg-[#ff3b30]" />
                        <span className="text-[#ff3b30]">{upCount}</span>
                    </span>
                )}
                {downCount !== undefined && (
                    <span className="flex items-center gap-1">
                        <span className="h-1.5 w-1.5 rounded-full bg-[#00c853]" />
                        <span className="text-[#00c853]">{downCount}</span>
                    </span>
                )}
                {flatCount !== undefined && (
                    <span className="flex items-center gap-1">
                        <span className="h-1.5 w-1.5 rounded-full bg-[#d5c4ab]" />
                        <span className="text-[#d5c4ab]">{flatCount}</span>
                    </span>
                )}
            </div>

            <div className="shrink-0 font-data-secondary text-[#d5c4ab]">{timestamp}</div>
        </footer>
    );
}

function formatTimestamp(date: Date): string {
    const pad = (n: number) => n.toString().padStart(2, "0");
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
