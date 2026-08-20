import { useCallback, useEffect, useMemo, useState, useRef } from 'react';
import {
    Activity,
    BarChart3,
    DollarSign,
    Gauge,
    Scale,
    TrendingDown,
    TrendingUp,
    type LucideIcon,
} from 'lucide-react';
import type { Language } from '../../lib/store/languageStore';
import { t } from '../../lib/store/languageStore';
import { IndustryRankingDialog } from './IndustryRankingDialog';

import {
    Legend,
    PolarAngleAxis,
    PolarGrid,
    PolarRadiusAxis,
    Radar,
    RadarChart,
} from 'recharts';

type PillarKey = 'profitability' | 'growth' | 'leverage' | 'efficiency' | 'valuation';
type Pillars = Record<PillarKey, number | null>;
type PillarWeights = Partial<Record<PillarKey, number | null>>;

interface HealthSnapshot {
    year: number;
    period: string;
    health_score: number | null;
    confidence_level?: string | null;
    pillar_count?: number | null;
    avg_metric_coverage?: number | null;
    pillars: Pillars;
}

interface PillarMetricDetail {
    report_norm_id: string | null;
    metric_name: string;
    metric_name_en?: string | null;
    metric_name_cn?: string | null;
    metric_name_tw?: string | null;
    weight: number | null;
    current_value: number | null;
    current_score: number | null;
    current_percentile_adj: number | null;
    previous_value: number | null;
    previous_score: number | null;
    previous_percentile_adj: number | null;
    delta_value: number | null;
    delta_score: number | null;
}

interface PillarDetail {
    score: number | null;
    delta_vs_previous: number | null;
    metrics: PillarMetricDetail[];
}

type PillarDetailMap = Partial<Record<PillarKey, PillarDetail>>;

interface IndustryRank {
    rank: number;
    total: number;
}

interface IndustryInfo {
    id: number | null;
    name: string | null;
    name_en?: string | null;
    name_cn?: string | null;
    name_tw?: string | null;
}

export interface HealthScoreData {
    available: boolean;
    industry: IndustryInfo | null;
    current: HealthSnapshot | null;
    previous: HealthSnapshot | null;
    delta_vs_previous: number | null;
    industry_rank: IndustryRank | null;
    pillar_details?: PillarDetailMap | null;
    pillar_weights?: PillarWeights | null;
}

interface HealthScoreCardProps {
    data: HealthScoreData | null;
    isLoading: boolean;
    language: Language;
    ticker?: string;
    periodType?: 'quarterly' | 'yearly';
    year?: number | null;
    period?: string | null;
}

const PILLAR_ORDER: PillarKey[] = ['profitability', 'leverage', 'growth', 'efficiency', 'valuation'];
type HealthLanguage = Language;

const PILLAR_LABELS: Record<HealthLanguage, Record<PillarKey, string>> = {
    en: {
        profitability: 'Profitability',
        growth: 'Growth',
        leverage: 'Financial Leverage',
        efficiency: 'Operating Efficiency',
        valuation: 'Valuation',
    },
    vi: {
        profitability: 'Khả năng sinh lời',
        growth: 'Khả năng tăng trưởng',
        leverage: 'Đòn bẩy tài chính',
        efficiency: 'Hiệu quả hoạt động',
        valuation: 'Định giá',
    },
    cn: {
        profitability: '盈利能力',
        growth: '成长能力',
        leverage: '杠杆水平',
        efficiency: '经营效率',
        valuation: '估值',
    },
    tw: {
        profitability: '獲利能力',
        growth: '成長能力',
        leverage: '槓桿水準',
        efficiency: '經營效率',
        valuation: '估值',
    },
};

