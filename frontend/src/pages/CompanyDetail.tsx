import { useState, useEffect, useMemo, useCallback } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { IndicatorSettingsDialog } from '../components/company/chart/IndicatorSettingsDialog';
import { MobileChartSidebarDrawer } from '../components/company/chart/MobileChartSidebarDrawer';
import { MobileDrawingSheet } from '../components/company/chart/MobileDrawingSheet';
import { MobileIndicatorSheet } from '../components/company/chart/MobileIndicatorSheet';
import { useLanguageStore, t, getLanguageLocale } from '../lib/store/languageStore';
import { useFilterStore } from '../lib/store/filterStore';
import { useCurrencyFormatter } from '../lib/hooks/useCurrencyFormatter';
import { useRecentStore } from '../lib/store/recentStore';
import { useViewportMode } from '../lib/hooks/useViewportMode';
import { useStocks } from '../lib/hooks/useStocks';
import type { Stock, StocksResponse } from '../types/stock';
import {
    ChartOnlyWatchlist,
    INDEX_LIST,
    VN30_TICKERS,
} from './company/CompanyChartChrome';
import {
    CompanyBreadcrumb,
    CompanyLoadingState,
    CompanyOverviewHeader,
    CompanyTabsBar,
    getCompanyTabLabels,
} from './company/CompanyOverviewHeader';
import { CompanyChartSection } from './company/CompanyChartSection';
import { useCompanyChartViewModel } from './company/useCompanyChartViewModel';
import { useCompanyChartState } from './company/useCompanyChartState';
import { useCompanyData } from './company/useCompanyData';
import { CompanyDividendsSection } from './company/CompanyDividendsSection';
import { CompanyEventsSection } from './company/CompanyEventsSection';
import { CompanyFinancialsSection } from './company/CompanyFinancialsSection';
import { CompanyFundamentalSection } from './company/CompanyFundamentalSection';
import { CompanyHealthSection } from './company/CompanyHealthSection';
import { CompanyProfileSection } from './company/CompanyProfileSection';
import { CompanyRightSidebar } from './company/CompanyRightSidebar';
import { useCompanyFinancialsViewModel } from './company/useCompanyFinancialsViewModel';
import { useCompanySupplementalData } from './company/useCompanySupplementalData';
import { useCompanyTabs } from './company/useCompanyTabs';

interface CompanyDetailProps {
    chartOnly?: boolean;
}

const DEFAULT_CHART_TICKER = 'VIC';

function normalizeStocksResponse(data: StocksResponse | undefined): Stock[] {
    if (!data) return [];
    return Array.isArray(data) ? data : data.results || [];
}


