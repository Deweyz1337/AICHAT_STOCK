import { useEffect, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useFilterStore, type RangeFilter } from '../store/filterStore'
import type {
    BBPosition,
    MACDSignal,
    MADirection,
    MAType,
    PriceChangePeriod,
} from '../../types/stock'

const numberParam = (params: URLSearchParams, key: string) => {
    const value = params.get(key)
    if (value == null || value === '') return undefined
    const parsed = Number(value)
    return Number.isFinite(parsed) ? parsed : undefined
}

const readRange = (params: URLSearchParams, minKey: string, maxKey: string): RangeFilter | undefined => {
    const min = numberParam(params, minKey)
    const max = numberParam(params, maxKey)
    return min === undefined && max === undefined ? undefined : { min, max }
}

const setRangeParams = (params: URLSearchParams, minKey: string, maxKey: string, value?: RangeFilter) => {
    if (value?.min !== undefined) params.set(minKey, String(value.min))
    if (value?.max !== undefined) params.set(maxKey, String(value.max))
}

export function useFilterUrlSync() {
    const [searchParams, setSearchParams] = useSearchParams()
    const initializedRef = useRef(false)

    const state = useFilterStore()

    useEffect(() => {
        if (initializedRef.current) return
        initializedRef.current = true

        const ex = searchParams.get('exchange')
        if (ex) state.setExchanges(ex.split(',').filter(Boolean))

        state.setPEFilter(readRange(searchParams, 'pe_min', 'pe_max'))
        state.setPBFilter(readRange(searchParams, 'pb_min', 'pb_max'))
        state.setROEFilter(readRange(searchParams, 'roe_min', 'roe_max'))
        state.setROAFilter(readRange(searchParams, 'roa_min', 'roa_max'))
        state.setMarketCapFilter(readRange(searchParams, 'mc_min', 'mc_max'))
        state.setVolumeFilter(readRange(searchParams, 'vol_min', 'vol_max'))
        state.setFreeFloatFilter(readRange(searchParams, 'ff_min', 'ff_max'))
        state.setRSIFilter(readRange(searchParams, 'rsi_min', 'rsi_max'))
        state.setEPSFilter(readRange(searchParams, 'eps_min', 'eps_max'))
        state.setPSFilter(readRange(searchParams, 'ps_min', 'ps_max'))
        state.setEVEbitdaFilter(readRange(searchParams, 'ev_ebitda_min', 'ev_ebitda_max'))
        state.setPEGFilter(readRange(searchParams, 'peg_min', 'peg_max'))
        state.setDebtEquityFilter(readRange(searchParams, 'debt_equity_min', 'debt_equity_max'))
        state.setGrossMarginFilter(readRange(searchParams, 'gross_margin_min', 'gross_margin_max'))
        state.setNetMarginFilter(readRange(searchParams, 'net_margin_min', 'net_margin_max'))
        state.setRevenueGrowthFilter(readRange(searchParams, 'revenue_growth_min', 'revenue_growth_max'))
        state.setProfitGrowthFilter(readRange(searchParams, 'profit_growth_min', 'profit_growth_max'))
        state.setCurrentRatioFilter(readRange(searchParams, 'current_ratio_min', 'current_ratio_max'))
        state.setDividendYieldFilter(readRange(searchParams, 'div_yield_min', 'div_yield_max'))

        const chgPeriod = searchParams.get('chg_period') as PriceChangePeriod | null
        const chgMin = numberParam(searchParams, 'chg_min')
        const chgMax = numberParam(searchParams, 'chg_max')
        if (chgPeriod || chgMin !== undefined || chgMax !== undefined) {
            state.setPriceChangeFilter({ period: chgPeriod || '1d', min: chgMin, max: chgMax })
        }

        const maType = searchParams.get('ma_type') as MAType | null
        const maDir = searchParams.get('ma_dir') as MADirection | null
        if (maType && maDir) state.setMAFilter({ type: maType, direction: maDir })

        const macdSignal = searchParams.get('macd_signal') as MACDSignal | null
        if (macdSignal) state.setMACDFilter({ signal: macdSignal })

        const bbPosition = searchParams.get('bb_pos') as BBPosition | null
        if (bbPosition) state.setBBFilter({ position: bbPosition })

        state.setICBLevel1(searchParams.get('icb_l1'))
        state.setICBLevel2(searchParams.get('icb_l2'))
        state.setICBLevel3(searchParams.get('icb_l3'))
        state.setICBLevel4(searchParams.get('icb_l4'))
    }, [searchParams, state])

    useEffect(() => {
        if (!initializedRef.current) return

        const params = new URLSearchParams()
        if (state.exchange?.length) params.set('exchange', state.exchange.join(','))
        setRangeParams(params, 'pe_min', 'pe_max', state.peFilter)
        setRangeParams(params, 'pb_min', 'pb_max', state.pbFilter)
        setRangeParams(params, 'roe_min', 'roe_max', state.roeFilter)
        setRangeParams(params, 'roa_min', 'roa_max', state.roaFilter)
        setRangeParams(params, 'mc_min', 'mc_max', state.marketCapFilter)
        setRangeParams(params, 'vol_min', 'vol_max', state.volumeFilter)
        setRangeParams(params, 'ff_min', 'ff_max', state.freeFloatFilter)
        setRangeParams(params, 'rsi_min', 'rsi_max', state.rsiFilter)
        setRangeParams(params, 'eps_min', 'eps_max', state.epsFilter)
        setRangeParams(params, 'ps_min', 'ps_max', state.psFilter)
        setRangeParams(params, 'ev_ebitda_min', 'ev_ebitda_max', state.evEbitdaFilter)
        setRangeParams(params, 'peg_min', 'peg_max', state.pegFilter)
        setRangeParams(params, 'debt_equity_min', 'debt_equity_max', state.debtEquityFilter)
        setRangeParams(params, 'gross_margin_min', 'gross_margin_max', state.grossMarginFilter)
        setRangeParams(params, 'net_margin_min', 'net_margin_max', state.netMarginFilter)
        setRangeParams(params, 'revenue_growth_min', 'revenue_growth_max', state.revenueGrowthFilter)
        setRangeParams(params, 'profit_growth_min', 'profit_growth_max', state.profitGrowthFilter)
        setRangeParams(params, 'current_ratio_min', 'current_ratio_max', state.currentRatioFilter)
        setRangeParams(params, 'div_yield_min', 'div_yield_max', state.dividendYieldFilter)

        if (state.priceChangeFilter) {
            params.set('chg_period', state.priceChangeFilter.period)
            if (state.priceChangeFilter.min !== undefined) params.set('chg_min', String(state.priceChangeFilter.min))
            if (state.priceChangeFilter.max !== undefined) params.set('chg_max', String(state.priceChangeFilter.max))
        }
        if (state.maFilter) {
            params.set('ma_type', state.maFilter.type)
            params.set('ma_dir', state.maFilter.direction)
        }
        if (state.macdFilter) params.set('macd_signal', state.macdFilter.signal)
        if (state.bbFilter) params.set('bb_pos', state.bbFilter.position)

        if (state.icb_level1) params.set('icb_l1', state.icb_level1)
        if (state.icb_level2) params.set('icb_l2', state.icb_level2)
        if (state.icb_level3) params.set('icb_l3', state.icb_level3)
        if (state.icb_level4) params.set('icb_l4', state.icb_level4)

        setSearchParams(params, { replace: true })
    }, [
        state.exchange, state.peFilter, state.pbFilter, state.roeFilter, state.roaFilter,
        state.marketCapFilter, state.volumeFilter, state.priceChangeFilter, state.freeFloatFilter,
        state.rsiFilter, state.maFilter, state.macdFilter, state.bbFilter, state.epsFilter,
        state.psFilter, state.evEbitdaFilter, state.pegFilter, state.debtEquityFilter,
        state.grossMarginFilter, state.netMarginFilter, state.revenueGrowthFilter,
        state.profitGrowthFilter, state.currentRatioFilter, state.dividendYieldFilter,
        state.icb_level1, state.icb_level2, state.icb_level3, state.icb_level4, setSearchParams,
    ])
}
