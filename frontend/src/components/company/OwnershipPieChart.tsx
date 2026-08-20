import { useState, useRef } from 'react';
import { useLanguageStore, getLanguageLocale, t } from '../../lib/store/languageStore';

function getLocalizedOwnershipTypeName(typeName: string, typeCode: string, language: string): string {
    if (language === 'vi') return typeName;

    const code = (typeCode || '').toUpperCase();
    const name = (typeName || '').toLowerCase();

    const isState = code.includes('STATE') || code.includes('TC_NN') || name.includes('nhà nước');
    const isForeign = code.includes('FOREIGN') || code.includes('NGN') || code.includes('NN') || name.includes('nước ngoài') || name.includes('ngoại');
    const isDomestic = code.includes('DOMESTIC') || code.includes('TN') || name.includes('trong nước');

    if (isState) {
        if (language === 'cn') return '国有持股';
        if (language === 'tw') return '國有持股';
        return 'State-owned';
    }
    if (isForeign) {
        if (language === 'cn') return '外资持股';
        if (language === 'tw') return '外資持股';
        return 'Foreign';
    }
    if (isDomestic) {
        if (language === 'cn') return '内资持股';
        if (language === 'tw') return '內資持股';
        return 'Domestic';
    }

    if (name.includes('khác') || code.includes('KHAC') || code.includes('OTHER')) {
        if (language === 'cn' || language === 'tw') return '其他';
        return 'Others';
    }

    if (name.includes('cá nhân')) {
        if (language === 'cn') return '个人持股';
        if (language === 'tw') return '個人持股';
        return 'Individual';
    }
    if (name.includes('tổ chức')) {
        if (language === 'cn') return '机构持股';
        if (language === 'tw') return '機構持股';
        return 'Institution';
    }

    let translated = typeName;
    if (language === 'en') {
        translated = translated
            .replace(/Cổ đông/gi, 'Shareholder')
            .replace(/Sở hữu/gi, 'Ownership')
            .replace(/Trong nước/gi, 'Domestic')
            .replace(/Nước ngoài/gi, 'Foreign')
            .replace(/Nhà nước/gi, 'State')
            .replace(/Khác/gi, 'Others')
            .replace(/Tổ chức/gi, 'Institution')
            .replace(/Cá nhân/gi, 'Individual');
    } else if (language === 'cn') {
        translated = translated
            .replace(/Cổ đông/gi, '股东')
            .replace(/Sở hữu/gi, '持股')
            .replace(/Trong nước/gi, '内资')
            .replace(/Nước ngoài/gi, '外资')
            .replace(/Nhà nước/gi, '国有')
            .replace(/Khác/gi, '其他')
            .replace(/Tổ chức/gi, '机构')
            .replace(/Cá nhân/gi, '个人');
    } else if (language === 'tw') {
        translated = translated
            .replace(/Cổ đông/gi, '股東')
            .replace(/Sở hữu/gi, '持股')
            .replace(/Trong nước/gi, '內資')
            .replace(/Nước ngoài/gi, '外資')
            .replace(/Nhà nước/gi, '國有')
            .replace(/Khác/gi, '其他')
            .replace(/Tổ chức/gi, '機構')
            .replace(/Cá nhân/gi, '個人');
    }

    return translated;
}

interface OwnershipItem {
    type_name: string;
    type_code: string;
    ratio: number;
    shares: number;
    report_date: string;
}

interface OwnershipPieChartProps {
    data: OwnershipItem[];
    reportDate?: string;
}

// Modern color palette for pie chart
const CHART_COLORS = [
    '#3b82f6', // blue
    '#22c55e', // green
    '#f59e0b', // amber
    '#ef4444', // red
    '#8b5cf6', // violet
    '#06b6d4', // cyan
    '#ec4899', // pink
    '#84cc16', // lime
];