const PILLAR_DESCRIPTIONS: Record<HealthLanguage, Record<PillarKey, string>> = {
    en: {
        profitability: 'Assesses the company’s ability to generate profit from business operations.',
        growth: 'Assesses revenue, earnings, and scale growth quality.',
        leverage: 'Assesses debt usage and financial risk.',
        efficiency: 'Assesses operating efficiency and asset utilization.',
        valuation: 'Assesses stock valuation relative to financial fundamentals.',
    },
    vi: {
        profitability: 'Đánh giá khả năng tạo lợi nhuận từ hoạt động kinh doanh.',
        growth: 'Đánh giá mức độ tăng trưởng doanh thu, lợi nhuận và quy mô.',
        leverage: 'Đánh giá mức độ sử dụng nợ và rủi ro tài chính.',
        efficiency: 'Đánh giá hiệu quả vận hành và vòng quay sử dụng tài sản.',
        valuation: 'Đánh giá mức định giá cổ phiếu so với nền tảng tài chính.',
    },
    cn: {
        profitability: '评估公司通过经营活动创造利润的能力。',
        growth: '评估收入、利润与规模扩张的增长质量。',
        leverage: '评估负债使用水平与财务风险敞口。',
        efficiency: '评估运营效率与资产使用效率。',
        valuation: '评估估值水平与基本面匹配程度。',
    },
    tw: {
        profitability: '評估公司透過經營活動創造利潤的能力。',
        growth: '評估營收、獲利與規模擴張的成長品質。',
        leverage: '評估負債使用程度與財務風險。',
        efficiency: '評估營運效率與資產運用效率。',
        valuation: '評估估值水準與基本面匹配程度。',
    },
};

const PILLAR_ICONS: Record<PillarKey, LucideIcon> = {
    profitability: DollarSign,
    growth: TrendingUp,
    leverage: Scale,
    efficiency: Gauge,
    valuation: BarChart3,
};

const HEALTH_TEXT: Record<
    HealthLanguage,
    {
        title: string;
        scoreLabel: string;
        rankLabel: string;
        industryLabel: string;
        deltaLabel: string;
        currentLegend: string;
        previousLegend: string;
        noDataLabel: string;
        yearLabel: string;
        detailTitle: string;
        detailHint: string;
        keyMetricsLabel: string;
        metricValueLabel: string;
        metricScoreLabel: string;
        noMetricDataLabel: string;
        weightLabel: string;
    }
> = {
    en: {
        title: 'Overall Health Score',
        scoreLabel: 'Composite score',
        rankLabel: 'Industry rank',
        industryLabel: 'Industry',
        deltaLabel: 'vs previous period',
        currentLegend: 'Current period',
        previousLegend: 'Previous period',
        noDataLabel: 'No financial health data',
        yearLabel: 'Year',
        detailTitle: 'Dimension details',
        detailHint: 'Select a dimension to view detailed metrics',
        keyMetricsLabel: 'Key metrics',
        metricValueLabel: 'Value',
        metricScoreLabel: 'Metric score',
        noMetricDataLabel: 'No metric data for this dimension',
        weightLabel: 'Weight',
    },
    vi: {
        title: 'Đánh giá sức khỏe tổng thể',
        scoreLabel: 'Điểm tổng hợp',
        rankLabel: 'Xếp hạng ngành',
        industryLabel: 'Ngành',
        deltaLabel: 'So với kỳ trước',
        currentLegend: 'Kỳ này',
        previousLegend: 'Kỳ trước',
        noDataLabel: 'Chưa có dữ liệu sức khỏe tài chính',
        yearLabel: 'Năm',
        detailTitle: 'Chi tiết các chiều đo',
        detailHint: 'Chọn một chiều đo để xem tiêu chí chi tiết',
        keyMetricsLabel: 'Chỉ số quan trọng',
        metricValueLabel: 'Giá trị',
        metricScoreLabel: 'Điểm tiêu chí',
        noMetricDataLabel: 'Chưa có dữ liệu tiêu chí cho chiều đo này',
        weightLabel: 'Trọng số',
    },
    cn: {
        title: '综合健康评分',
        scoreLabel: '综合得分',
        rankLabel: '行业排名',
        industryLabel: '行业',
        deltaLabel: '较上期',
        currentLegend: '本期',
        previousLegend: '上期',
        noDataLabel: '暂无财务健康数据',
        yearLabel: '年',
        detailTitle: '维度明细',
        detailHint: '选择一个维度查看详细指标',
        keyMetricsLabel: '关键指标',
        metricValueLabel: '数值',
        metricScoreLabel: '指标分数',
        noMetricDataLabel: '该维度暂无指标数据',
        weightLabel: '权重',
    },
    tw: {
        title: '綜合健康評分',
        scoreLabel: '綜合得分',
        rankLabel: '行業排名',
        industryLabel: '行業',
        deltaLabel: '較上期',
        currentLegend: '本期',
        previousLegend: '上期',
        noDataLabel: '暫無財務健康數據',
        yearLabel: '年',
        detailTitle: '維度明細',
        detailHint: '選擇一個維度查看詳細指標',
        keyMetricsLabel: '關鍵指標',
        metricValueLabel: '數值',
        metricScoreLabel: '指標分數',
        noMetricDataLabel: '此維度暫無指標數據',
        weightLabel: '權重',
    },
};

