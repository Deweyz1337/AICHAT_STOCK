import type {
    CustomData,
    CustomSeriesOptions,
    ICustomSeriesPaneRenderer,
    ICustomSeriesPaneView,
    PaneRendererCustomData,
    Time,
} from 'lightweight-charts'
import type { CanvasRenderingTarget2D } from 'fancy-canvas'
import type { FootprintSeriesData, FootprintSeriesOptions } from './footprintTypes'

type FootprintCustomData = CustomData<Time> & FootprintSeriesData
type FootprintCustomOptions = CustomSeriesOptions & FootprintSeriesOptions
type RgbTuple = [number, number, number]

export const defaultFootprintOptions: FootprintCustomOptions = {
    cellBuyColor: 'rgba(0, 200, 83, 0.26)',
    cellSellColor: 'rgba(255, 59, 48, 0.26)',
    cellNeutralColor: 'rgba(80, 80, 80, 0.24)',
    buyTextColor: '#b7f7cd',
    sellTextColor: '#ffb3ad',
    pocFillColor: 'rgba(255, 184, 0, 0.32)',
    sideProfileColor: 'rgba(109, 34, 255, 0.86)',
    deltaPositiveColor: '#00c853',
    deltaNegativeColor: '#ff3b30',
    gridColor: 'rgba(148, 163, 184, 0.22)',
    textColor: '#e2e2e2',
    fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
    minTextCellWidth: 42,
    minTextCellHeight: 12,
    imbalanceRatio: 2.5,
    showCellText: true,
    showDeltaFooter: true,
    showImbalance: true,
    showSideProfile: true,
    title: '',
    visible: true,
    lastValueVisible: false,
    priceLineVisible: false,
    priceLineSource: 0,
    priceLineWidth: 1,
    priceLineColor: '',
    priceLineStyle: 2,
    color: '#e2e2e2',
    baseLineVisible: false,
    baseLineWidth: 1,
    baseLineColor: '#2a2a2a',
    baseLineStyle: 0,
    priceFormat: {
        type: 'price',
        precision: 0,
        minMove: 1,
    },
}

export class FootprintPaneView implements ICustomSeriesPaneView<Time, FootprintCustomData, FootprintCustomOptions> {
    private rendererInstance = new FootprintRenderer()

    renderer(): ICustomSeriesPaneRenderer {
        return this.rendererInstance
    }

    update(data: PaneRendererCustomData<Time, FootprintCustomData>, seriesOptions: FootprintCustomOptions): void {
        this.rendererInstance.update(data, seriesOptions)
    }

    priceValueBuilder(plotRow: FootprintCustomData): number[] {
        if (plotRow.cells.length === 0) {
            return [plotRow.low, plotRow.high, plotRow.close]
        }

        let minCell = Math.min(plotRow.low, plotRow.high, plotRow.close, plotRow.cells[0].price)
        let maxCell = Math.max(plotRow.low, plotRow.high, plotRow.close, plotRow.cells[0].price)

        for (const cell of plotRow.cells) {
            minCell = Math.min(minCell, cell.price)
            maxCell = Math.max(maxCell, cell.price)
        }

        const lower = minCell - plotRow.priceStep * 1.5
        const upper = maxCell + plotRow.priceStep / 2

        return [lower, upper, plotRow.close]
    }

    isWhitespace(data: FootprintCustomData | { time: Time }): data is { time: Time } {
        return !('cells' in data)
    }

    defaultOptions(): FootprintCustomOptions {
        return defaultFootprintOptions
    }
}

class FootprintRenderer implements ICustomSeriesPaneRenderer {
    private data: PaneRendererCustomData<Time, FootprintCustomData> | null = null
    private options: FootprintCustomOptions = defaultFootprintOptions
    private colorCache = buildColorCache(defaultFootprintOptions)

    update(data: PaneRendererCustomData<Time, FootprintCustomData>, options: FootprintCustomOptions): void {
        this.data = data
        this.options = options
        this.colorCache = buildColorCache(options)
    }

