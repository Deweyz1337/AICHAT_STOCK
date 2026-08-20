import { useMemo, useState } from "react";
import { useLanguageStore, t } from "../lib/store/languageStore";
import { useMacroPeriods } from "../lib/hooks/useMacroHeatmap";
import { AlertTriangle, ChevronLeft, ChevronRight } from "lucide-react";

const PERIOD_WINDOW_SIZE = 7;
const LATEST_PERIOD = '2026-04';

interface IndicatorGroup {
    nameKey: string;
    indicators: {
        code: string;
        label: Record<'vi' | 'en' | 'cn' | 'tw', string>;
        unit: string;
    }[];
}

const INDICATOR_GROUPS: IndicatorGroup[] = [
    {
        nameKey: 'macro.group.growth',
        indicators: [
            { code: 'yoy_real_gdp_total', label: { vi: 'Tăng trưởng GDP thực (YoY)', en: 'Real GDP YoY', cn: '实际GDP同比', tw: '實際GDP同比' }, unit: '%' },
            { code: 'yoy_rt_total', label: { vi: 'Tăng trưởng bán lẻ (YoY)', en: 'Retail Sales YoY', cn: '社会消费品零售总额同比', tw: '社會消費品零售總額同比' }, unit: '%' },
            { code: 'yoy_exp_total', label: { vi: 'Tăng trưởng xuất khẩu (YoY)', en: 'Exports YoY', cn: '出口总额同比', tw: '出口總額同比' }, unit: '%' },
            { code: 'yoy_imp_total', label: { vi: 'Tăng trưởng nhập khẩu (YoY)', en: 'Imports YoY', cn: '进口总额同比', tw: '進口總額同比' }, unit: '%' },
            { code: 'yoy_iip_all', label: { vi: 'Chỉ số SX công nghiệp (YoY)', en: 'IIP YoY', cn: '工业生产指数同比', tw: '工業生產指數同比' }, unit: '%' },
            { code: 'pmi', label: { vi: 'PMI', en: 'PMI', cn: 'PMI', tw: 'PMI' }, unit: 'index' },
        ]
    },
    {
        nameKey: 'macro.group.inflation',
        indicators: [
            { code: 'cpi_mom', label: { vi: 'CPI (MoM)', en: 'CPI MoM', cn: 'CPI环比', tw: 'CPI環比' }, unit: '%' },
            { code: 'cpi_yoy', label: { vi: 'CPI (YoY)', en: 'CPI YoY', cn: 'CPI同比', tw: 'CPI同比' }, unit: '%' },
            { code: 'cpi_core_yoy', label: { vi: 'Core CPI (YoY)', en: 'Core CPI YoY', cn: '核心CPI同比', tw: '核心CPI同比' }, unit: '%' },
        ]
    },
    {
        nameKey: 'macro.group.trade',
        indicators: [
            { code: 'yoy_int_visitors', label: { vi: 'Khách quốc tế (YoY)', en: 'International Visitors YoY', cn: '国际游客同比', tw: '國際遊客同比' }, unit: '%' },
            { code: 'yoy_fdi_disbursement', label: { vi: 'FDI thực hiện (YoY)', en: 'FDI Disbursement YoY', cn: '实际利用外资同比', tw: '實際利用外資同比' }, unit: '%' },
            { code: 'public_invest_cap_yoy', label: { vi: 'Vốn đầu tư NSNN (YoY)', en: 'Public Investment YoY', cn: '国家预算投资资金同比', tw: '國家預算投資資金同比' }, unit: '%' },
            { code: 'social_investment_yoy', label: { vi: 'Vốn đầu tư toàn XH (YoY)', en: 'Social Investment YoY', cn: '全社会投资资金同比', tw: '全社會投資資金同比' }, unit: '%' },
        ]
    },
    {
        nameKey: 'macro.group.monetary',
        indicators: [
            { code: 'credit_outstanding', label: { vi: 'Tín dụng (YoY)', en: 'Credit Outstanding', cn: '信贷余额同比', tw: '信貸餘額同比' }, unit: '%' },
            { code: 'm2', label: { vi: 'M2 (YoY)', en: 'M2 YoY', cn: 'M2同比', tw: 'M2同比' }, unit: '%' },
            { code: 'term_on', label: { vi: 'Lãi suất liên NH (ON)', en: 'Interbank Rate O/N', cn: '银行间拆借利率隔夜', tw: '銀行間拆借利率隔夜' }, unit: '%' },
            { code: 'fx_ban_vnd_usd_vcb', label: { vi: 'Tỷ giá bán USD (VCB)', en: 'USD Sell Rate (VCB)', cn: '美元卖出价 (VCB)', tw: '美元賣出價 (VCB)' }, unit: 'VND/USD' },
            { code: 'fx_ban_vnd_usd_free_market', label: { vi: 'Tỷ giá bán USD (tự do)', en: 'USD Sell Rate (Free Market)', cn: '美元卖出价 (自由市场)', tw: '美元賣出價 (自由市場)' }, unit: 'VND/USD' },
        ]
    }
];

