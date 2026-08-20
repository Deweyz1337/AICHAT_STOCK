import { lazy, Suspense, useState } from 'react'
import { Activity, BarChart3, CandlestickChart, FlaskConical, Grid3X3 } from 'lucide-react'
import { t, useLanguageStore } from '../lib/store/languageStore'
import MicrostructureTab from '../components/statistics/MicrostructureTab'
import MoneyFlowTab from '../components/statistics/MoneyFlowTab'
import DerivativesTab from '../components/statistics/DerivativesTab'
import { MobileStatisticsTabs } from '../components/statistics/MobileStatisticsTabs'

const FootprintTab = lazy(() => import('../components/statistics/FootprintTab'))
const FactorICTab = lazy(() => import('../components/statistics/FactorICTab'))

type StatisticsSubTab = 'microstructure' | 'moneyflow' | 'derivatives' | 'footprint' | 'factoric'

const tabs = [
    { key: 'footprint' as const, icon: Grid3X3 },
    { key: 'microstructure' as const, icon: Activity },
    { key: 'moneyflow' as const, icon: BarChart3 },
    { key: 'derivatives' as const, icon: CandlestickChart },
    { key: 'factoric' as const, icon: FlaskConical },
]

export default function StatisticsPage() {
    const language = useLanguageStore((state) => state.language)
    const [activeTab, setActiveTab] = useState<StatisticsSubTab>('footprint')
    const mobileTabs = tabs.map(({ key }) => ({
        id: key,
        label: t(`statistics.tab.${key}`, language),
    }))

    return (
        <main className="flex h-full min-h-0 w-full flex-1 flex-col overflow-hidden bg-[#0a0a0a] text-[#e2e2e2]">
            <MobileStatisticsTabs
                tabs={mobileTabs}
                activeTab={activeTab}
                onChange={(id) => setActiveTab(id as StatisticsSubTab)}
            />
            <div
                data-desktop-statistics-tabs
                className="hidden w-full shrink-0 items-center overflow-x-auto border-b border-[#2a2a2a] bg-[#111111] px-2 md:flex"
            >
                {tabs.map(({ key, icon: Icon }) => {
                    const isActive = activeTab === key
                    return (
                        <button
                            key={key}
                            onClick={() => setActiveTab(key)}
                            className={`relative flex h-[34px] shrink-0 items-center gap-1.5 px-4 text-xs font-semibold transition-colors ${
                                isActive
                                    ? 'text-[#ffb800]'
                                    : 'text-[#d5c4ab] hover:bg-[#1a1c1c] hover:text-[#e2e2e2]'
                            }`}
                        >
                            <Icon className="h-3.5 w-3.5" />
                            <span>{t(`statistics.tab.${key}`, language)}</span>
                            {isActive && <div className="absolute bottom-0 left-2 right-2 h-[2px] bg-[#ffb800]" />}
                        </button>
                    )
                })}
            </div>

            {/* flex-1 + min-h-0 (not only h-full) so nested charts/tables get a real height */}
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
                {activeTab === 'microstructure' && (
                    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
                        <MicrostructureTab />
                    </div>
                )}
                {activeTab === 'moneyflow' && (
                    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
                        <MoneyFlowTab />
                    </div>
                )}
                {activeTab === 'derivatives' && (
                    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
                        <DerivativesTab />
                    </div>
                )}
                {activeTab === 'footprint' && (
                    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
                        <Suspense fallback={<div className="flex flex-1 items-center justify-center text-xs text-[#888]">{t('statistics.loadingFootprint', language)}</div>}>
                            <FootprintTab />
                        </Suspense>
                    </div>
                )}
                {activeTab === 'factoric' && (
                    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
                        <Suspense fallback={<div className="flex flex-1 items-center justify-center text-xs text-[#888]">{t('statistics.loadingFactorIc', language)}</div>}>
                            <FactorICTab />
                        </Suspense>
                    </div>
                )}
            </div>
        </main>
    )
}
