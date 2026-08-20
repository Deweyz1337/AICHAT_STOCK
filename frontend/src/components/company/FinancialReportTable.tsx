import React, { useMemo } from 'react';
import { Calculator } from 'lucide-react';
import type { FinancialReport } from '../../lib/hooks/useFinancialReports';
import { useLanguageStore, getLanguageLocale, t } from '../../lib/store/languageStore';

interface FinancialReportTableProps {
    reports: FinancialReport[];
    isLoading?: boolean;
    unitLabel?: string;
}

// Format values to readable format with thousands separator
const formatValue = (value: number | null, locale: string, decimals?: number | null, isPercentage: boolean = false): string => {
    if (value === null || value === undefined) return ' ';

    let formattedValue: string;

    // Default to 2 decimal places if it's a percentage and no decimals specified
    const targetDecimals = (isPercentage && decimals == null) ? 2 : decimals;

    if (targetDecimals != null) {
        formattedValue = value.toLocaleString(locale, {
            minimumFractionDigits: targetDecimals,
            maximumFractionDigits: targetDecimals,
        });
    } else {
        // Format with locale-specific thousands separator.
        formattedValue = value.toLocaleString(locale);
    }

    return isPercentage ? `${formattedValue}%` : formattedValue;
};

const mapCssStyleToken = (raw: string): React.CSSProperties | undefined => {
    const token = raw.replace(/\s+/g, '').toLowerCase();
    if (!token) return undefined;
    switch (token) {
        case 'largeb':
            return { fontWeight: '700', color: '#6366f1' };
        case 'maxb':
            return { fontWeight: '800', color: '#f59e0b', textTransform: 'uppercase', letterSpacing: '0.05em' };
        case 'normalb':
            return { fontWeight: '700', color: 'var(--foreground)' };
        case 'normali':
            return { fontStyle: 'italic', color: 'var(--foreground)' };
        case 'normalbi':
            return { fontWeight: '700', fontStyle: 'italic', color: 'var(--foreground)' };
        case 'normal':
            return { fontWeight: '400', fontStyle: 'normal' };
        default:
            return undefined;
    }
};

const buildFieldStyle = (
    row: MergedRow,
    options: { includeIndent?: boolean } = {}
): React.CSSProperties | undefined => {
    const cssRaw = (row.style || '').trim();
    const includeIndent = options.includeIndent ?? false;

    if (!cssRaw && !row.bold && row.level == null) return undefined;

    const style: React.CSSProperties = {};

    if (cssRaw) {
        if (cssRaw.includes(':')) {
            const css = cssRaw.toLowerCase();
            const colorMatch = css.match(/color\s*:\s*([^;]+)/);
            if (colorMatch) {
                style.color = colorMatch[1].trim();
            }
            const weightMatch = css.match(/font-weight\s*:\s*([^;]+)/);
            if (weightMatch) {
                style.fontWeight = weightMatch[1].trim() as React.CSSProperties['fontWeight'];
            }
            if (css.includes('italic')) {
                style.fontStyle = 'italic';
            }
        } else {
            Object.assign(style, mapCssStyleToken(cssRaw));
        }
    }

    if (!style.fontWeight && row.bold === 1) {
        style.fontWeight = '700';
    }

    if (includeIndent) {
        // Base padding (px-4 = 16px) + Indentation per level
        const basePadding = 8;
        const levelIndent = 8;
        const level = row.level != null ? Math.max(0, Math.min(6, row.level)) : 0;
        style.paddingLeft = `${basePadding + (level * levelIndent)}px`;
    }

    return Object.keys(style).length > 0 ? style : undefined;
};

// Merge values from multiple reports into a single row structure
interface ReportValueItem {
    field_code: string;
    label?: string | null;
    label_en?: string | null;
    label_cn?: string | null;
    label_tw?: string | null;
    unit?: string | null;
    style?: string | null;
    bold?: number | null;
    level?: number | null;
    component?: string | null;
    value?: number | null;
    value_decimals?: number | null;
}

interface MergedRow {
    field_code: string;
    label: string | null;
    label_en: string | null;
    label_cn: string | null;
    label_tw: string | null;
    unit?: string | null;
    style?: string | null;
    bold?: number | null;
    level?: number | null;
    values: (number | null)[];  // Array of values for each period
    valueDecimals: (number | null)[]; // Decimal precision per period (optional)
    units: (string | null)[];
    is_derived?: boolean;
    component?: string | null;
}

