/**
 * Factor IC — Category Taxonomy (7 groups)
 *
 * Decisions:
 *   - Fund212 (Value × Momentum composite) → classified as Value ("Value catalyst")
 *   - Alpha096 → included normally (user has fixed the data issue)
 *   - 7 categories maintained — Microstructure ≠ Liquidity, Technical ≠ others
 */

export type CategoryKey =
    | 'reversal'
    | 'momentum'
    | 'value'
    | 'liquidity'
    | 'volatility'
    | 'microstructure'
    | 'technical'

export interface FactorCategory {
    key: CategoryKey
    icon: string
    labelVi: string
    labelEn: string
    labelCn: string
    labelTw: string
    factors: string[]
}

export const FACTOR_CATEGORIES: FactorCategory[] = [
    {
        key: 'reversal',
        icon: '📉',
        labelVi: 'Đảo chiều',
        labelEn: 'Reversal',
        labelCn: '反转',
        labelTw: '反轉',
        factors: [
            'Alpha001', 'Alpha046', 'Alpha051', 'Alpha068', 'Alpha086',
            'CF128', 'CF165', 'CF177', 'CF171',
            'GTJA048', 'GTJA129', 'GTJA157',
        ],
    },
    {
        key: 'momentum',
        icon: '📈',
        labelVi: 'Xu hướng',
        labelEn: 'Momentum',
        labelCn: '动量',
        labelTw: '動量',
        factors: [
            'CF130', 'GTJA069', 'GTJA084', 'GTJA112', 'GTJA116', 'GTJA172',
        ],
    },
    {
        key: 'value',
        icon: '💰',
        labelVi: 'Định giá',
        labelEn: 'Value',
        labelCn: '价值',
        labelTw: '價值',
        factors: [
            'Fund201', 'Fund212', 'CF103', 'CF105', 'CF106', 'CF132',
        ],
    },
    {
        key: 'liquidity',
        icon: '💧',
        labelVi: 'Thanh khoản',
        labelEn: 'Volume & Liquidity',
        labelCn: '流动性',
        labelTw: '流動性',
        factors: [
            'Alpha002', 'Alpha028', 'Alpha061', 'Alpha094', 'Alpha096',
            'GTJA179', 'Fund208',
        ],
    },
    {
        key: 'volatility',
        icon: '🌊',
        labelVi: 'Biến động',
        labelEn: 'Volatility',
        labelCn: '波动率',
        labelTw: '波動率',
        factors: [
            'Alpha034', 'CF122', 'CF124', 'CF150', 'GTJA165', 'GTJA183',
        ],
    },
    {
        key: 'microstructure',
        icon: '🔬',
        labelVi: 'Vi cấu trúc',
        labelEn: 'Microstructure',
        labelCn: '微观结构',
        labelTw: '微觀結構',
        factors: [
            'Alpha011', 'Alpha025', 'Alpha067', 'Alpha069', 'Alpha100', 'GTJA002',
        ],
    },
    {
        key: 'technical',
        icon: '⚙️',
        labelVi: 'Kỹ thuật',
        labelEn: 'Technical',
        labelCn: '技术复合',
        labelTw: '技術複合',
        factors: [
            'Alpha019', 'GTJA054', 'GTJA124', 'GTJA137',
        ],
    },
]

// Lookup: factor name → category key
const _factorToCategoryMap = new Map<string, CategoryKey>()
for (const cat of FACTOR_CATEGORIES) {
    for (const f of cat.factors) {
        _factorToCategoryMap.set(f, cat.key)
    }
}

export function getCategoryForFactor(factorName: string): CategoryKey | null {
    return _factorToCategoryMap.get(factorName) ?? null
}

export function getCategoryLabel(cat: FactorCategory, lang: string): string {
    switch (lang) {
        case 'vi': return cat.labelVi
        case 'cn': return cat.labelCn
        case 'tw': return cat.labelTw
        default:   return cat.labelEn
    }
}

/**
 * Factors with DIRECTION_FLIP status — IC dương overall nhưng gần đây đổi chiều.
 * This list is used for ⚠️ warning badges on the UI.
 * (Sourced from plan Section 2.3)
 */
export const DIRECTION_FLIP_FACTORS = new Set([
    'Fund212', 'GTJA069', 'CF130', 'CF165', 'GTJA112',
    'GTJA116', 'GTJA165', 'CF128', 'GTJA048', 'Alpha019', 'CF103',
])