function getHeatmapClass(code: string, value: number | null | undefined): string {
    if (value === null || value === undefined) return "hm-n";

    const c = code.toLowerCase();
    let val = value;
    const isPercent = c.includes("yoy") || c.includes("mom") || c.includes("rate") || c.includes("term_") || c.includes("rt_") || c.includes("exp_") || c.includes("imp_") || c.includes("visitors") || c.includes("disbursement") || c.includes("invest") || c.includes("credit") || c.includes("m2");

    if (isPercent && Math.abs(val) < 1.0) {
        val = val * 100;
    }

    // CPI / Prices
    if (c.includes("cpi") || c.includes("inflation") || c.includes("price")) {
        if (c.includes("mom")) {
            if (val <= 0.2) return "hm-g2";
            if (val <= 0.8) return "hm-a1";
            if (val <= 1.25) return "hm-r2";
            return "hm-r3";
        } else { // YoY or core
            if (val <= 2.8) return "hm-g2";
            if (val <= 3.8) return "hm-a1";
            if (val <= 4.8) return "hm-r2";
            return "hm-r3";
        }
    }

    // Rates (ON, 1Y Term etc)
    if (c.includes("term_on") || c.includes("term_1y") || c.includes("rate")) {
        if (val <= 4.8) return "hm-g2";
        if (val <= 6.0) return "hm-a2";
        return "hm-r3";
    }

    // Higher USD/VND sell rates indicate stronger FX pressure, so high is bad.
    if (c.includes("fx_ban_vnd_usd")) {
        if (val <= 25000) return "hm-g2";
        if (val <= 26000) return "hm-a1";
        if (val <= 27000) return "hm-r2";
        return "hm-r3";
    }

    // Default growth rate logic (e.g. GDP, Retail Sales, Export, Import, PMI, IIP, Credit, M2).
    // Higher is good. This project uses the Chinese market convention: red is good, green is bad.
    if (c.includes("pmi")) {
        if (val < 48) return "hm-r3";
        if (val < 49.5) return "hm-r2";
        if (val < 50) return "hm-r1";
        if (val === 50) return "hm-0";
        if (val <= 52.5) return "hm-g1";
        if (val <= 54.5) return "hm-g2";
        return "hm-g3";
    }

    if (val < 0) {
        if (val < -5) return "hm-r3";
        if (val < -2) return "hm-r2";
        return "hm-r1";
    }
    if (val === 0) return "hm-0";
    if (val < 5) return "hm-g1";
    if (val < 15) return "hm-g2";
    return "hm-g3";
}

function formatPeriod(period: string, language: 'vi' | 'en' | 'cn' | 'tw'): string {
    const parts = period.split('-');
    if (parts.length !== 2) return period;
    const year = parts[0];
    const month = parts[1];
    const monthsVi = ['T1', 'T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'T8', 'T9', 'T10', 'T11', 'T12'];
    // Wait, the index of monthsEn in the mock up are actually:
    // OCT 2025 (10), NOV 2025 (11), DEC 2025 (12), JAN 2026 (01), FEB 2026 (02), MAR 2026 (03), APR 2026 (04)
    // Let's make it standard:
    const standardEn = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];
    const idx = parseInt(month, 10) - 1;
    if (idx < 0 || idx > 11) return period;
    if (language === 'vi') return `${monthsVi[idx]}/${year}`;
    if (language === 'en') return `${standardEn[idx]} ${year}`;
    return `${year}年${idx + 1}月`;
}

function shiftMonth(period: string, delta: number): string {
    const [year, month] = period.split('-').map(Number);
    const date = new Date(Date.UTC(year, month - 1 + delta, 1));
    const shiftedYear = date.getUTCFullYear();
    const shiftedMonth = String(date.getUTCMonth() + 1).padStart(2, '0');
    return `${shiftedYear}-${shiftedMonth}`;
}

