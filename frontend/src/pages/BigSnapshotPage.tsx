import { useBigSnapshot } from '../lib/hooks/useBigSnapshot'
import { MarketIndexReturns } from '../components/snapshot/MarketIndexReturns'
import { LiquidityValuationBlock } from '../components/snapshot/LiquidityValuationBlock'
import { Q1EarningsPulse } from '../components/snapshot/Q1EarningsPulse'
import { Top10MarketCap } from '../components/snapshot/Top10MarketCap'
import { ICBL3SectorTable } from '../components/snapshot/ICBL3SectorTable'
import { SectorDetailBlock } from '../components/snapshot/SectorDetailBlock'
import { MarketWatchBlock } from '../components/snapshot/MarketWatchBlock'
import { useLanguageStore, t } from '../lib/store/languageStore'

export default function BigSnapshotPage() {
    const { data, isLoading, error } = useBigSnapshot()
    const lang = useLanguageStore(s => s.language)

    if (isLoading) {
        return (
            <div className="flex min-h-0 flex-1 items-center justify-center bg-background">
                <div className="flex flex-col items-center gap-3">
                    <div className="h-6 w-6 animate-spin rounded-full border-2 border-[#ffb800] border-t-transparent" />
                    <p className="text-xs text-[#d5c4ab]">{t('snap.loading', lang)}</p>
                </div>
            </div>
        )
    }
    if (error) {
        return (
            <div className="flex min-h-0 flex-1 items-center justify-center bg-background">
                <div className="rounded-lg border border-red-900/50 bg-[#1a1c1c] p-4 text-sm text-red-400">
                    Error: {String((error as Error)?.message ?? error)}
                </div>
            </div>
        )
    }
    if (!data) {
        return (
            <div className="snapshot-empty m-4 rounded-lg p-4 text-xs">
                {t('snap.empty', lang)}
            </div>
        )
    }

    return (
        <div
            data-page-scroll="true"
            className="min-h-0 w-full flex-1 overflow-x-hidden overflow-y-auto bg-background"
        >
        <div className="mx-auto w-full max-w-[1400px] space-y-4 p-3 md:p-4">
            {/* Header */}
            <div className="flex flex-col sm:flex-row sm:items-baseline gap-1 sm:gap-3">
                <h1 className="text-lg font-bold text-[#ffdca1]">
                    {t('snap.title', lang)}
                </h1>
                <span className="text-xs text-[#888]">
                    {t('snap.tradingDate', lang)}: {data.trading_date}
                    {data.latest_quarter && (
                        <> · {t('snap.latestQuarter', lang)}: Q{data.latest_quarter.period}/{data.latest_quarter.year}</>
                    )}
                </span>
            </div>

            {/* Section 1: Index Returns */}
            {data.index_returns?.indexes && (
                <MarketIndexReturns indexes={data.index_returns.indexes} lang={lang} />
            )}

            {/* Section 2: Liquidity + Valuation */}
            {data.liquidity && data.valuation && (
                <LiquidityValuationBlock liquidity={data.liquidity} valuation={data.valuation} lang={lang} />
            )}

            {/* Section 3: Earnings */}
            {data.earnings_q1 && (
                <Q1EarningsPulse
                    earnings={data.earnings_q1}
                    vn30={data.vn30_earnings || []}
                    quarter={data.latest_quarter}
                    lang={lang}
                />
            )}

            {/* Section 4: Top 10 Market Cap */}
            {data.top10_market_cap && (
                <Top10MarketCap data={data.top10_market_cap} lang={lang} />
            )}

            {/* Section 5: ICB L3 Sectors */}
            {data.icb_l3_sectors && (
                <ICBL3SectorTable sectors={data.icb_l3_sectors} lang={lang} />
            )}

            {/* Section 6: Sector Details */}
            {data.sector_details && (
                <SectorDetailBlock details={data.sector_details} lang={lang} />
            )}

            {/* Section 7: Market Watch */}
            {data.market_watch && (
                <MarketWatchBlock data={data.market_watch} lang={lang} />
            )}
        </div>
        </div>
    )
}