// Get localized name based on language
const getLocalizedFieldLabel = (row: MergedRow, language: 'vi' | 'en' | 'cn' | 'tw'): string => {
    switch (language) {
        case 'en':
            return row.label_en || row.label || '';
        case 'cn':
            return row.label_cn || row.label || '';
        case 'tw':
            return row.label_tw || row.label || '';
        case 'vi':
        default:
            return row.label || '';
    }
};

const getFinancialSchemaLabel = (schema: string | undefined, language: 'vi' | 'en' | 'cn' | 'tw'): string => {
    const labels: Record<string, Partial<Record<'vi' | 'en' | 'cn' | 'tw', string>>> = {
        banking: { vi: 'Ngân hàng', cn: '银行', tw: '銀行' },
        securities: { vi: 'Chứng khoán', cn: '证券', tw: '證券' },
        insurance: { vi: 'Bảo hiểm', cn: '保险', tw: '保險' },
        corporate: { vi: 'Công ty chung', cn: '一般企业', tw: '一般企業' },
    };
    return labels[schema || '']?.[language] || schema || '';
};

export function FinancialReportTable({ reports, isLoading }: FinancialReportTableProps) {
    const language = useLanguageStore(state => state.language);
    const locale = getLanguageLocale(language);
    // Use incoming order (already sorted/limited by caller)
    const sortedReports = useMemo(() => reports, [reports]);

    const mergedRows = useMemo(() => {
        if (sortedReports.length === 0) return [];

        const baseReport = sortedReports[0];

        // lấy thứ tự dòng theo báo cáo đầu tiên
        const baseMap = new Map(baseReport.values.map(v => [v.field_code, v]));
        const fieldCodeOrder = baseReport.values.map(v => v.field_code);

        const rowMap = new Map<string, MergedRow>();

        // Init rows theo đúng thứ tự API
        fieldCodeOrder.forEach(fieldCode => {
            const item = baseMap.get(fieldCode);
            rowMap.set(fieldCode, {
                field_code: fieldCode,
                label: item?.label || null,
                label_en: (item as ReportValueItem)?.label_en || null,
                label_cn: (item as ReportValueItem)?.label_cn || null,
                label_tw: (item as ReportValueItem)?.label_tw || null,
                unit: (item as ReportValueItem)?.unit || null,
                style: (item as ReportValueItem)?.style || null,
                bold: (item as ReportValueItem)?.bold ?? null,
                level: (item as ReportValueItem)?.level ?? null,
                component: (item as ReportValueItem)?.component || null,
                values: new Array(sortedReports.length).fill(null),
                valueDecimals: new Array(sortedReports.length).fill(null),
                units: new Array(sortedReports.length).fill(null),
                is_derived: (item as any)?.is_derived || false,
            });
        });

        // Fill values theo periodIndex => value1/value2/value3/value4...
        sortedReports.forEach((report, periodIndex) => {
            report.values.forEach(item => {
                const row = rowMap.get(item.field_code);
                if (!row) return;

                // sử dụng value của chính kỳ đó (đã scale sẵn nếu cần)
                const v = (item as ReportValueItem).value ?? null;
                const vDecimals = (item as ReportValueItem).value_decimals ?? null;
                const unit = (item as ReportValueItem).unit ?? null;
                row.values[periodIndex] = v;
                row.valueDecimals[periodIndex] = vDecimals;
                row.units[periodIndex] = unit;

                if (item.label && !row.label) {
                    row.label = item.label;
                }
                if (unit && !row.unit) {
                    row.unit = unit;
                }
                if (row.style == null && (item as ReportValueItem).style) {
                    row.style = (item as ReportValueItem).style;
                }
                if (row.bold == null && (item as ReportValueItem).bold != null) {
                    row.bold = (item as ReportValueItem).bold;
                }
                if (row.level == null && (item as ReportValueItem).level != null) {
                    row.level = (item as ReportValueItem).level;
                }
                if (row.is_derived === false && (item as any).is_derived === true) {
                    row.is_derived = true;
                }
            });
        });

        return fieldCodeOrder
            .map(id => rowMap.get(id))
            .filter(Boolean)
            .filter(row => row!.values.some(v => v !== null && v !== undefined)) as MergedRow[];
    }, [sortedReports]);


    // Generate column headers (Q1/2025, Q2/2025, etc.)
    const columnHeaders = useMemo(() => {
        return sortedReports.map(r => r.period === 'N' ? `${r.year}` : `${r.period}/${r.year}`);
    }, [sortedReports]);

    if (isLoading) {
        return (
            <div className="animate-pulse space-y-2">
                {[...Array(12)].map((_, i) => (
                    <div key={i} className="h-10 bg-muted rounded" />
                ))}
            </div>
        );
    }

    if (sortedReports.length === 0 || mergedRows.length === 0) {
        return (
            <div className="text-center py-8 text-muted-foreground">
                {t('action.noData', language) || 'No data'}
            </div>
        );
    }

    const reportTitleMap: Record<string, string> = {
        KQKD: 'report.incomeStatement',
        CDKT: 'report.balanceSheet',
        LCTT: 'report.cashFlow',
        CSTC: 'report.financialRatios',
        CTKH: 'report.businessPlan',
    };
    const reportType = sortedReports[0]?.report_type ?? '';
    const reportTitleKey = reportTitleMap[reportType];
    const reportTitle = reportTitleKey
        ? (t(reportTitleKey, language) || 'Report')
        : (t('report.indicator', language) || 'Indicator');
    const schemaLabel = getFinancialSchemaLabel(sortedReports[0]?.financial_schema, language);

    // Group rows by component name
    const groupedRows: { componentName: string | null; rows: MergedRow[] }[] = [];
    let currentGroup: { componentName: string | null; rows: MergedRow[] } | null = null;

    mergedRows.forEach(row => {
        const compName = row.component || null;
        if (!currentGroup || currentGroup.componentName !== compName) {
            currentGroup = { componentName: compName, rows: [] };
            groupedRows.push(currentGroup);
        }
        currentGroup.rows.push(row);
    });

    const showMetadata = ['KQKD', 'CDKT', 'LCTT'].includes(reportType);

    const getReportTypeLabel = (united: string | null) => {
        if (united === 'HN') return t('report.consolidated', language);
        if (united === 'ĐL' || united === 'CTM') return t('report.standalone', language);
        return '-';
    };

    const getAuditedStatusLabel = (status: string | null) => {
        if (status === 'KT') return t('report.audited', language);
        if (status === 'CKT') return t('report.unaudited', language);
        if (status === 'SX') return t('report.reviewed', language);
        return '-';
    };

    return (
        <div className="space-y-2">
            <div className="overflow-x-auto">
                <table className="w-full text-[10px] sm:text-base border-collapse table-fixed">
                    <thead className="sticky top-0">
                        <tr className="bg-muted/80 border-b border-border">
                            <th className="text-left px-2 sm:px-4 py-2 sm:py-3.5 font-bold text-foreground w-[36%] sm:w-[45%] text-sm sm:text-3xl">
                                <span className="inline-flex flex-wrap items-center gap-2">
                                    <span>{reportTitle}</span>
                                    {schemaLabel && (
                                        <span className="rounded border border-border px-1.5 py-0.5 text-[10px] sm:text-xs font-semibold text-muted-foreground">
                                            {schemaLabel}
                                        </span>
                                    )}
                                </span>
                            </th>
                            {columnHeaders.map((header, i) => (
                                <th key={i} className="text-right px-1 sm:px-4 py-2 sm:py-3.5 font-semibold text-foreground text-[10px] sm:text-base whitespace-nowrap">
                                    {header}
                                </th>
                            ))}
                        </tr>
                    </thead>
                    <tbody>
                        {showMetadata && (
                            <>
                                <tr className="border-b border-border/30">
                                    <td className="px-2 sm:px-4 py-2 sm:py-3 text-muted-foreground text-xs sm:text-base">
                                        {t('report.typeLabel', language) || 'Loại báo cáo'}
                                    </td>
                                    {sortedReports.map((report, i) => (
                                        <td key={`type-${i}`} className="px-2 sm:px-4 py-2 sm:py-3 text-right text-muted-foreground text-[10px] sm:text-base">
                                            {getReportTypeLabel(report.united)}
                                        </td>
                                    ))}
                                </tr>
                                <tr className="border-b border-border/30">
                                    <td className="px-2 sm:px-4 py-2 sm:py-3 text-muted-foreground text-xs sm:text-base">
                                        {t('report.auditedStatusLabel', language) || 'Trạng thái kiểm toán'}
                                    </td>
                                    {sortedReports.map((report, i) => (
                                        <td key={`status-${i}`} className="px-2 sm:px-4 py-2 sm:py-3 text-right text-muted-foreground text-[10px] sm:text-base">
                                            {getAuditedStatusLabel(report.audited_status)}
                                        </td>
                                    ))}
                                </tr>
                            </>
                        )}
                        {groupedRows.map((group, groupIndex) => (
                            <React.Fragment key={`group-${groupIndex}`}>
                                {group.componentName && (
                                    <tr className="bg-background">
                                        <td
                                            colSpan={columnHeaders.length + 1}
                                            className="px-4 py-4 font-bold text-lg text-primary"
                                        >
                                            {group.componentName}
                                        </td>
                                    </tr>
                                )}
                                {group.rows.map((row, index) => (
                                    (() => {
                                        const rowTextStyle = buildFieldStyle(row);
                                        const labelStyle = buildFieldStyle(row, { includeIndent: true });

                                        // Prefer API unit metadata; fall back to labels for older payloads.
                                        const labelLower = (row.label || '').toLowerCase();
                                        const rowUnit = (row.unit || '').trim();
                                        const isPercentage = rowUnit === '%' || labelLower.includes('%') ||
                                            labelLower.includes('tỷ suất') ||
                                            labelLower.includes('biên lợi nhuận') ||
                                            labelLower.includes('tăng trưởng') ||
                                            labelLower.includes('roe') ||
                                            labelLower.includes('roa');

                                        return (
                                            <tr
                                                key={row.field_code}
                                                className={`border-b border-border/30 hover:bg-muted/40 transition-colors ${index % 2 === 0 ? '' : 'bg-muted/10'
                                                    }`}
                                            >
                                                <td
                                                    className="px-2 sm:px-4 py-2 sm:py-3 text-foreground text-xs sm:text-base align-top"
                                                    style={labelStyle}
                                                >
                                                    <div className="leading-tight break-words pr-1">
                                                        <span>{getLocalizedFieldLabel(row, language) || row.field_code}</span>
                                                    </div>
                                                </td>
                                                {row.values.map((value, valueIndex) => (
                                                    <td
                                                        key={valueIndex}
                                                        className="px-2 sm:px-4 py-2 sm:py-3 text-right font-mono text-foreground tabular-nums text-[10px] sm:text-base whitespace-nowrap"
                                                        style={rowTextStyle}
                                                    >
                                                        <div className="flex items-center justify-end">
                                                            <span>{formatValue(value, locale, row.valueDecimals?.[valueIndex], row.units?.[valueIndex] === '%' || isPercentage)}</span>
                                                            {row.is_derived && value !== null && (
                                                                <span title={t('report.derivedTooltip', language) || 'Giá trị này được hệ thống tính toán từ dữ liệu báo cáo tài chính.'}>
                                                                    <Calculator className="ml-1.5 w-3.5 h-3.5 text-muted-foreground cursor-help flex-shrink-0" />
                                                                </span>
                                                            )}
                                                        </div>
                                                    </td>
                                                ))}
                                            </tr>
                                        );
                                    })()
                                ))}
                            </React.Fragment>
                        ))}
                    </tbody>
                </table>
            </div>
        </div>
    );
}