function toScore(value: number | null | undefined): string {
    if (value == null) return '-';
    return value.toFixed(2);
}


/** Full period label, e.g. "2025 Q4" → "2025年第4季度" */
function formatFullPeriodLabel(year: number | null | undefined, period: string | null | undefined, language: Language): string {
    if (!year) return '-';
    if (!period || period === 'N' || period === 'Y' || period === 'YEAR') {
        if (language === 'cn') return `${year}年`;
        if (language === 'tw') return `${year}年`;
        return `${year} (${HEALTH_TEXT[language].yearLabel})`;
    }
    const qNum = period.startsWith('Q') ? period.slice(1) : null;
    if (qNum) {
        if (language === 'cn') return `${year}年第${qNum}季度`;
        if (language === 'tw') return `${year}年第${qNum}季度`;
        return `${year} ${period}`;
    }
    return `${year} ${period}`;
}

function formatSigned(value: number | null | undefined, digits = 2): string {
    if (value == null) return '-';
    return `${value > 0 ? '+' : ''}${value.toFixed(digits)}`;
}

function deltaClass(value: number | null | undefined): string {
    if (value == null || value === 0) return 'text-muted-foreground';
    return value > 0 ? 'text-emerald-500' : 'text-red-500';
}

function formatMetricValue(value: number | null | undefined): string {
    if (value == null) return '-';
    if (Number.isInteger(value)) return String(value);
    return value.toFixed(6).replace(/\.?0+$/, '');
}

function formatMetricDelta(value: number | null | undefined): string {
    if (value == null) return '-';
    const absFormatted = formatMetricValue(Math.abs(value));
    if (value > 0) return `+${absFormatted}`;
    if (value < 0) return `-${absFormatted}`;
    return '0';
}

function metricDeltaScoreLabel(language: Language): string {
    if (language === 'en') return 'Score change vs previous period';
    if (language === 'cn') return '较上期分数变化';
    if (language === 'tw') return '較上期分數變化';
    return 'Thay đổi điểm so với kỳ trước';
}

function metricPreviousValueLabel(language: Language): string {
    if (language === 'en') return 'Previous value';
    if (language === 'cn') return '上期数值';
    if (language === 'tw') return '上期數值';
    return 'Giá trị kỳ trước';
}

function metricDeltaValueLabel(language: Language): string {
    if (language === 'en') return 'Value change vs previous period';
    if (language === 'cn') return '较上期数值变化';
    if (language === 'tw') return '較上期數值變化';
    return 'Thay đổi giá trị so với kỳ trước';
}

function formatWeightPercent(value: number | null | undefined): string {
    if (value == null) return '-';
    if (Number.isInteger(value)) return `${value}%`;
    return `${value.toFixed(2).replace(/\.?0+$/, '')}%`;
}

function hasMetricRows(detail: PillarDetail | null | undefined): boolean {
    return (detail?.metrics?.length ?? 0) > 0;
}

