import { useMemo, useState } from 'react'
import {
    Bar,
    BarChart,
    Cell,
    ComposedChart,
    Line,
    ReferenceLine,
    ResponsiveContainer,
    Tooltip as RTooltip,
    XAxis,
    YAxis,
} from 'recharts'
import { useLanguageStore, t } from '../../lib/store/languageStore'
import { useDerivativesOverview, useVolumeProfile } from '../../lib/hooks/useDerivatives'
import type { BasisOiPoint, ForeignFuturesFlowPoint, VolumeProfilePoint } from '../../lib/api/statisticsDerivatives'
import {
    Badge,
    DetailPanel,
    formatNumber,
    formatPercent,
    formatSignedNumber,
    ScoreBar,
    SectionTitle,
    StatisticsError,
    StatisticsLoading,
    SummaryCell,
    SummaryStrip,
    TagList,
    toneForNumber,
} from './StatisticsCommon'
import { buildDerivativeRows, type DerivativeViewRow } from './statisticsViewModels'

export default function DerivativesTab() {
    const language = useLanguageStore((state) => state.language)
    const { data, isLoading, isError, error } = useDerivativesOverview()
    const rows = useMemo(() => buildDerivativeRows(data?.contracts || []), [data?.contracts])
    const primaryCode = data?.contract_header?.contract_code || rows[0]?.contractCode || null
    const [selectedCode, setSelectedCode] = useState<string | null>(null)
    const activeCode = selectedCode || primaryCode
    const selectedRow = rows.find((row) => row.contractCode === activeCode) || rows[0] || null
    const { data: profileData } = useVolumeProfile(activeCode, data?.date || undefined)
    const latestBasis = data?.basis_oi?.[data.basis_oi.length - 1]?.basis

    if (isLoading) return <StatisticsLoading />
    if (isError) return <StatisticsError error={error} />

    return (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
            <SummaryStrip>
                <SummaryCell label={t('dv.tradingDate', language)} value={data?.date || '-'} tone="accent" sub={`${rows.length} ${t('dv.contracts', language)}`} />
                <SummaryCell
                    label={t('dv.primaryContract', language)}
                    value={primaryCode || '-'}
                    tone="accent"
                    sub={data?.contract_header ? `${t('dv.volume', language)} ${formatNumber(data.contract_header.volume, language, 0)}` : '-'}
                />
                <SummaryCell
                    label={t('dv.latestBasis', language)}
                    value={formatSignedNumber(latestBasis, language, 1)}
                    tone={toneForNumber(latestBasis)}
                    sub={t('dv.basisSub', language)}
                />
                <SummaryCell
                    label={t('dv.foreignFuturesNet', language)}
                    value={formatSignedNumber(data?.contract_header?.foreign_net, language, 0)}
                    tone={toneForNumber(data?.contract_header?.foreign_net)}
                    sub={t('dv.contractsUnit', language)}
                />
            </SummaryStrip>

            <div className="grid min-h-0 flex-1 grid-cols-1 xl:grid-cols-[minmax(0,1fr)_420px]">
                <div className="min-w-0 overflow-auto border-r border-[#2a2a2a]">
                    <div className="grid grid-cols-1 2xl:grid-cols-2">
                        <div className="border-b border-r border-[#2a2a2a]">
                            <SectionTitle title={t('dv.basisOiTitle', language)} subtitle={t('dv.basisOiSub', language)} />
                            <BasisOiChart data={data?.basis_oi || []} />
                        </div>
                        <div className="border-b border-[#2a2a2a]">
                            <SectionTitle
                                title={t('dv.volProfileTitle', language)}
                                subtitle={activeCode ? `${activeCode} - ${t('dv.volProfileSelected', language)}` : t('dv.volProfileSelectHint', language)}
                                right={profileData?.poc_price ? <Badge tone="accent">POC {formatNumber(profileData.poc_price, language, 1)}</Badge> : undefined}
                            />
                            <VolumeProfileChart data={profileData?.profile || []} pocPrice={profileData?.poc_price} />
                        </div>
                    </div>

                    <SectionTitle title={t('dv.scannerTitle', language)} subtitle={t('dv.scannerSub', language)} />
                    <ContractScanner rows={rows} selectedCode={activeCode || ''} onSelect={setSelectedCode} />
                </div>

                <DerivativeDetail row={selectedRow} foreignFlow={data?.foreign_flow || []} />
            </div>
        </div>
    )
}