export function OwnershipPieChart({ data, reportDate }: OwnershipPieChartProps) {
    const language = useLanguageStore(state => state.language);
    const locale = getLanguageLocale(language);
    const sharesAbbr = t('ownership.sharesAbbr', language) || 'CP';
    const [hoveredIndex, setHoveredIndex] = useState<number | null>(null);
    const [tooltipPos, setTooltipPos] = useState({ x: 0, y: 0 });
    const containerRef = useRef<HTMLDivElement>(null);

    // Calculate pie chart segments
    const segments = data.reduce<Array<typeof data[number] & { percentage: number; startAngle: number; endAngle: number; color: string }>>((acc, item, index) => {
        const percentage = parseFloat(String(item.ratio)) || 0;
        const angle = (percentage / 100) * 360;
        const startAngle = index === 0 ? -90 : acc[index - 1].endAngle;
        const endAngle = startAngle + angle;

        acc.push({
            ...item,
            percentage,
            startAngle,
            endAngle,
            color: CHART_COLORS[index % CHART_COLORS.length],
        });
        return acc;
    }, []);

    const createArcPath = (startAngle: number, endAngle: number, radius: number, cx: number, cy: number) => {
        // SVG arcs cannot draw a full 360-degree circle with a single path arc from start back to exactly start.
        // We slightly reduce it to 359.99 if it spans the whole circle.
        let actualEndAngle = endAngle;
        if (actualEndAngle - startAngle >= 360) {
            actualEndAngle = startAngle + 359.99;
        }

        const startRad = (startAngle * Math.PI) / 180;
        const endRad = (actualEndAngle * Math.PI) / 180;

        const x1 = cx + radius * Math.cos(startRad);
        const y1 = cy + radius * Math.sin(startRad);
        const x2 = cx + radius * Math.cos(endRad);
        const y2 = cy + radius * Math.sin(endRad);

        const largeArcFlag = actualEndAngle - startAngle > 180 ? 1 : 0;

        return `M ${cx} ${cy} L ${x1} ${y1} A ${radius} ${radius} 0 ${largeArcFlag} 1 ${x2} ${y2} Z`;
    };

    const handleMouseMove = (e: React.MouseEvent) => {
        if (containerRef.current) {
            const rect = containerRef.current.getBoundingClientRect();
            setTooltipPos({
                x: e.clientX - rect.left,
                y: e.clientY - rect.top,
            });
        }
    };

    const cx = 120;
    const cy = 120;
    const radius = 100;
    const hoverRadius = 110;



    return (
        <div className="relative" ref={containerRef}>
            <h3 className="text-lg font-semibold text-foreground mb-4">
                {t('ownership.title', language) || 'Ownership Structure'}
            </h3>

            <div className="flex flex-col md:flex-row items-center md:items-start gap-6">
                {/* Pie Chart */}
                <div className="relative" onMouseMove={handleMouseMove}>
                    <svg width="240" height="240" viewBox="0 0 240 240">
                        {segments.map((segment, index) => (
                            <path
                                key={index}
                                d={createArcPath(
                                    segment.startAngle,
                                    segment.endAngle,
                                    hoveredIndex === index ? hoverRadius : radius,
                                    cx,
                                    cy
                                )}
                                fill={segment.color}
                                opacity={hoveredIndex === null || hoveredIndex === index ? 1 : 0.5}
                                stroke="var(--card)"
                                strokeWidth={segment.percentage < 1 ? 0 : 1}
                                onMouseEnter={() => setHoveredIndex(index)}
                                onMouseLeave={() => setHoveredIndex(null)}
                                style={{
                                    transition: 'all 0.2s ease-out',
                                    cursor: 'pointer',
                                    filter: hoveredIndex === index ? 'brightness(1.1)' : 'none',
                                }}
                            />
                        ))}
                    </svg>

                    {/* Tooltip */}
                    {hoveredIndex !== null && segments[hoveredIndex] && (
                        <div
                            className="absolute z-50 pointer-events-none bg-card/95 backdrop-blur-sm border border-border rounded-lg shadow-xl px-3 py-2 min-w-[180px]"
                            style={{
                                left: tooltipPos.x + 10,
                                top: tooltipPos.y - 30,
                                transform: 'translateX(-50%)',
                            }}
                        >
                            <div className="flex items-center gap-2 mb-1">
                                <div
                                    className="w-3 h-3 rounded-full"
                                    style={{ backgroundColor: segments[hoveredIndex].color }}
                                />
                                <span className="text-sm font-medium text-foreground">
                                    {getLocalizedOwnershipTypeName(segments[hoveredIndex].type_name, segments[hoveredIndex].type_code, language)}
                                </span>
                            </div>
                            <div className="text-xs text-muted-foreground">
                                {segments[hoveredIndex].shares.toLocaleString(locale, { maximumFractionDigits: 0 })} {sharesAbbr}
                            </div>
                        </div>
                    )}
                </div>

                {/* Legend with percentages */}
                <div className="flex-1 space-y-2">
                    {segments.map((segment, index) => (
                        <div
                            key={index}
                            className={`flex items-center justify-between py-1 px-2 rounded transition-colors ${hoveredIndex === index ? 'bg-muted/50' : ''
                                }`}
                            onMouseEnter={() => setHoveredIndex(index)}
                            onMouseLeave={() => setHoveredIndex(null)}
                            style={{ cursor: 'pointer' }}
                        >
                            <div className="flex items-start gap-2">
                                <div
                                    className="w-3 h-3 rounded-full flex-shrink-0 mt-1"
                                    style={{ backgroundColor: segment.color }}
                                />
                                <span className="text-sm text-muted-foreground whitespace-normal leading-tight">
                                    {getLocalizedOwnershipTypeName(segment.type_name, segment.type_code, language)}
                                </span>
                            </div>
                            <span className="text-sm font-semibold text-foreground ml-4 shrink-0">
                                {Number(segment.percentage).toFixed(2)}%
                            </span>
                        </div>
                    ))}
                </div>
            </div>

            {/* Report date */}
            {reportDate && (
                <div className="mt-4 text-xs text-muted-foreground">
                    * {t('ownership.asOfDate', language) || 'As of'} {new Date(reportDate).toLocaleDateString(locale)}
                </div>
            )}
        </div>
    );
}