    draw(target: CanvasRenderingTarget2D, priceToCoordinate: (price: number) => number | null): void {
        const data = this.data
        if (!data || !data.visibleRange) return

        target.useBitmapCoordinateSpace((scope) => {
            const ctx = scope.context
            const hRatio = scope.horizontalPixelRatio
            const vRatio = scope.verticalPixelRatio
            const from = Math.max(0, data.visibleRange!.from)
            const to = Math.min(data.bars.length, data.visibleRange!.to)
            const effectiveBarSpacing = data.barSpacing * data.conflationFactor
            const columnWidth = Math.max(4, effectiveBarSpacing * 0.9)

            ctx.font = `${Math.max(9, Math.floor(10 * vRatio))}px ${this.options.fontFamily}`
            ctx.textBaseline = 'middle'

            for (let i = from; i < to; i += 1) {
                const item = data.bars[i]
                const bar = item.originalData
                const xCenter = item.x * hRatio
                const xLeft = Math.round(xCenter - (columnWidth * hRatio) / 2)
                const width = Math.max(2, Math.round(columnWidth * hRatio))
                const profileGap = this.options.showSideProfile ? Math.max(1, Math.round(2 * hRatio)) : 0
                const profileWidth = this.options.showSideProfile
                    ? Math.max(4, Math.round(width * 0.34))
                    : 0
                const ladderWidth = Math.max(2, width - profileWidth - profileGap)

                this.drawCells(ctx, bar, xLeft, ladderWidth, profileWidth, profileGap, hRatio, vRatio, priceToCoordinate)
                if (this.options.showDeltaFooter) {
                    this.drawDeltaFooter(ctx, bar, xLeft, ladderWidth, vRatio, priceToCoordinate)
                }
            }
        })
    }

    private drawCells(
        ctx: CanvasRenderingContext2D,
        bar: FootprintCustomData,
        xLeft: number,
        width: number,
        profileWidth: number,
        profileGap: number,
        hRatio: number,
        vRatio: number,
        priceToCoordinate: (price: number) => number | null
    ): void {
        let maxTotal = 1
        for (const cell of bar.cells) {
            maxTotal = Math.max(maxTotal, finitePositive(cell.total))
        }

        for (const cell of bar.cells) {
            const yTopRaw = priceToCoordinate(cell.price + bar.priceStep / 2)
            const yBottomRaw = priceToCoordinate(cell.price - bar.priceStep / 2)
            if (yTopRaw === null || yBottomRaw === null) continue

            const yTop = Math.round(Math.min(yTopRaw, yBottomRaw) * vRatio)
            const yBottom = Math.round(Math.max(yTopRaw, yBottomRaw) * vRatio)
            const height = Math.max(1, yBottom - yTop)
            const alpha = Math.max(0.18, Math.min(0.9, finitePositive(cell.total) / maxTotal))

            ctx.fillStyle = this.cellColor(cell, alpha)
            ctx.fillRect(xLeft, yTop, width, height)

            if (bar.pocPrice === cell.price) {
                ctx.fillStyle = this.options.pocFillColor
                ctx.fillRect(xLeft, yTop, width, height)
            }

            if (this.options.showImbalance) {
                this.drawImbalanceMarker(ctx, cell, xLeft, yTop, width, height)
            }

            ctx.strokeStyle = this.options.gridColor
            ctx.strokeRect(xLeft, yTop, width, height)

            if (this.options.showSideProfile && profileWidth > 0) {
                this.drawSideProfileBar(ctx, cell, maxTotal, xLeft + width + profileGap, yTop, profileWidth, height)
            }

            if (
                this.options.showCellText &&
                width >= this.options.minTextCellWidth * hRatio &&
                height >= this.options.minTextCellHeight * vRatio
            ) {
                this.drawCellText(ctx, cell, xLeft, yTop, width, height)
            }
        }
    }

    private drawSideProfileBar(
        ctx: CanvasRenderingContext2D,
        cell: FootprintCustomData['cells'][number],
        maxTotal: number,
        xLeft: number,
        yTop: number,
        maxWidth: number,
        height: number
    ): void {
        const total = finitePositive(cell.total)
        if (total <= 0) return

        const barWidth = Math.max(1, Math.round((total / maxTotal) * maxWidth))
        ctx.fillStyle = colorWithAlpha(this.colorCache.profile, this.options.sideProfileColor, 0.9)
        ctx.fillRect(xLeft, yTop + Math.max(0, Math.floor(height * 0.2)), barWidth, Math.max(1, Math.ceil(height * 0.6)))
    }