function ContractScanner({
    rows,
    selectedCode,
    onSelect,
}: {
    rows: DerivativeViewRow[]
    selectedCode: string
    onSelect: (code: string) => void
}) {
    const language = useLanguageStore((state) => state.language)
    return (
        <div className="overflow-auto">
            <table className="w-full border-collapse text-xs">
                <thead className="sticky top-0 z-10 bg-[#1a1c1c]">
                    <tr className="border-b border-[#2a2a2a] text-[#d5c4ab]">
                        <th className="px-2 py-2 text-left">{t('dv.contract', language)}</th>
                        <th className="px-2 py-2 text-left">{t('dv.score', language)}</th>
                        <th className="px-2 py-2 text-right">{t('dv.close', language)}</th>
                        <th className="px-2 py-2 text-right">{t('dv.change', language)}</th>
                        <th className="px-2 py-2 text-right">{t('dv.oi', language)}</th>
                        <th className="px-2 py-2 text-right">{t('dv.volume', language)}</th>
                        <th className="px-2 py-2 text-right">{t('dv.foreignNet', language)}</th>
                        <th className="px-2 py-2 text-left">{t('dv.tags', language)}</th>
                    </tr>
                </thead>
                <tbody>
                    {rows.map((row) => (
                        <tr
                            key={row.contractCode}
                            onClick={() => onSelect(row.contractCode)}
                            className={`cursor-pointer border-b border-[#1a1a1a] transition-colors hover:bg-[#1a1c1c] ${
                                selectedCode === row.contractCode ? 'bg-[#ffb800]/8' : ''
                            }`}
                        >
                            <td className="px-2 py-2 font-bold text-[#e2e2e2]">{row.contractCode}</td>
                            <td className="px-2 py-2"><ScoreBar score={row.score} /></td>
                            <td className="px-2 py-2 text-right font-mono">{formatNumber(row.raw.close_price, language, 1)}</td>
                            <td className="px-2 py-2 text-right font-mono" style={{ color: flowColor(row.raw.change) }}>
                                {formatSignedNumber(row.raw.change, language, 1)}
                            </td>
                            <td className="px-2 py-2 text-right font-mono">{formatNumber(row.raw.open_interest, language, 0)}</td>
                            <td className="px-2 py-2 text-right font-mono">{formatNumber(row.raw.volume, language, 0)}</td>
                            <td className="px-2 py-2 text-right font-mono" style={{ color: flowColor(row.raw.foreign_net) }}>
                                {formatSignedNumber(row.raw.foreign_net, language, 0)}
                            </td>
                            <td className="px-2 py-2"><TagList tags={row.tags} /></td>
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    )
}

function DerivativeDetail({
    row,
    foreignFlow,
}: {
    row: DerivativeViewRow | null
    foreignFlow: ForeignFuturesFlowPoint[]
}) {
    const language = useLanguageStore((state) => state.language)

    if (!row) {
        return (
            <DetailPanel title={t('dv.contractDetail', language)} subtitle={t('dv.noContractSelected', language)}>
                <div className="py-12 text-center text-xs text-[#888]">{t('dv.noData', language)}</div>
            </DetailPanel>
        )
    }

    return (
        <DetailPanel title={row.contractCode} subtitle={t('dv.selectedContractDetail', language)}>
            <div className="grid grid-cols-2 gap-2 text-xs">
                <Metric label={t('dv.close', language)} value={formatNumber(row.raw.close_price, language, 1)} />
                <Metric label={t('dv.change', language)} value={`${formatSignedNumber(row.raw.change, language, 1)} (${formatPercent((row.raw.pct_change || 0) * 100, language, 2)})`} tone={toneForNumber(row.raw.change)} />
                <Metric label={t('dv.openInterest', language)} value={formatNumber(row.raw.open_interest, language, 0)} />
                <Metric label={t('dv.volume', language)} value={formatNumber(row.raw.volume, language, 0)} />
                <Metric label={t('dv.foreignBuy', language)} value={formatNumber(row.raw.foreign_buy, language, 0)} tone="positive" />
                <Metric label={t('dv.foreignSell', language)} value={formatNumber(row.raw.foreign_sell, language, 0)} tone="negative" />
            </div>

            <div className="mt-3 border border-[#2a2a2a]">
                <SectionTitle title={t('dv.foreignFlowTitle', language)} subtitle={t('dv.foreignFlowSub', language)} />
                <ForeignFlowChart data={foreignFlow} />
            </div>
        </DetailPanel>
    )
}

function BasisOiChart({ data }: { data: BasisOiPoint[] }) {
    const language = useLanguageStore((state) => state.language)
    const chartData = data.map((point) => ({
        date: point.date?.split('-').slice(1).join('/') || '',
        basis: point.basis || 0,
        oi: point.open_interest || 0,
    }))

    if (!chartData.length) {
        return <div className="flex h-[260px] items-center justify-center text-xs text-[#888]">{t('dv.noBasis', language)}</div>
    }

    return (
        <div className="p-3">
            <ResponsiveContainer width="100%" height={260}>
                <ComposedChart data={chartData} margin={{ top: 5, right: 35, bottom: 0, left: 0 }}>
                    <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#d5c4ab' }} axisLine={false} tickLine={false} />
                    <YAxis yAxisId="left" tick={{ fontSize: 10, fill: '#d5c4ab' }} axisLine={false} tickLine={false} />
                    <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 10, fill: '#ffb800' }} axisLine={false} tickLine={false} />
                    <RTooltip contentStyle={{ backgroundColor: '#1a1c1c', border: '1px solid #2a2a2a', fontSize: 10 }} />
                    <ReferenceLine yAxisId="left" y={0} stroke="#2a2a2a" />
                    <Bar yAxisId="left" dataKey="basis" name={t('dv.basis', language)} radius={[2, 2, 0, 0]}>
                        {chartData.map((entry, index) => (
                            <Cell key={index} fill={entry.basis >= 0 ? '#00c853' : '#ff3b30'} fillOpacity={0.75} />
                        ))}
                    </Bar>
                    <Line yAxisId="right" dataKey="oi" name={t('dv.openInterestLabel', language)} stroke="#ffb800" dot={false} strokeWidth={2} />
                </ComposedChart>
            </ResponsiveContainer>
        </div>
    )
}

function VolumeProfileChart({ data, pocPrice }: { data: VolumeProfilePoint[]; pocPrice?: number | null }) {
    const language = useLanguageStore((state) => state.language)
    const chartData = data
        .slice()
        .sort((a, b) => (a.price || 0) - (b.price || 0))
        .map((point) => ({
            price: point.price?.toFixed(1) || '',
            priceNumber: point.price,
            buy: point.buy_volume || 0,
            sell: -(point.sell_volume || 0),
            isPoc: point.price !== null && pocPrice !== null && pocPrice !== undefined && Math.abs((point.price || 0) - pocPrice) < 0.5,
        }))

    if (!chartData.length) {
        return <div className="flex h-[260px] items-center justify-center text-xs text-[#888]">{t('dv.noVolProfile', language)}</div>
    }

    return (
        <div className="p-3">
            <ResponsiveContainer width="100%" height={260}>
                <BarChart data={chartData} layout="vertical" margin={{ top: 5, right: 5, bottom: 0, left: 42 }}>
                    <XAxis type="number" tick={{ fontSize: 9, fill: '#d5c4ab' }} axisLine={false} tickLine={false} />
                    <YAxis
                        type="category"
                        dataKey="price"
                        tick={{ fontSize: 8, fill: '#d5c4ab' }}
                        axisLine={false}
                        tickLine={false}
                        width={42}
                        interval={Math.max(0, Math.floor(chartData.length / 12))}
                    />
                    <RTooltip contentStyle={{ backgroundColor: '#1a1c1c', border: '1px solid #2a2a2a', fontSize: 10 }} />
                    <ReferenceLine x={0} stroke="#2a2a2a" />
                    <Bar dataKey="buy" name={t('dv.buy', language)} fill="#00c853" fillOpacity={0.72} stackId="volume" />
                    <Bar dataKey="sell" name={t('dv.sell', language)} fill="#ff3b30" fillOpacity={0.72} stackId="volume" />
                </BarChart>
            </ResponsiveContainer>
        </div>
    )
}

function ForeignFlowChart({ data }: { data: ForeignFuturesFlowPoint[] }) {
    const language = useLanguageStore((state) => state.language)
    const chartData = data.map((point) => ({
        date: point.date?.split('-').slice(1).join('/') || '',
        buy: point.buy || 0,
        sell: point.sell || 0,
        net: point.net || 0,
    }))

    if (!chartData.length) {
        return <div className="flex h-[220px] items-center justify-center text-xs text-[#888]">{t('dv.noForeignFlow', language)}</div>
    }

    return (
        <div className="p-2">
            <ResponsiveContainer width="100%" height={220}>
                <ComposedChart data={chartData} margin={{ top: 5, right: 5, bottom: 0, left: 0 }}>
                    <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#d5c4ab' }} axisLine={false} tickLine={false} />
                    <YAxis tick={{ fontSize: 10, fill: '#d5c4ab' }} axisLine={false} tickLine={false} />
                    <RTooltip contentStyle={{ backgroundColor: '#1a1c1c', border: '1px solid #2a2a2a', fontSize: 10 }} />
                    <Bar dataKey="buy" name={t('dv.foreignBuy', language)} fill="#00c853" radius={[2, 2, 0, 0]} opacity={0.72} />
                    <Bar dataKey="sell" name={t('dv.foreignSell', language)} fill="#ff3b30" radius={[2, 2, 0, 0]} opacity={0.72} />
                    <Line dataKey="net" name={t('dv.net', language)} stroke="#ffb800" dot={false} strokeWidth={2} />
                </ComposedChart>
            </ResponsiveContainer>
        </div>
    )
}

function Metric({ label, value, tone = 'neutral' }: { label: string; value: string; tone?: 'positive' | 'negative' | 'warning' | 'neutral' | 'accent' }) {
    return (
        <div className="border border-[#2a2a2a] bg-[#0a0a0a] px-2 py-1.5">
            <div className="text-[10px] text-[#888]">{label}</div>
            <div className={`mt-0.5 font-mono font-bold ${
                tone === 'positive' ? 'text-[#00c853]' :
                tone === 'negative' ? 'text-[#ff3b30]' :
                tone === 'warning' ? 'text-[#ff9800]' :
                tone === 'accent' ? 'text-[#ffb800]' : 'text-[#e2e2e2]'
            }`}>
                {value}
            </div>
        </div>
    )
}

function flowColor(value: number | null | undefined): string {
    if (!value) return '#d5c4ab'
    return value > 0 ? '#00c853' : '#ff3b30'
}