// ============================================
// BCTT Summary Table (3 sections stacked)
// ============================================

interface BCTTSummaryTableProps {
    reportGroups: {
        KQKD: FinancialReport[];
        CDKT: FinancialReport[];
        CSTC: FinancialReport[];
    };
    isLoading?: boolean;
    unitLabel?: string;
}

export function BCTTSummaryTable({ reportGroups, isLoading, unitLabel }: BCTTSummaryTableProps) {
    const language = useLanguageStore(state => state.language);
    if (isLoading) {
        return (
            <div className="animate-pulse space-y-6">
                {[...Array(3)].map((_, i) => (
                    <div key={i} className="h-48 bg-muted rounded-lg" />
                ))}
            </div>
        );
    }

    const sections = [
        { key: 'KQKD', title: t('report.incomeStatement', language) || 'Income Statement', reports: reportGroups.KQKD },
        { key: 'CDKT', title: t('report.balanceSheet', language) || 'Balance Sheet', reports: reportGroups.CDKT },
        { key: 'CSTC', title: t('report.financialRatios', language) || 'Financial Ratios', reports: reportGroups.CSTC },
    ];

    return (
        <div className="space-y-6">
            {sections.map(({ key, title, reports }) => (
                <div key={key} className="bg-card border border-border rounded-lg overflow-hidden">
                    <div className="bg-muted/60 px-4 py-2.5 border-b border-border">
                        <h3 className="font-semibold text-foreground">{title}</h3>
                    </div>
                    {reports && reports.length > 0 ? (
                        <FinancialReportTable
                            reports={reports}
                            unitLabel={unitLabel}
                        />
                    ) : (
                        <div className="p-6 text-center text-muted-foreground text-sm">
                            {t('action.noData', language) || 'No data'}
                        </div>
                    )}
                </div>
            ))}
        </div>
    );
}