export default function CompanyDetail({ chartOnly = false }: CompanyDetailProps) {
    const { ticker } = useParams<{ ticker: string }>();
    const navigate = useNavigate();
    const effectiveTicker = (ticker || DEFAULT_CHART_TICKER).toUpperCase();
    const setLastViewedTicker = useRecentStore(state => state.setLastViewedTicker);
    const { isMobile, isCompactChart } = useViewportMode();
    const { tabs: companyTabs, activeTab, setActiveTab } = useCompanyTabs();
    const { company, isLoading } = useCompanyData(effectiveTicker);
    const {
        candleTimeframe,
        setCandleTimeframe,
        priceMode,
        setPriceMode,
        indicatorConfigs,
        setIndicatorConfigs,
        editingIndicator,
        setEditingIndicator,
        chartVisibleRange,
        setChartVisibleRange,
        selectedDrawingTool,
        setSelectedDrawingTool,
        drawingAction,
        chartSidebarTab,
        setChartSidebarTab,
        triggerDrawingAction,
    } = useCompanyChartState();

    useEffect(() => {
        if (effectiveTicker) {
            setLastViewedTicker(effectiveTicker);
        }
    }, [effectiveTicker, setLastViewedTicker]);
    const [isIndicatorSheetOpen, setIsIndicatorSheetOpen] = useState(false);
    const [isDrawingSheetOpen, setIsDrawingSheetOpen] = useState(false);
    const [isChartSidebarOpen, setIsChartSidebarOpen] = useState(false);
    const language = useLanguageStore(state => state.language);
    const locale = getLanguageLocale(language);
    const resetFilters = useFilterStore(state => state.reset);
    const { data: vn30Response } = useStocks({
        params: { ticker__in: VN30_TICKERS.join(','), limit: VN30_TICKERS.length },
        useStoreFilters: false,
    });
    const vn30Stocks = useMemo(() => normalizeStocksResponse(vn30Response), [vn30Response]);
    const supplemental = useCompanySupplementalData({
        ticker: effectiveTicker,
        activeTab,
        language,
    });
    const navigateToTicker = useCallback((nextTicker: string) => {
        const normalized = nextTicker.trim().toUpperCase();
        if (!normalized) return;
        navigate(chartOnly ? `/chart/${normalized}` : `/stocks/${normalized}`);
    }, [chartOnly, navigate]);
    const {
        currency,
        convert,
        formatNumber,
        formatFromVND,
        formatMarketCapFromVND,
    } = useCurrencyFormatter(locale);
    const isIndex = INDEX_LIST.some((idx) => idx.code === effectiveTicker);
    const currencyLabel = currency === 'VND' ? (t('unit.vnd', language) || 'VND') : currency;
    const financials = useCompanyFinancialsViewModel({
        ticker: effectiveTicker,
        language,
        currency,
        currencyLabel,
        convert,
    });
    const formatTradingPrice = useCallback(
        (value: number) => {
            if (!Number.isFinite(value) || value === 0) return '-';
            if (isIndex) {
                // Index values are actual points, no *1000
                return formatNumber(value, 2, true);
            }
            const vndValue = value * 1000;
            if (currency === 'VND') {
                return `${formatNumber(vndValue, 0, true)} đ`;
            }
            return formatFromVND(vndValue, { decimalsVND: 0, decimalsFX: 2 });
        },
        [currency, formatFromVND, formatNumber, isIndex]
    );
    const chartView = useCompanyChartViewModel({
        ticker: effectiveTicker,
        language,
        isIndex,
        formatNumber,
        candleTimeframe,
        priceMode,
        setPriceMode,
        indicatorConfigs,
        setIndicatorConfigs,
        setEditingIndicator,
    });

    useEffect(() => {
        return () => {
            resetFilters(true);
        };
    }, [resetFilters]);

    const healthTabLabel = t('company.health', language) || 'Health Score';
    const tabs = companyTabs.map((tab) => ({ id: tab.id, ...getCompanyTabLabels(tab.id, language, healthTabLabel) }));
    // Compact (phone + tablet < lg): fit chrome without desktop side rails.
    // Wide desktop: taller fixed workspace.
    const chartHeight = chartOnly
        ? (isCompactChart
            ? Math.max(280, Math.min(520, supplemental.viewportHeight - (isMobile ? 280 : 200)))
            : Math.max(520, supplemental.viewportHeight - 220))
        : isCompactChart
            ? 340
            : 420;

    if (isLoading) {
        return <CompanyLoadingState language={language} />;
    }

    return (
        // chartOnly: fill shell. Document tabs: scroll inside shell (data-page-scroll).
        <div
            data-page-scroll={chartOnly ? undefined : "true"}
            className={
                chartOnly
                    ? 'flex min-h-0 flex-1 flex-col overflow-hidden bg-background'
                    : 'min-h-0 flex-1 overflow-x-hidden overflow-y-auto bg-background'
            }
        >
            <main className={`min-w-0 ${chartOnly ? 'flex min-h-0 flex-1 flex-col' : ''}`}>
                <div className={`w-full ${chartOnly ? 'flex min-h-0 flex-1 flex-col' : ''}`}>
                    <div className={chartOnly ? 'flex min-h-0 w-full flex-1 flex-col px-0 py-0' : 'mx-auto max-w-[1664px] px-4 py-4 sm:px-6 sm:py-5 lg:px-8'}>

                        {!chartOnly && (
                            <>
                                <CompanyBreadcrumb ticker={effectiveTicker} language={language} />
                                <CompanyOverviewHeader
                                    company={company}
                                    ticker={effectiveTicker}
                                    language={language}
                                    formatTradingPrice={formatTradingPrice}
                                    formatNumber={formatNumber}
                                    formatMarketCapFromVND={formatMarketCapFromVND}
                                />
                                <CompanyTabsBar
                                    tabs={tabs}
                                    activeTab={activeTab}
                                    onSelectTab={setActiveTab}
                                />
                            </>
                        )}

                        {/* Responsive Workspace */}
                        <div className={chartOnly ? 'grid h-full min-h-0 grid-cols-1 xl:grid-cols-[minmax(0,1fr)_300px]' : 'grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_360px] xl:grid-cols-[minmax(0,1fr)_420px] gap-4 lg:gap-5'}>
                            <div className={`min-w-0 ${chartOnly ? 'flex h-full min-h-0 flex-col' : 'flex flex-col gap-4'}`}>
                                <div className={chartOnly ? 'flex min-h-0 flex-1 flex-col border-r border-[#2a2a2a] bg-[#0b0b0b] p-0 rounded-none' : 'bg-[#111111] border border-[#2a2a2a] p-3 sm:p-5 rounded-none'}>
                            {activeTab === 'chart' && (
                                <CompanyChartSection
                                    chartOnly={chartOnly}
                                    isMobile={isMobile}
                                    isCompactChart={isCompactChart}
                                    ticker={effectiveTicker}
                                    company={company}
                                    language={language}
                                    locale={locale}
                                    chartHeight={chartHeight}
                                    chartState={{
                                        candleTimeframe,
                                        priceMode,
                                        selectedDrawingTool,
                                        drawingAction,
                                        chartVisibleRange,
                                    }}
                                    chartData={{
                                        candles: chartView.candles,
                                        chartCandles: chartView.chartCandles,
                                        displayCandle: chartView.displayCandle,
                                        candlesLoading: chartView.candlesLoading,
                                        candlesLoadingMore: chartView.candlesLoadingMore,
                                        candlesHasMore: chartView.candlesHasMore,
                                        candlesError: chartView.candlesError,
                                        overlaySeries: chartView.indicatorRenderPlan.overlaySeries,
                                        panes: chartView.indicatorRenderPlan.panes,
                                    }}
                                    indicators={{
                                        configs: indicatorConfigs,
                                        getAddDisabledReason: chartView.getAddIndicatorDisabledReason,
                                    }}
                                    actions={{
                                        setCandleTimeframe,
                                        setPriceMode,
                                        setSelectedDrawingTool,
                                        triggerDrawingAction,
                                        setChartVisibleRange,
                                        setHoveredCandle: chartView.setHoveredCandle,
                                        loadMoreCandles: chartView.loadMoreCandles,
                                        addIndicator: chartView.addIndicator,
                                        toggleIndicator: chartView.toggleIndicator,
                                        setEditingIndicator,
                                        removeIndicator: chartView.removeIndicator,
                                        navigateToTicker,
                                        openIndicatorSheet: () => setIsIndicatorSheetOpen(true),
                                        openDrawingSheet: () => setIsDrawingSheetOpen(true),
                                        openChartSidebar: () => setIsChartSidebarOpen(true),
                                    }}
                                    formatters={{
                                        formatNumber,
                                        formatTradingPrice,
                                        priceFormatter: chartView.priceFormatter,
                                    }}
                                    adjustmentStatus={chartView.adjustmentStatus}
                                />
                            )}

                            {activeTab === 'fundamentals' && (
                                <CompanyFundamentalSection ticker={effectiveTicker} />
                            )}

                            {activeTab === 'financials' && (
                                <CompanyFinancialsSection
                                    language={language}
                                    selectedReportType={financials.selectedReportType}
                                    setSelectedReportType={financials.setSelectedReportType}
                                    selectedPeriodType={financials.selectedPeriodType}
                                    setSelectedPeriodType={financials.setSelectedPeriodType}
                                    sortOrder={financials.sortOrder}
                                    setSortOrder={financials.setSortOrder}
                                    periodLimit={financials.periodLimit}
                                    setPeriodLimit={financials.setPeriodLimit}
                                    displayUnit={financials.displayUnit}
                                    setDisplayUnit={financials.setDisplayUnit}
                                    showUnitDropdown={financials.showUnitDropdown}
                                    currencyLabel={currencyLabel}
                                    isCnTw={financials.isCnTw}
                                    reportsLoading={financials.reportsLoading}
                                    processedBCTT={financials.processedBCTT}
                                    processedReports={financials.processedReports}
                                    tableUnitLabel={financials.tableUnitLabel}
                                />
                            )}

                            {activeTab === 'health' && (
                                <CompanyHealthSection
                                    language={language}
                                    ticker={effectiveTicker}
                                    healthScoreData={supplemental.healthScoreData}
                                    healthScoreLoading={supplemental.healthScoreLoading}
                                    healthPeriodType={supplemental.healthPeriodType}
                                    setHealthPeriodType={supplemental.setHealthPeriodType}
                                    healthYear={supplemental.healthYear}
                                    setHealthYear={supplemental.setHealthYear}
                                    healthPeriod={supplemental.healthPeriod}
                                    setHealthPeriod={supplemental.setHealthPeriod}
                                    availableHealthPeriods={supplemental.availableHealthPeriods}
                                    formatHealthPeriodOption={supplemental.formatHealthPeriodOption}
                                />
                            )}

                            {!chartOnly && activeTab === 'dividends' && (
                                <CompanyDividendsSection ticker={effectiveTicker} locale={locale} />
                            )}

                            {!chartOnly && activeTab === 'events' && (
                                <CompanyEventsSection ticker={effectiveTicker} />
                            )}

                            {activeTab === 'profile' && (
                                <CompanyProfileSection
                                    company={company}
                                    ticker={effectiveTicker}
                                    language={language}
                                    locale={locale}
                                    profileSubTab={supplemental.profileSubTab}
                                    onProfileSubTabChange={supplemental.setProfileSubTab}
                                    ownershipData={supplemental.ownershipData}
                                    millionUnitLabel={financials.millionUnitLabel}
                                />
                            )}
                        </div>
                    </div>

                    {chartOnly ? (
                        <ChartOnlyWatchlist
                            stocks={vn30Stocks}
                            activeTicker={effectiveTicker}
                            language={language}
                            onSelect={navigateToTicker}
                            sidebarTab={chartSidebarTab}
                            setSidebarTab={setChartSidebarTab}
                        />
                    ) : (
                    <CompanyRightSidebar
                        company={company}
                        language={language}
                        formatNumber={formatNumber}
                        formatFromVND={formatFromVND}
                        formatMarketCapFromVND={formatMarketCapFromVND}
                    />
                    )}
                </div>
            </div>
        </div>
    </main>
    <MobileIndicatorSheet
        open={isIndicatorSheetOpen}
        onOpenChange={setIsIndicatorSheetOpen}
        configs={indicatorConfigs}
        onToggle={chartView.toggleIndicator}
        onEdit={setEditingIndicator}
        onRemove={chartView.removeIndicator}
        onAdd={chartView.addIndicator}
        getDisabledReason={chartView.getAddIndicatorDisabledReason}
    />
    <MobileDrawingSheet
        open={isDrawingSheetOpen}
        onOpenChange={setIsDrawingSheetOpen}
        selectedTool={selectedDrawingTool}
        language={language}
        onSelectTool={setSelectedDrawingTool}
        onAction={triggerDrawingAction}
    />
    <MobileChartSidebarDrawer
        open={isChartSidebarOpen}
        onOpenChange={setIsChartSidebarOpen}
        stocks={vn30Stocks}
        activeTicker={effectiveTicker}
        language={language}
        vn30Tickers={VN30_TICKERS}
        indexList={INDEX_LIST}
        onSelect={navigateToTicker}
    />
    <IndicatorSettingsDialog
        config={editingIndicator}
        onClose={() => setEditingIndicator(null)}
        onSave={chartView.saveEditedIndicator}
    />
</div>
    );
}