    private drawImbalanceMarker(
        ctx: CanvasRenderingContext2D,
        cell: FootprintCustomData['cells'][number],
        xLeft: number,
        yTop: number,
        width: number,
        height: number
    ): void {
        const ratio = Math.max(1.01, this.options.imbalanceRatio)
        const buy = finitePositive(cell.buy)
        const sell = finitePositive(cell.sell)
        const buyDominant = (sell > 0 && buy / sell >= ratio) || (sell === 0 && buy > 0)
        const sellDominant = !buyDominant && ((buy > 0 && sell / buy >= ratio) || (buy === 0 && sell > 0))
        const markerWidth = Math.max(2, Math.round(width * 0.08))

        if (sellDominant) {
            ctx.fillStyle = this.options.deltaNegativeColor
            ctx.fillRect(xLeft, yTop, markerWidth, height)
        }

        if (buyDominant) {
            ctx.fillStyle = this.options.deltaPositiveColor
            ctx.fillRect(xLeft + width - markerWidth, yTop, markerWidth, height)
        }
    }

    private drawCellText(
        ctx: CanvasRenderingContext2D,
        cell: FootprintCustomData['cells'][number],
        xLeft: number,
        yTop: number,
        width: number,
        height: number
    ): void {
        const midY = yTop + height / 2
        ctx.fillStyle = this.options.sellTextColor
        ctx.textAlign = 'left'
        ctx.fillText(compactVolume(cell.sell), xLeft + 3, midY, width / 2 - 4)
        ctx.fillStyle = this.options.buyTextColor
        ctx.textAlign = 'right'
        ctx.fillText(compactVolume(cell.buy), xLeft + width - 3, midY, width / 2 - 4)
    }

    private drawDeltaFooter(
        ctx: CanvasRenderingContext2D,
        bar: FootprintCustomData,
        xLeft: number,
        width: number,
        vRatio: number,
        priceToCoordinate: (price: number) => number | null
    ): void {
        const yRaw = priceToCoordinate(bar.low)
        if (yRaw === null) return
        const y = Math.round(yRaw * vRatio + 8 * vRatio)
        ctx.fillStyle = bar.delta >= 0 ? this.options.deltaPositiveColor : this.options.deltaNegativeColor
        ctx.fillRect(xLeft, y, width, Math.max(3, Math.round(4 * vRatio)))
    }

    private cellColor(cell: FootprintCustomData['cells'][number], alpha: number): string {
        if (cell.delta > 0) return colorWithAlpha(this.colorCache.buy, this.options.cellBuyColor, alpha)
        if (cell.delta < 0) return colorWithAlpha(this.colorCache.sell, this.options.cellSellColor, alpha)
        return colorWithAlpha(this.colorCache.neutral, this.options.cellNeutralColor, alpha)
    }
}

function buildColorCache(options: FootprintCustomOptions): { buy: RgbTuple | null; sell: RgbTuple | null; neutral: RgbTuple | null; profile: RgbTuple | null } {
    return {
        buy: parseColor(options.cellBuyColor),
        sell: parseColor(options.cellSellColor),
        neutral: parseColor(options.cellNeutralColor),
        profile: parseColor(options.sideProfileColor),
    }
}

function colorWithAlpha(rgb: RgbTuple | null, fallback: string, alpha: number): string {
    const nextAlpha = Math.max(0, Math.min(1, Number.isFinite(alpha) ? alpha : 0.18))
    if (!rgb) return fallback
    return `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${nextAlpha})`
}

function parseColor(color: string): RgbTuple | null {
    const value = color.trim()
    const rgba = value.match(/^rgba\(\s*([^,]+),\s*([^,]+),\s*([^,]+),\s*[^)]+\)$/i)
    if (rgba) return [Number(rgba[1]), Number(rgba[2]), Number(rgba[3])]

    const rgb = value.match(/^rgb\(\s*([^,]+),\s*([^,]+),\s*([^,]+)\s*\)$/i)
    if (rgb) return [Number(rgb[1]), Number(rgb[2]), Number(rgb[3])]

    const hex = value.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i)
    if (!hex) return null

    const normalized =
        hex[1].length === 3
            ? hex[1]
                  .split('')
                  .map((char) => char + char)
                  .join('')
            : hex[1]
    return [
        Number.parseInt(normalized.slice(0, 2), 16),
        Number.parseInt(normalized.slice(2, 4), 16),
        Number.parseInt(normalized.slice(4, 6), 16),
    ]
}

function finitePositive(value: number): number {
    return Number.isFinite(value) && value > 0 ? value : 0
}

function compactVolume(value: number): string {
    if (Math.abs(value) >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`
    if (Math.abs(value) >= 1_000) return `${Math.round(value / 1_000)}K`
    return String(Math.round(value))
}