function buildPeriodWindow(endPeriod: string): string[] {
    return Array.from({ length: PERIOD_WINDOW_SIZE }, (_, index) =>
        shiftMonth(endPeriod, index - PERIOD_WINDOW_SIZE + 1),
    );
}

function formatDisplayValue(code: string, value: number | null | undefined): string {
    if (value === null || value === undefined) return "—";
    const c = code.toLowerCase();
    const isPercent = c.includes("yoy") || c.includes("mom") || c.includes("rate") || c.includes("term_") || c.includes("rt_") || c.includes("exp_") || c.includes("imp_") || c.includes("visitors") || c.includes("disbursement") || c.includes("invest") || c.includes("credit") || c.includes("m2");

    let val = value;
    if (isPercent && Math.abs(val) < 1.0) {
        val = val * 100;
    }

    const formatted = val.toLocaleString(undefined, {
        minimumFractionDigits: 0,
        maximumFractionDigits: 2,
    });

    return isPercent ? `${formatted}%` : formatted;
}

export default function MacroPage() {
    const language = useLanguageStore((state) => state.language);
    const [windowEndPeriod, setWindowEndPeriod] = useState(LATEST_PERIOD);
    const periods = useMemo(() => buildPeriodWindow(windowEndPeriod), [windowEndPeriod]);
    const canMoveForward = windowEndPeriod < LATEST_PERIOD;
    const queryResults = useMacroPeriods(periods);

    const isLoading = queryResults.some((q) => q.isLoading);
    const isAllError = queryResults.every((q) => q.isError);

    // Build data map: dataMap[code][period] = value
    const dataMap: Record<string, Record<string, number | null>> = {};
    queryResults.forEach((q, idx) => {
        const period = periods[idx];
        if (q.data?.groups) {
            q.data.groups.forEach((group) => {
                group.items.forEach((item) => {
                    if (!dataMap[item.code]) {
                        dataMap[item.code] = {};
                    }
                    dataMap[item.code][period] = typeof item.value === 'number' ? item.value : null;
                });
            });
        }
    });

    return (
        <main className="flex min-h-0 flex-1 flex-col overflow-hidden bg-[#0a0a0a]">
            {/* Title bar */}
            <div className="flex items-center justify-between px-padding-md py-[4px] border-b border-grid-line bg-[#0c0c0c] shrink-0">
                <div className="flex items-center gap-3">
                    <span className="font-heading-md text-heading-md text-primary-container uppercase tracking-wide">
                        {t("macro.pageTitle", language)}
                    </span>
                    <span className="font-data-secondary text-data-secondary text-on-surface-variant">YoY & MoM</span>
                    <div className="flex items-center gap-1">
                        <button
                            type="button"
                            onClick={() => setWindowEndPeriod((current) => shiftMonth(current, -PERIOD_WINDOW_SIZE))}
                            className="h-6 w-6 border border-[#2a2a2a] bg-[#111111] text-[#d5c4ab] hover:border-[#ffb800] hover:text-[#ffb800] disabled:cursor-not-allowed disabled:opacity-40"
                            title={t("macro.previousWindow", language)}
                            aria-label={t("macro.previousWindow", language)}
                        >
                            <ChevronLeft className="mx-auto h-3.5 w-3.5" />
                        </button>
                        <span className="font-data-secondary text-[10px] text-[#d5c4ab] min-w-[116px] text-center">
                            {formatPeriod(periods[0], language)} - {formatPeriod(periods[periods.length - 1], language)}
                        </span>
                        <button
                            type="button"
                            onClick={() => setWindowEndPeriod((current) => {
                                const next = shiftMonth(current, PERIOD_WINDOW_SIZE);
                                return next > LATEST_PERIOD ? LATEST_PERIOD : next;
                            })}
                            disabled={!canMoveForward}
                            className="h-6 w-6 border border-[#2a2a2a] bg-[#111111] text-[#d5c4ab] hover:border-[#ffb800] hover:text-[#ffb800] disabled:cursor-not-allowed disabled:opacity-40"
                            title={t("macro.nextWindow", language)}
                            aria-label={t("macro.nextWindow", language)}
                        >
                            <ChevronRight className="mx-auto h-3.5 w-3.5" />
                        </button>
                    </div>
                </div>
                <div className="hidden md:flex items-center gap-2 font-data-secondary text-data-secondary">
                    <div className="flex items-center gap-1">
                        <div className="w-3 h-3 rounded-sm" style={{ background: "#071d0f", border: "1px solid #2a2a2a" }} />
                        <span className="text-[10px] text-on-surface-variant">{t("macro.legend.low", language)}</span>
                    </div>
                    <div className="flex items-center gap-1">
                        <div className="w-3 h-3 rounded-sm" style={{ background: "#181407", border: "1px solid #2a2a2a" }} />
                        <span className="text-[10px] text-on-surface-variant">{t("macro.legend.mid", language)}</span>
                    </div>
                    <div className="flex items-center gap-1">
                        <div className="w-3 h-3 rounded-sm" style={{ background: "#1d0d0d", border: "1px solid #2a2a2a" }} />
                        <span className="text-[10px] text-on-surface-variant">{t("macro.legend.high", language)}</span>
                    </div>
                </div>
            </div>

            {/* Content Area */}
            <div className="flex-1 overflow-auto">
                {isLoading ? (
                    <div className="flex flex-col items-center justify-center py-20">
                        <div className="animate-spin h-8 w-8 border-2 border-primary border-t-transparent rounded-full" />
                        <p className="text-sm text-muted-foreground mt-3">{t("action.loading", language)}</p>
                    </div>
                ) : isAllError ? (
                    <div className="flex flex-col items-center justify-center py-20 text-center px-4">
                        <AlertTriangle className="w-10 h-10 text-destructive mb-3" />
                        <p className="text-sm text-destructive">{t("macro.loadError", language)}</p>
                    </div>
                ) : (
                    <>
                        {/* ===== DESKTOP HEATMAP TABLE ===== */}
                        <div className="hidden md:block overflow-auto">
                            <table className="hm-table">
                                <thead>
                                    <tr>
                                        <th>{t("macro.indicator", language)}</th>
                                        {periods.map((period) => (
                                            <th key={period}>{formatPeriod(period, language)}</th>
                                        ))}
                                    </tr>
                                </thead>
                                <tbody>
                                    {INDICATOR_GROUPS.map((group, groupIdx) =>
                                        group.indicators.map((ind, indIdx) => {
                                            const isFirstOfGroup = indIdx === 0;
                                            const rowClass = isFirstOfGroup && groupIdx > 0 ? "hm-group-sep" : "";
                                            return (
                                                <tr key={ind.code} className={rowClass}>
                                                    <td>{ind.label[language]}</td>
                                                    {periods.map((period) => {
                                                        const val = dataMap[ind.code]?.[period];
                                                        const cellClass = getHeatmapClass(ind.code, val);
                                                        return (
                                                            <td key={period} className={cellClass}>
                                                                {formatDisplayValue(ind.code, val)}
                                                            </td>
                                                        );
                                                    })}
                                                </tr>
                                            );
                                        })
                                    )}
                                </tbody>
                            </table>
                        </div>

                        {/* ===== MOBILE HEATMAP CARDS ===== */}
                        <div className="md:hidden space-y-2 p-2">
                            {INDICATOR_GROUPS.map((group) => (
                                <div key={group.nameKey} className="border border-grid-line bg-[#111111]">
                                    <div className="h-[24px] bg-[#141414] px-2 flex items-center justify-between border-b border-grid-line">
                                        <span className="font-heading-md text-[11px] text-primary uppercase tracking-wider">
                                            {t(group.nameKey, language)}
                                        </span>
                                        <span className="font-data-secondary text-[9px] text-on-surface-variant">
                                            {formatPeriod(periods[0], language)} → {formatPeriod(periods[periods.length - 1], language)}
                                        </span>
                                    </div>
                                    <div className="divide-y divide-grid-line">
                                        {group.indicators.map((ind) => (
                                            <div key={ind.code} className="px-2 py-1.5">
                                                <div className="font-label-md text-[11px] text-on-surface mb-1">
                                                    {ind.label[language]}
                                                </div>
                                                <div className="flex gap-[2px]">
                                                    {periods.map((period) => {
                                                        const val = dataMap[ind.code]?.[period];
                                                        const cellClass = getHeatmapClass(ind.code, val);
                                                        return (
                                                            <div
                                                                key={period}
                                                                className={`flex-1 h-[28px] flex items-center justify-center text-[10px] ${cellClass}`}
                                                                title={formatPeriod(period, language)}
                                                            >
                                                                {formatDisplayValue(ind.code, val)}
                                                            </div>
                                                        );
                                                    })}
                                                </div>
                                            </div>
                                        ))}
                                    </div>
                                </div>
                            ))}
                        </div>
                    </>
                )}
            </div>
        </main>
    );
}