function makeAngleTick(fill: string, fontSize: number, offset = 20) {
    return function CustomAngleTick(props: any) {
        const { x, y, cx, cy, payload, textAnchor } = props;
        const dx = x - cx;
        const dy = y - cy;
        const len = Math.sqrt(dx * dx + dy * dy) || 1;
        const scale = (len + offset) / len;
        const nx = cx + dx * scale;
        const ny = cy + dy * scale;

        let words = [payload.value];
        if (payload.value.length > 12 && payload.value.includes(' ')) {
            const parts = payload.value.split(' ');
            const mid = Math.ceil(parts.length / 2);
            words = [parts.slice(0, mid).join(' '), parts.slice(mid).join(' ')];
        }

        return (
            <text
                x={nx} y={ny}
                textAnchor={textAnchor as 'start' | 'middle' | 'end'}
                fill={fill} fontSize={fontSize}
                className="font-sans"
            >
                {words.map((word, index) => (
                    <tspan
                        key={index}
                        x={nx}
                        dy={index === 0 ? (words.length === 1 ? '0.35em' : '-0.2em') : '1.1em'}
                    >
                        {word}
                    </tspan>
                ))}
            </text>
        );
    };
}

export function HealthScoreCard({ data, isLoading, language, ticker, periodType = 'quarterly', year = null, period = null }: HealthScoreCardProps) {
    const [rankingOpen, setRankingOpen] = useState(false);
    const [chartDims, setChartDims] = useState({ w: 300, h: 320 });
    const roRef = useRef<ResizeObserver | null>(null);
    const chartContainerRef = useCallback((node: HTMLDivElement | null) => {
        if (roRef.current) {
            roRef.current.disconnect();
            roRef.current = null;
        }
        if (node) {
            const ro = new ResizeObserver((entries) => {
                const { width, height } = entries[0].contentRect;
                if (width > 0 && height > 0) {
                    setChartDims({ w: Math.floor(width), h: Math.floor(height) });
                }
            });
            ro.observe(node);
            roRef.current = ro;
        }
    }, []);

    const [isDark, setIsDark] = useState(() =>
        typeof document !== 'undefined'
            ? document.documentElement.classList.contains('dark')
            : true
    );
    useEffect(() => {
        const el = document.documentElement;
        const obs = new MutationObserver(() =>
            setIsDark(el.classList.contains('dark'))
        );
        obs.observe(el, { attributes: true, attributeFilter: ['class'] });
        return () => obs.disconnect();
    }, []);
    const labelColor = isDark ? '#FFFFFF' : '#000000';
    const tickColor = isDark ? '#FFFFFF' : '#000000';

    const [windowWidth, setWindowWidth] = useState(() =>
        typeof window !== 'undefined' ? window.innerWidth : 1024
    );
    useEffect(() => {
        const onResize = () => setWindowWidth(window.innerWidth);
        window.addEventListener('resize', onResize);
        return () => window.removeEventListener('resize', onResize);
    }, []);
    const isMobile = windowWidth < 640;
    const isTablet = windowWidth < 1024;
    const radarFontSize = isMobile ? 7 : isTablet ? 12 : 13;
    const tickFontSize = isMobile ? 6 : 10;

    const dynamicRadius: number | string = isMobile ? '45%' : isTablet ? '50%' : '70%';
    const chartCenterY = isMobile ? '40%' : '45%';
    const legendBottomOffset = isMobile ? 24 : 12;

    const labelOffset = isMobile ? 8 : isTablet ? 14 : 18;
    const healthLanguage = language;
    const metricScoreDeltaText = metricDeltaScoreLabel(language);
    const metricPreviousValueText = metricPreviousValueLabel(language);
    const metricDeltaValueText = metricDeltaValueLabel(language);
    const text = HEALTH_TEXT[healthLanguage];
    const current = data?.current ?? null;
    const previous = data?.previous ?? null;
    const hasPrevious = previous != null;
    const delta = data?.delta_vs_previous ?? null;
    const [selectedPillar, setSelectedPillar] = useState<PillarKey>('profitability');
    const pillarWeights = data?.pillar_weights ?? null;

    const currentPillars: Pillars = useMemo(() => current?.pillars ?? {
        profitability: null,
        growth: null,
        leverage: null,
        efficiency: null,
        valuation: null,
    }, [current]);
    const previousPillars: Pillars = useMemo(() => previous?.pillars ?? {
        profitability: null,
        growth: null,
        leverage: null,
        efficiency: null,
        valuation: null,
    }, [previous]);

    const radarData = PILLAR_ORDER.map((key) => ({
        label: PILLAR_LABELS[healthLanguage][key],
        current: currentPillars[key] ?? 0,
        previous: previousPillars[key] ?? 0,
    }));

    const pillarDetails = data?.pillar_details ?? null;

    const getPillarScore = useMemo(
        () => (pillar: PillarKey): number | null => {
            return pillarDetails?.[pillar]?.score ?? currentPillars[pillar] ?? null;
        },
        [pillarDetails, currentPillars]
    );

    const getPillarDelta = useMemo(
        () => (pillar: PillarKey): number | null => {
            const detailDelta = pillarDetails?.[pillar]?.delta_vs_previous;
            if (detailDelta != null) return detailDelta;

            const currentValue = currentPillars[pillar];
            const previousValue = previousPillars[pillar];
            if (currentValue == null || previousValue == null) return null;
            return Number((currentValue - previousValue).toFixed(2));
        },
        [pillarDetails, currentPillars, previousPillars]
    );

    useEffect(() => {
        if (!current) return;
        const availablePillars = PILLAR_ORDER.filter((pillar) => {
            const hasScore = current.pillars[pillar] != null;
            const hasDetails = hasMetricRows(pillarDetails?.[pillar]);
            return hasScore || hasDetails;
        });
        const nextPillar = availablePillars[0] ?? 'profitability';
        setSelectedPillar((prev) => (availablePillars.includes(prev) ? prev : nextPillar));
    }, [current, pillarDetails]);

    const selectedPillarDetail = pillarDetails?.[selectedPillar] ?? null;
    const selectedMetrics = selectedPillarDetail?.metrics ?? [];
    const SelectedIcon = PILLAR_ICONS[selectedPillar];
    const selectedPillarWeight = pillarWeights?.[selectedPillar] ?? null;

    return (
        <>
        <div className="mb-6 rounded-none border border-border/40 bg-card p-4 sm:p-6">
            <div className="mb-4 flex items-center gap-2">
                <div className="rounded-none bg-primary/10 p-2 text-primary">
                    <Activity className="h-4 w-4" />
                </div>
                <h2 className="text-xl sm:text-2xl font-bold text-foreground">{text.title}</h2>
            </div>

            {isLoading ? (
                <div className="flex items-center gap-2 py-8 text-muted-foreground">
                    <div className="h-5 w-5 animate-spin rounded-full border-2 border-primary border-t-transparent" />
                    <span>{t('action.loading', language) || 'Loading...'}</span>
                </div>
            ) : !data?.available || !current ? (
                <div className="py-8 text-muted-foreground">{text.noDataLabel}</div>
            ) : (
                <div className="space-y-6">
                    <div className="grid items-start gap-0 sm:gap-2 lg:gap-4 grid-cols-[35%_65%] lg:grid-cols-[1fr_1.2fr]">
                        <div>
                            <p className="text-[10px] sm:text-sm text-muted-foreground">{text.scoreLabel}</p>
                            <div className="mt-1 flex items-end gap-2 sm:gap-3">
                                <div className="text-[1.6rem] sm:text-4xl lg:text-5xl font-semibold leading-none text-foreground">
                                    {toScore(current.health_score)}
                                </div>
                                <div className="pb-1 text-xs sm:text-xl lg:text-2xl text-muted-foreground">/5</div>
                            </div>
                            {delta != null && (
                                <div
                                    className={`mt-1 inline-flex items-center gap-1 text-[11px] sm:text-lg lg:text-xl font-semibold ${deltaClass(delta)}`}
                                >
                                    {delta > 0 ? <TrendingUp className="h-4 w-4 sm:h-5 sm:w-5" /> : null}
                                    {delta < 0 ? <TrendingDown className="h-4 w-4 sm:h-5 sm:w-5" /> : null}
                                    <span>{formatSigned(delta, 2)}</span>
                                </div>
                            )}

                            <div className="mt-3 sm:mt-6 border-t border-border/50 pt-2.5 sm:pt-4">
                                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 sm:gap-4">
                                    <div>
                                        <p className="text-[10px] sm:text-sm text-muted-foreground">{text.deltaLabel}</p>
                                        <p className={`text-[1.1rem] sm:text-lg lg:text-xl font-semibold ${deltaClass(delta)}`}>
                                            {formatSigned(delta, 2)}
                                        </p>
                                    </div>
                                    <div>
                                        <p className="text-[10px] sm:text-sm text-muted-foreground">{text.rankLabel}</p>
                                        {data.industry_rank && ticker ? (
                                            <button
                                                type="button"
                                                onClick={() => setRankingOpen(true)}
                                                className="text-[1.1rem] sm:text-lg lg:text-xl font-semibold text-foreground underline decoration-dotted decoration-muted-foreground/50 underline-offset-4 hover:text-[#ffb800] hover:decoration-[#ffb800] transition-colors cursor-pointer"
                                                title={t('health.rankingTitle', language)}
                                            >
                                                {`${data.industry_rank.rank}/${data.industry_rank.total}`}
                                            </button>
                                        ) : (
                                            <p className="text-[1.1rem] sm:text-lg lg:text-xl font-semibold text-foreground">
                                                {data.industry_rank ? `${data.industry_rank.rank}/${data.industry_rank.total}` : '-'}
                                            </p>
                                        )}
                                    </div>
                                    <div>
                                        <p className="text-[10px] sm:text-sm text-muted-foreground">{text.industryLabel}</p>
                                        <p className="text-[0.88rem] sm:text-sm lg:text-base font-semibold text-foreground leading-snug">
                                            {language === 'en' ? data.industry?.name_en || data.industry?.name || '-' :
                                                language === 'cn' ? data.industry?.name_cn || data.industry?.name || '-' :
                                                    language === 'tw' ? data.industry?.name_tw || data.industry?.name || '-' :
                                                        data.industry?.name || '-'}
                                        </p>
                                    </div>
                                </div>
                            </div>

                            <div className="mt-2 sm:mt-4 text-[10px] sm:text-sm text-muted-foreground">
                                <span className="font-medium text-foreground">{formatFullPeriodLabel(current.year, current.period, language)}</span>
                                {previous && (
                                    <span> &nbsp;|&nbsp; <span className="text-muted-foreground/70">{formatFullPeriodLabel(previous.year, previous.period, language)}</span></span>
                                )}
                            </div>
                        </div>

                        <div ref={chartContainerRef} className="h-[340px] w-full sm:h-[360px] lg:h-[420px] relative overflow-visible min-w-0 min-h-0">
                            {chartDims.w > 0 && chartDims.h > 0 && (
                                <RadarChart width={chartDims.w} height={chartDims.h} data={radarData} outerRadius={dynamicRadius} cy={chartCenterY} style={{ overflow: 'visible' }} className="font-sans" margin={{ top: 5, right: 0, bottom: 5, left: 0 }}>
                                    <PolarGrid
                                        gridType="polygon"
                                        stroke="#94A3B8"
                                        strokeOpacity={0.65}
                                        strokeWidth={1.1}
                                    />
                                    <PolarAngleAxis
                                        dataKey="label"
                                        tick={makeAngleTick(labelColor, radarFontSize, labelOffset)}
                                    />
                                    <PolarRadiusAxis
                                        angle={90}
                                        domain={[0, 5]}
                                        tickCount={6}
                                        axisLine={false}
                                        tick={{ fill: tickColor, fontSize: tickFontSize }}
                                        tickFormatter={(value) => `${value}`}
                                        className="font-sans"
                                    />
                                    {hasPrevious ? (
                                        <Radar
                                            name={formatFullPeriodLabel(previous?.year, previous?.period, language)}
                                            dataKey="previous"
                                            stroke="#888888"
                                            fill="#888888"
                                            fillOpacity={0.05}
                                            strokeWidth={1.5}
                                            strokeDasharray="4 4"
                                        />
                                    ) : null}
                                    <Radar
                                        name={formatFullPeriodLabel(current.year, current.period, language)}
                                        dataKey="current"
                                        stroke="#ffb800"
                                        fill="#ffb800"
                                        fillOpacity={0.2}
                                        strokeWidth={2}
                                    />
                                    <Legend
                                        verticalAlign="bottom"
                                        align="center"
                                        wrapperStyle={{ bottom: legendBottomOffset }}
                                    />
                                </RadarChart>
                            )}
                        </div>
                    </div>

                    <div className="rounded-none border border-border/50">
                        <div className="grid lg:grid-cols-[340px_1fr]">
                            <div className="border-b border-border/50 p-4 lg:border-b-0 lg:border-r">
                                <h3 className="text-xl font-bold text-foreground">{text.detailTitle}</h3>
                                <p className="mt-1 text-sm text-muted-foreground">{text.detailHint}</p>
                            </div>
                            <div className="hidden lg:block" />
                        </div>

                        <div className="grid lg:grid-cols-[340px_1fr]">
                            <div className="border-r border-border/50">
                                {PILLAR_ORDER.map((pillar) => {
                                    const PillarIcon = PILLAR_ICONS[pillar];
                                    const score = getPillarScore(pillar);
                                    const pillarDelta = getPillarDelta(pillar);
                                    const pillarWeight = pillarWeights?.[pillar] ?? null;
                                    const isActive = selectedPillar === pillar;

                                    return (
                                        <button
                                            key={pillar}
                                            type="button"
                                            onClick={() => setSelectedPillar(pillar)}
                                            className={`w-full border-b border-border/40 p-4 text-left transition ${isActive
                                                ? 'border-l-4 border-l-primary bg-primary/10'
                                                : 'border-l-4 border-l-transparent hover:bg-muted/40'
                                                }`}
                                        >
                                            <div className="flex items-start gap-3">
                                                <div className="rounded-none bg-muted p-2 text-muted-foreground">
                                                    <PillarIcon className="h-5 w-5" />
                                                </div>
                                                <div className="min-w-0 flex-1">
                                                    <div className="flex items-start justify-between gap-2">
                                                        <p className="text-xl font-semibold text-foreground">
                                                            {PILLAR_LABELS[healthLanguage][pillar]}
                                                        </p>
                                                        <span
                                                            title={`${text.weightLabel}: ${formatWeightPercent(pillarWeight)}`}
                                                            className="shrink-0 rounded-none bg-muted px-2 py-0.5 text-xs font-medium text-muted-foreground"
                                                        >
                                                            {formatWeightPercent(pillarWeight)}
                                                        </span>
                                                    </div>
                                                    <div className="mt-1 flex items-center gap-3">
                                                        <p className="text-2xl font-semibold text-foreground">
                                                            {toScore(score)}
                                                            <span className="text-base text-muted-foreground">/5</span>
                                                        </p>
                                                        <p className={`text-sm font-semibold ${deltaClass(pillarDelta)}`}>
                                                            {formatSigned(pillarDelta, 2)}
                                                        </p>
                                                    </div>
                                                    <p className="mt-1 text-sm text-muted-foreground">
                                                        {PILLAR_DESCRIPTIONS[healthLanguage][pillar]}
                                                    </p>
                                                </div>
                                            </div>
                                        </button>
                                    );
                                })}
                            </div>

                            <div className="p-6">
                                <div className="mb-4 flex items-start gap-3">
                                    <div className="rounded-none bg-primary/10 p-2 text-primary">
                                        <SelectedIcon className="h-5 w-5" />
                                    </div>
                                    <div>
                                        <h3 className="text-3xl font-bold text-foreground">
                                            {PILLAR_LABELS[healthLanguage][selectedPillar]}
                                        </h3>
                                        <p className="mt-1 text-sm text-muted-foreground">
                                            {PILLAR_DESCRIPTIONS[healthLanguage][selectedPillar]}
                                        </p>
                                        <div className="mt-2 flex items-center gap-3">
                                            <p className="text-lg font-semibold text-foreground">
                                                {toScore(getPillarScore(selectedPillar))}/5
                                            </p>
                                            <p className={`text-sm font-semibold ${deltaClass(getPillarDelta(selectedPillar))}`}>
                                                {text.deltaLabel}: {formatSigned(getPillarDelta(selectedPillar), 2)}
                                            </p>
                                            <p className="rounded-none bg-muted px-2 py-1 text-xs font-medium text-muted-foreground">
                                                {text.weightLabel}: {formatWeightPercent(selectedPillarWeight)}
                                            </p>
                                        </div>
                                    </div>
                                </div>

                                <h4 className="mb-3 text-lg font-semibold text-foreground">{text.keyMetricsLabel}</h4>
                                {selectedMetrics.length === 0 ? (
                                    <div className="rounded-none border border-dashed border-border p-4 text-sm text-muted-foreground">
                                        {text.noMetricDataLabel}
                                    </div>
                                ) : (
                                    <div className="grid max-h-[540px] gap-3 overflow-y-auto pr-1 md:grid-cols-2">
                                        {selectedMetrics.map((metric) => (
                                            <div
                                                key={`${selectedPillar}-${metric.report_norm_id ?? metric.metric_name}`}
                                                className="rounded-lg border border-border/60 bg-muted/20 p-4"
                                            >
                                                <p className="text-sm font-medium text-muted-foreground">
                                                    {language === 'en' ? metric.metric_name_en || metric.metric_name :
                                                        language === 'cn' ? metric.metric_name_cn || metric.metric_name :
                                                            language === 'tw' ? metric.metric_name_tw || metric.metric_name :
                                                                metric.metric_name}
                                                </p>
                                                <p className="mt-2 text-2xl font-semibold text-foreground">
                                                    {toScore(metric.current_score)}
                                                    <span className="ml-1 text-sm text-muted-foreground">/5</span>
                                                </p>
                                                <div className="mt-2 space-y-1 text-sm">
                                                    <p className="text-muted-foreground">
                                                        {text.metricValueLabel}:{' '}
                                                        <span className="font-medium text-foreground">
                                                            {formatMetricValue(metric.current_value)}
                                                        </span>
                                                    </p>
                                                    <p className="text-muted-foreground">
                                                        {metricPreviousValueText}:{' '}
                                                        <span className="font-medium text-foreground">
                                                            {formatMetricValue(metric.previous_value)}
                                                        </span>
                                                    </p>
                                                    <p className={`font-medium ${deltaClass(metric.delta_score)}`}>
                                                        {metricScoreDeltaText}: {formatSigned(metric.delta_score, 2)}
                                                    </p>
                                                    <p className={`font-medium ${deltaClass(metric.delta_value)}`}>
                                                        {metricDeltaValueText}: {formatMetricDelta(metric.delta_value)}
                                                    </p>
                                                    <p className="text-muted-foreground">
                                                        {text.weightLabel}:{' '}
                                                        <span className="font-medium text-foreground">
                                                            {metric.weight != null ? metric.weight.toFixed(3) : '-'}
                                                        </span>
                                                    </p>
                                                </div>
                                            </div>
                                        ))}
                                    </div>
                                )}
                            </div>
                        </div>
                    </div>
                </div>
            )}
        </div>
        {ticker && (
            <IndustryRankingDialog
                open={rankingOpen}
                onOpenChange={setRankingOpen}
                ticker={ticker}
                periodType={periodType}
                year={year}
                period={period}
            />
        )}
        </>
    );
}
