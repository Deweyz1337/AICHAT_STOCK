# TradingWeb Session I18n Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Localize every user-facing string added or changed in the 2026-06-08 session: the chart-only route, TradingView-like drawing toolbar, VN30 watchlist, indicator add/manage/settings UI, drawing measurement/position labels, company dividend tab, and corporate events tab. Vietnamese, English, Simplified Chinese, and Traditional Chinese must all be covered through the existing translation system.

**Architecture:** Keep translation ownership in `frontend/src/lib/i18n/translations.ts`. Components read `language` from `useLanguageStore` or receive localized text through props. Data adapters must stop emitting Vietnamese UI labels and instead emit stable translation keys plus raw values. Catalog files must carry `labelKey` fields instead of display labels. Tests assert that all new keys exist for all four languages and that the newly implemented feature files no longer own hardcoded display copy.

**Tech Stack:** React, TypeScript, Zustand language store, Vite, `tsx` test runner, existing `t()` translation helper extended with a small template formatter.

---

## Current Context

The affected files currently include:

- `frontend/src/components/layout/TerminalHeader.tsx` uses `t('nav.chartView', language)`, but `nav.chartView` is missing from `translations.ts`.
- `frontend/src/pages/CompanyDetail.tsx` owns chart-only UI, VN30 watchlist, drawing toolbar, price mode buttons, drawing action titles, and company tabs.
- `frontend/src/lib/chartDrawing/toolCatalog.ts` stores group/tool display strings as `label`.
- `frontend/src/components/company/CandleVolumeChart.tsx` renders measurement, long position, and short position labels.
- `frontend/src/components/company/chart/IndicatorToolbar.tsx`, `IndicatorLegend.tsx`, and `IndicatorSettingsDialog.tsx` contain hardcoded indicator UI strings.
- `frontend/src/lib/indicators/manager.ts` returns hardcoded Vietnamese limit reasons.
- `frontend/src/lib/indicators/registry.ts` stores English display names.
- `frontend/src/lib/companyTimeline/adapter.ts` builds Vietnamese dividend/event titles and detail labels.
- `frontend/src/components/company/timeline/CompanyTimeline.tsx` renders hardcoded loading/error/price-adjusting labels.
- `frontend/src/components/company/tabs/CompanyDividendsTab.tsx` and `CompanyCorporateEventsTab.tsx` contain hardcoded summary/filter/empty-state labels.

Existing verification from the previous implementation passed:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npx.cmd -y tsx tests/drawingHistory.test.ts
npx.cmd -y tsx tests/companyTimeline.test.ts
npm.cmd run build
```

---

## File Structure

Create or modify these files:

```text
frontend/src/lib/i18n/translations.ts
frontend/src/lib/store/languageStore.ts
frontend/src/lib/chartDrawing/toolCatalog.ts
frontend/src/lib/chartDrawing/metrics.ts
frontend/src/lib/indicators/types.ts
frontend/src/lib/indicators/registry.ts
frontend/src/lib/indicators/manager.ts
frontend/src/pages/CompanyDetail.tsx
frontend/src/components/layout/TerminalHeader.tsx
frontend/src/components/company/CandleVolumeChart.tsx
frontend/src/components/company/chart/IndicatorToolbar.tsx
frontend/src/components/company/chart/IndicatorLegend.tsx
frontend/src/components/company/chart/IndicatorSettingsDialog.tsx
frontend/src/components/company/timeline/CompanyTimeline.tsx
frontend/src/components/company/tabs/CompanyDividendsTab.tsx
frontend/src/components/company/tabs/CompanyCorporateEventsTab.tsx
frontend/src/lib/companyTimeline/types.ts
frontend/src/lib/companyTimeline/adapter.ts
frontend/tests/companyTimeline.test.ts
frontend/tests/i18nSessionFeatures.test.ts
```

---

## Task 1: Add Failing I18n Coverage Test

- [ ] Create `frontend/tests/i18nSessionFeatures.test.ts`.
- [ ] Assert every required session translation key exists and has non-empty `vi`, `en`, `cn`, and `tw`.
- [ ] Assert drawing catalog groups/tools expose `labelKey`.
- [ ] Assert indicator definitions expose `labelKey`.
- [ ] Scan only the affected implementation files, not `translations.ts`, for known hardcoded strings that should move to i18n.
- [ ] Run the test and confirm it fails before implementation.

Use this exact test file:

```ts
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';
import { translations, type Language } from '../src/lib/i18n/translations';
import { CHART_DRAWING_TOOL_GROUPS } from '../src/lib/chartDrawing/toolCatalog';
import { INDICATOR_CODES, INDICATOR_REGISTRY } from '../src/lib/indicators/registry';

const __dirname = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(__dirname, '..');
const languages: Language[] = ['vi', 'en', 'cn', 'tw'];

const requiredKeys = [
    'nav.chartView',
    'chart.workspace.symbol',
    'chart.workspace.name',
    'chart.workspace.changePct',
    'chart.workspace.vn30',
    'chart.workspace.symbolCount',
    'chart.workspace.searchSymbol',
    'chart.workspace.adjusted',
    'chart.workspace.unadjusted',
    'chart.drawing.action.cursor',
    'chart.drawing.action.crosshair',
    'chart.drawing.action.undo',
    'chart.drawing.action.redo',
    'chart.drawing.action.deleteSelected',
    'chart.drawing.action.clearAll',
    'chart.drawing.group.lines',
    'chart.drawing.group.channels',
    'chart.drawing.group.fibonacci',
    'chart.drawing.group.forecasting',
    'chart.drawing.group.annotation',
    'chart.measure.longPosition',
    'chart.measure.shortPosition',
    'chart.measure.target',
    'chart.measure.stop',
    'chart.measure.riskReward',
    'chart.measure.bars',
    'chart.indicator.button',
    'chart.indicator.title',
    'chart.indicator.addTitle',
    'chart.indicator.collapse',
    'chart.indicator.openManager',
    'chart.indicator.hide',
    'chart.indicator.show',
    'chart.indicator.settings',
    'chart.indicator.remove',
    'chart.indicator.settingsTitle',
    'chart.indicator.color',
    'chart.indicator.cancel',
    'chart.indicator.save',
    'chart.indicator.close',
    'chart.indicator.limit.active',
    'chart.indicator.limit.series',
    'chart.indicator.limit.panes',
    'chart.indicator.name.SMA',
    'chart.indicator.name.EMA',
    'chart.indicator.name.BB',
    'chart.indicator.name.RSI',
    'chart.indicator.name.MACD',
    'chart.indicator.name.ATR',
    'company.timeline.loading',
    'company.timeline.errorPrefix',
    'company.timeline.priceAdjusting',
    'company.timeline.cashDividendTitle',
    'company.timeline.exrightDate',
    'company.timeline.recordDate',
    'company.timeline.paymentDate',
    'company.timeline.cashPerShare',
    'company.timeline.previousPrice',
    'company.timeline.actualYield',
    'company.timeline.eventDate',
    'company.timeline.eventType',
    'company.timeline.eventCode',
    'company.timeline.publicDate',
    'company.timeline.paymentOrIssueDate',
    'company.timeline.stockRatio',
    'company.timeline.rightsRatio',
    'company.timeline.rightsIssuePrice',
    'company.timeline.yes',
    'company.timeline.no',
    'company.dividends.totalCash',
    'company.dividends.latestYield',
    'company.dividends.latestDividend',
    'company.dividends.latestExrightDate',
    'company.dividends.emptyTitle',
    'company.dividends.emptyDescription',
    'company.events.filter.all',
    'company.events.filter.priceAdjusting',
    'company.events.filter.dividendIssuance',
    'company.events.filter.meetings',
    'company.events.totalEvents',
    'company.events.priceAdjustingCount',
    'company.events.emptyTitle',
    'company.events.emptyDescription',
];

for (const key of requiredKeys) {
    const entry = translations[key];
    assert.ok(entry, `Missing translation key: ${key}`);
    for (const language of languages) {
        assert.ok(entry[language]?.trim(), `Missing ${language} translation for ${key}`);
    }
}

for (const group of CHART_DRAWING_TOOL_GROUPS) {
    assert.equal(typeof group.labelKey, 'string', `Group ${group.iconKey} must expose labelKey`);
    assert.ok(translations[group.labelKey], `Missing group translation: ${group.labelKey}`);
    assert.equal((group as { label?: string }).label, undefined, `Group ${group.iconKey} must not expose display label`);
    for (const tool of group.tools) {
        assert.equal(typeof tool.labelKey, 'string', `Tool ${tool.id} must expose labelKey`);
        assert.ok(translations[tool.labelKey], `Missing tool translation: ${tool.labelKey}`);
        assert.equal((tool as { label?: string }).label, undefined, `Tool ${tool.id} must not expose display label`);
    }
}

for (const code of INDICATOR_CODES) {
    const definition = INDICATOR_REGISTRY[code];
    assert.equal(definition.labelKey, `chart.indicator.name.${code}`);
    assert.ok(translations[definition.labelKey], `Missing indicator translation: ${definition.labelKey}`);
}

const scannedFiles = [
    'src/pages/CompanyDetail.tsx',
    'src/components/company/CandleVolumeChart.tsx',
    'src/components/company/chart/IndicatorToolbar.tsx',
    'src/components/company/chart/IndicatorLegend.tsx',
    'src/components/company/chart/IndicatorSettingsDialog.tsx',
    'src/components/company/timeline/CompanyTimeline.tsx',
    'src/components/company/tabs/CompanyDividendsTab.tsx',
    'src/components/company/tabs/CompanyCorporateEventsTab.tsx',
    'src/lib/companyTimeline/adapter.ts',
    'src/lib/indicators/manager.ts',
];

const bannedLiterals = [
    'aria-label="Symbol"',
    '>Symbol<',
    '>Name<',
    '>Chg%</',
    '>VN30<',
    'title="Undo"',
    'title="Redo"',
    'Delete selected',
    'Clear all',
    'Chi bao',
    'Indicators (',
    'Cấu hình chỉ báo',
    'Cấu hình',
    'Màu',
    'Hủy',
    'Lưu',
    'Tổng tiền mặt',
    'Yield gần nhất',
    'Cổ tức gần nhất',
    'Ngày GDKHQ gần nhất',
    'Tất cả',
    'ĐHĐCĐ',
    'Tổng sự kiện',
    'Điều chỉnh giá',
    'Cổ tức tiền mặt',
    'Ngày GDKHQ',
    'Nguồn',
    'Target',
    'Stop',
    'Long position',
    'Short position',
];

for (const file of scannedFiles) {
    const content = readFileSync(resolve(repoRoot, file), 'utf8');
    for (const literal of bannedLiterals) {
        assert.equal(content.includes(literal), false, `${file} still contains hardcoded UI literal: ${literal}`);
    }
}

console.log('session i18n feature coverage ok');
```

Expected failing command:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npx.cmd -y tsx tests/i18nSessionFeatures.test.ts
```

Expected failure shape:

```text
AssertionError [ERR_ASSERTION]: Missing translation key: nav.chartView
```

---

## Task 2: Extend Translation API With Template Formatting

- [ ] Modify `frontend/src/lib/i18n/translations.ts`.
- [ ] Export `formatTranslation`.
- [ ] Re-export it from `frontend/src/lib/store/languageStore.ts`.
- [ ] Keep `t()` behavior unchanged for existing callers.

Add this function below `t()`:

```ts
export function formatTranslation(
    key: string,
    language: Language,
    values: Record<string, string | number>
): string {
    const template = t(key, language);
    return template.replace(/\{(\w+)\}/g, (_, token: string) => {
        const value = values[token];
        return value === undefined || value === null ? '' : String(value);
    });
}
```

Update the store export:

```ts
export { t, createTranslator, formatTranslation, translations } from '../i18n/translations';
```

---

## Task 3: Add Translation Namespaces For Session Features

- [ ] Add `nav.chartView` to the merged translations.
- [ ] Add one new `const chartSession: TranslationDict`.
- [ ] Add one new `const companyTimelineSession: TranslationDict`.
- [ ] Spread both objects into `translations`.
- [ ] Do not remove existing keys such as `company.chartView`, `company.dividends`, or `company.corporateEvents`.

Add this object after the existing `chart` or `stats` dictionary:

```ts
const chartSession: TranslationDict = {
    'nav.chartView': { vi: 'Xem biểu đồ', en: 'Chart', cn: '图表', tw: '圖表' },
    'chart.workspace.symbol': { vi: 'Mã', en: 'Symbol', cn: '代码', tw: '代碼' },
    'chart.workspace.name': { vi: 'Tên', en: 'Name', cn: '名称', tw: '名稱' },
    'chart.workspace.changePct': { vi: 'Đổi %', en: 'Chg%', cn: '涨跌幅', tw: '漲跌幅' },
    'chart.workspace.vn30': { vi: 'VN30', en: 'VN30', cn: 'VN30', tw: 'VN30' },
    'chart.workspace.symbolCount': { vi: '{count} mã', en: '{count} symbols', cn: '{count} 只', tw: '{count} 檔' },
    'chart.workspace.searchSymbol': { vi: 'Tìm mã', en: 'Search symbol', cn: '搜索代码', tw: '搜尋代碼' },
    'chart.workspace.adjusted': { vi: 'Điều chỉnh', en: 'Adjusted', cn: '复权', tw: '復權' },
    'chart.workspace.unadjusted': { vi: 'Chưa điều chỉnh', en: 'Unadjusted', cn: '未复权', tw: '未復權' },

    'chart.drawing.action.cursor': { vi: 'Con trỏ', en: 'Cursor', cn: '光标', tw: '游標' },
    'chart.drawing.action.crosshair': { vi: 'Crosshair', en: 'Crosshair', cn: '十字光标', tw: '十字游標' },
    'chart.drawing.action.undo': { vi: 'Hoàn tác', en: 'Undo', cn: '撤销', tw: '復原' },
    'chart.drawing.action.redo': { vi: 'Làm lại', en: 'Redo', cn: '重做', tw: '重做' },
    'chart.drawing.action.deleteSelected': { vi: 'Xóa đối tượng đã chọn', en: 'Delete selected', cn: '删除所选', tw: '刪除所選' },
    'chart.drawing.action.clearAll': { vi: 'Xóa tất cả bản vẽ', en: 'Clear all drawings', cn: '清除全部绘图', tw: '清除全部繪圖' },

    'chart.drawing.group.lines': { vi: 'Đường', en: 'Lines', cn: '线段', tw: '線段' },
    'chart.drawing.group.channels': { vi: 'Kênh', en: 'Channels', cn: '通道', tw: '通道' },
    'chart.drawing.group.fibonacci': { vi: 'Fibonacci', en: 'Fibonacci', cn: '斐波那契', tw: '斐波那契' },
    'chart.drawing.group.forecasting': { vi: 'Dự báo', en: 'Forecasting', cn: '预测', tw: '預測' },
    'chart.drawing.group.annotation': { vi: 'Ghi chú', en: 'Annotation', cn: '标注', tw: '標註' },

    'chart.drawing.tool.trendLine': { vi: 'Trendline', en: 'Trendline', cn: '趋势线', tw: '趨勢線' },
    'chart.drawing.tool.ray': { vi: 'Ray', en: 'Ray', cn: '射线', tw: '射線' },
    'chart.drawing.tool.infoLine': { vi: 'Info line', en: 'Info line', cn: '信息线', tw: '資訊線' },
    'chart.drawing.tool.extendedLine': { vi: 'Extended line', en: 'Extended line', cn: '延长线', tw: '延長線' },
    'chart.drawing.tool.trendAngle': { vi: 'Trend angle', en: 'Trend angle', cn: '趋势角度', tw: '趨勢角度' },
    'chart.drawing.tool.horizontalLine': { vi: 'Đường ngang', en: 'Horizontal line', cn: '水平线', tw: '水平線' },
    'chart.drawing.tool.horizontalRay': { vi: 'Tia ngang', en: 'Horizontal ray', cn: '水平射线', tw: '水平射線' },
    'chart.drawing.tool.verticalLine': { vi: 'Đường dọc', en: 'Vertical line', cn: '垂直线', tw: '垂直線' },
    'chart.drawing.tool.crossLine': { vi: 'Đường chữ thập', en: 'Cross line', cn: '十字线', tw: '十字線' },
    'chart.drawing.tool.parallelChannel': { vi: 'Kênh song song', en: 'Parallel channel', cn: '平行通道', tw: '平行通道' },
    'chart.drawing.tool.regressionTrend': { vi: 'Xu hướng hồi quy', en: 'Regression trend', cn: '回归趋势', tw: '迴歸趨勢' },
    'chart.drawing.tool.flatTopBottom': { vi: 'Flat top/bottom', en: 'Flat top/bottom', cn: '平顶/平底', tw: '平頂/平底' },
    'chart.drawing.tool.disjointChannel': { vi: 'Kênh rời', en: 'Disjoint channel', cn: '分离通道', tw: '分離通道' },
    'chart.drawing.tool.fibRetracement': { vi: 'Fib retracement', en: 'Fib retracement', cn: '斐波回撤', tw: '斐波回撤' },
    'chart.drawing.tool.trendBasedFibExtension': { vi: 'Trend-based fib extension', en: 'Trend-based fib extension', cn: '趋势斐波扩展', tw: '趨勢斐波擴展' },
    'chart.drawing.tool.fibChannel': { vi: 'Fib channel', en: 'Fib channel', cn: '斐波通道', tw: '斐波通道' },
    'chart.drawing.tool.fibTimeZone': { vi: 'Fib time zone', en: 'Fib time zone', cn: '斐波时间区', tw: '斐波時間區' },
    'chart.drawing.tool.fibSpeedResistanceFan': { vi: 'Fib speed resistance fan', en: 'Fib speed resistance fan', cn: '斐波速度阻力扇', tw: '斐波速度阻力扇' },
    'chart.drawing.tool.trendBasedFibTime': { vi: 'Trend-based fib time', en: 'Trend-based fib time', cn: '趋势斐波时间', tw: '趨勢斐波時間' },
    'chart.drawing.tool.fibCircles': { vi: 'Fib circles', en: 'Fib circles', cn: '斐波圆', tw: '斐波圓' },
    'chart.drawing.tool.fibSpiral': { vi: 'Fib spiral', en: 'Fib spiral', cn: '斐波螺旋', tw: '斐波螺旋' },
    'chart.drawing.tool.fibSpeedResistanceArcs': { vi: 'Fib speed resistance arcs', en: 'Fib speed resistance arcs', cn: '斐波速度阻力弧', tw: '斐波速度阻力弧' },
    'chart.drawing.tool.pitchfan': { vi: 'Pitchfan', en: 'Pitchfan', cn: '角度扇形', tw: '角度扇形' },
    'chart.drawing.tool.longPosition': { vi: 'Long position', en: 'Long position', cn: '做多仓位', tw: '做多倉位' },
    'chart.drawing.tool.shortPosition': { vi: 'Short position', en: 'Short position', cn: '做空仓位', tw: '做空倉位' },
    'chart.drawing.tool.projectionForecast': { vi: 'Projection forecast', en: 'Projection forecast', cn: '投影预测', tw: '投影預測' },
    'chart.drawing.tool.barPattern': { vi: 'Bar pattern', en: 'Bar pattern', cn: 'K线形态', tw: 'K線形態' },
    'chart.drawing.tool.ghostFeed': { vi: 'Ghost feed', en: 'Ghost feed', cn: '幽灵走势', tw: '幽靈走勢' },
    'chart.drawing.tool.sector': { vi: 'Sector', en: 'Sector', cn: '扇区', tw: '扇區' },
    'chart.drawing.tool.fibWedge': { vi: 'Fib wedge', en: 'Fib wedge', cn: '斐波楔形', tw: '斐波楔形' },
    'chart.drawing.tool.measure': { vi: 'Measure', en: 'Measure', cn: '测量', tw: '測量' },
    'chart.drawing.tool.rectangle': { vi: 'Hình chữ nhật', en: 'Rectangle', cn: '矩形', tw: '矩形' },
    'chart.drawing.tool.freehand': { vi: 'Brush', en: 'Brush', cn: '画笔', tw: '畫筆' },

    'chart.measure.longPosition': { vi: 'Long position', en: 'Long position', cn: '做多仓位', tw: '做多倉位' },
    'chart.measure.shortPosition': { vi: 'Short position', en: 'Short position', cn: '做空仓位', tw: '做空倉位' },
    'chart.measure.target': { vi: 'Mục tiêu', en: 'Target', cn: '目标', tw: '目標' },
    'chart.measure.stop': { vi: 'Cắt lỗ', en: 'Stop', cn: '止损', tw: '停損' },
    'chart.measure.riskReward': { vi: 'RR', en: 'RR', cn: '盈亏比', tw: '盈虧比' },
    'chart.measure.bars': { vi: 'nến', en: 'bars', cn: '根K线', tw: '根K線' },
    'chart.measure.change': { vi: 'Biến động', en: 'Change', cn: '变动', tw: '變動' },
    'chart.measure.range': { vi: 'Biên độ', en: 'Range', cn: '区间', tw: '區間' },

    'chart.indicator.button': { vi: 'Chỉ báo', en: 'Indicators', cn: '指标', tw: '指標' },
    'chart.indicator.title': { vi: 'Chỉ báo', en: 'Indicators', cn: '指标', tw: '指標' },
    'chart.indicator.addTitle': { vi: 'Thêm {name}', en: 'Add {name}', cn: '添加 {name}', tw: '新增 {name}' },
    'chart.indicator.collapse': { vi: 'Thu gọn chỉ báo', en: 'Collapse indicators', cn: '收起指标', tw: '收合指標' },
    'chart.indicator.openManager': { vi: 'Mở quản lý chỉ báo', en: 'Open indicator manager', cn: '打开指标管理', tw: '開啟指標管理' },
    'chart.indicator.hide': { vi: 'Ẩn chỉ báo', en: 'Hide indicator', cn: '隐藏指标', tw: '隱藏指標' },
    'chart.indicator.show': { vi: 'Hiện chỉ báo', en: 'Show indicator', cn: '显示指标', tw: '顯示指標' },
    'chart.indicator.settings': { vi: 'Cấu hình', en: 'Settings', cn: '设置', tw: '設定' },
    'chart.indicator.remove': { vi: 'Xóa', en: 'Remove', cn: '删除', tw: '刪除' },
    'chart.indicator.settingsTitle': { vi: 'Cấu hình chỉ báo', en: 'Indicator settings', cn: '指标设置', tw: '指標設定' },
    'chart.indicator.color': { vi: 'Màu', en: 'Color', cn: '颜色', tw: '顏色' },
    'chart.indicator.cancel': { vi: 'Hủy', en: 'Cancel', cn: '取消', tw: '取消' },
    'chart.indicator.save': { vi: 'Lưu', en: 'Save', cn: '保存', tw: '儲存' },
    'chart.indicator.close': { vi: 'Đóng', en: 'Close', cn: '关闭', tw: '關閉' },
    'chart.indicator.limit.active': { vi: 'Tối đa {count} chỉ báo đang bật', en: 'Maximum {count} active indicators', cn: '最多启用 {count} 个指标', tw: '最多啟用 {count} 個指標' },
    'chart.indicator.limit.series': { vi: 'Tối đa {count} đường chỉ báo', en: 'Maximum {count} indicator series', cn: '最多 {count} 条指标线', tw: '最多 {count} 條指標線' },
    'chart.indicator.limit.panes': { vi: 'Tối đa {count} khung chỉ báo phụ', en: 'Maximum {count} sub-indicator panes', cn: '最多 {count} 个副指标窗格', tw: '最多 {count} 個副指標窗格' },
    'chart.indicator.name.SMA': { vi: 'SMA', en: 'SMA', cn: 'SMA', tw: 'SMA' },
    'chart.indicator.name.EMA': { vi: 'EMA', en: 'EMA', cn: 'EMA', tw: 'EMA' },
    'chart.indicator.name.BB': { vi: 'Dải Bollinger', en: 'Bollinger Bands', cn: '布林带', tw: '布林通道' },
    'chart.indicator.name.RSI': { vi: 'RSI', en: 'RSI', cn: 'RSI', tw: 'RSI' },
    'chart.indicator.name.MACD': { vi: 'MACD', en: 'MACD', cn: 'MACD', tw: 'MACD' },
    'chart.indicator.name.ATR': { vi: 'ATR', en: 'ATR', cn: 'ATR', tw: 'ATR' },
};
```

Add this object near the company dictionaries:

```ts
const companyTimelineSession: TranslationDict = {
    'company.timeline.loading': { vi: 'Đang tải dữ liệu dòng thời gian', en: 'Loading timeline data', cn: '正在加载时间线数据', tw: '正在載入時間線資料' },
    'company.timeline.errorPrefix': { vi: 'Không thể tải dữ liệu', en: 'Unable to load data', cn: '无法加载数据', tw: '無法載入資料' },
    'company.timeline.priceAdjusting': { vi: 'Điều chỉnh giá', en: 'Price adjusting', cn: '价格调整', tw: '價格調整' },
    'company.timeline.cashDividendTitle': { vi: '{symbol} - Cổ tức tiền mặt', en: '{symbol} - Cash dividend', cn: '{symbol} - 现金股息', tw: '{symbol} - 現金股息' },
    'company.timeline.exrightDate': { vi: 'Ngày GDKHQ', en: 'Ex-right date', cn: '除权日', tw: '除權日' },
    'company.timeline.recordDate': { vi: 'Ngày đăng ký', en: 'Record date', cn: '登记日', tw: '登記日' },
    'company.timeline.paymentDate': { vi: 'Ngày thanh toán', en: 'Payment date', cn: '支付日', tw: '支付日' },
    'company.timeline.cashPerShare': { vi: 'Tiền mặt/cp', en: 'Cash/share', cn: '每股现金', tw: '每股現金' },
    'company.timeline.previousPrice': { vi: 'Giá trước GDKHQ', en: 'Previous price', cn: '除权前价格', tw: '除權前價格' },
    'company.timeline.actualYield': { vi: 'Yield thực tế', en: 'Actual yield', cn: '实际收益率', tw: '實際收益率' },
    'company.timeline.eventDate': { vi: 'Ngày sự kiện', en: 'Event date', cn: '事件日期', tw: '事件日期' },
    'company.timeline.eventType': { vi: 'Loại', en: 'Type', cn: '类型', tw: '類型' },
    'company.timeline.eventCode': { vi: 'Mã sự kiện', en: 'Event code', cn: '事件代码', tw: '事件代碼' },
    'company.timeline.publicDate': { vi: 'Ngày công bố', en: 'Announcement date', cn: '公告日期', tw: '公告日期' },
    'company.timeline.paymentOrIssueDate': { vi: 'Ngày thanh toán/phát hành', en: 'Payment/issue date', cn: '支付/发行日期', tw: '支付/發行日期' },
    'company.timeline.stockRatio': { vi: 'Tỷ lệ cổ phiếu', en: 'Stock ratio', cn: '股票比例', tw: '股票比例' },
    'company.timeline.rightsRatio': { vi: 'Tỷ lệ quyền mua', en: 'Rights ratio', cn: '认购权比例', tw: '認購權比例' },
    'company.timeline.rightsIssuePrice': { vi: 'Giá phát hành', en: 'Issue price', cn: '发行价', tw: '發行價' },
    'company.timeline.yes': { vi: 'Có', en: 'Yes', cn: '是', tw: '是' },
    'company.timeline.no': { vi: 'Không', en: 'No', cn: '否', tw: '否' },

    'company.dividends.totalCash': { vi: 'Tổng tiền mặt', en: 'Total cash', cn: '现金总额', tw: '現金總額' },
    'company.dividends.latestYield': { vi: 'Yield gần nhất', en: 'Latest yield', cn: '最新收益率', tw: '最新收益率' },
    'company.dividends.latestDividend': { vi: 'Cổ tức gần nhất', en: 'Latest dividend', cn: '最新股息', tw: '最新股息' },
    'company.dividends.latestExrightDate': { vi: 'Ngày GDKHQ gần nhất', en: 'Latest ex-right date', cn: '最新除权日', tw: '最新除權日' },
    'company.dividends.emptyTitle': { vi: 'Chưa có dữ liệu cổ tức', en: 'No dividend data', cn: '暂无股息数据', tw: '暫無股息資料' },
    'company.dividends.emptyDescription': { vi: 'Chưa ghi nhận cổ tức tiền mặt cho mã này trong dữ liệu hiện có.', en: 'No cash dividends are available for this symbol in the current dataset.', cn: '当前数据集中没有该代码的现金股息记录。', tw: '目前資料集中沒有此代碼的現金股息紀錄。' },

    'company.events.filter.all': { vi: 'Tất cả', en: 'All', cn: '全部', tw: '全部' },
    'company.events.filter.priceAdjusting': { vi: 'Điều chỉnh giá', en: 'Price adjusting', cn: '价格调整', tw: '價格調整' },
    'company.events.filter.dividendIssuance': { vi: 'Cổ tức / phát hành', en: 'Dividend / issuance', cn: '股息 / 发行', tw: '股息 / 發行' },
    'company.events.filter.meetings': { vi: 'ĐHĐCĐ', en: 'Shareholder meetings', cn: '股东大会', tw: '股東大會' },
    'company.events.totalEvents': { vi: 'Tổng sự kiện', en: 'Total events', cn: '事件总数', tw: '事件總數' },
    'company.events.priceAdjustingCount': { vi: 'Điều chỉnh giá', en: 'Price adjusting', cn: '价格调整', tw: '價格調整' },
    'company.events.emptyTitle': { vi: 'Chưa có sự kiện doanh nghiệp', en: 'No corporate events', cn: '暂无公司事件', tw: '暫無公司事件' },
    'company.events.emptyDescription': { vi: 'Chưa ghi nhận sự kiện doanh nghiệp cho bộ lọc hiện tại.', en: 'No corporate events match the current filter.', cn: '当前筛选没有匹配的公司事件。', tw: '目前篩選沒有符合的公司事件。' },
};
```

Update merge:

```ts
export const translations: TranslationDict = {
    ...navigation,
    ...productNavigation,
    ...placeholders,
    ...company,
    ...companyTimelineSession,
    ...profile,
    ...shareholders,
    ...ownership,
    ...reports,
    ...units,
    ...chart,
    ...chartSession,
    ...stats,
    ...screener,
    ...filter,
    ...actions,
    ...statisticsPage,
    ...statisticsMoneyflow,
    ...statisticsMicrostructure,
    ...statisticsDerivatives,
    ...macroPage,
    ...policyPage,
};
```

---

## Task 4: Refactor Drawing Tool Catalog To Translation Keys

- [ ] Modify `frontend/src/lib/chartDrawing/toolCatalog.ts`.
- [ ] Replace `label` with `labelKey` on group and tool types.
- [ ] Keep `iconKey`, `id`, and `shortcut` unchanged.
- [ ] Update every caller to render `t(group.labelKey, language)` and `t(tool.labelKey, language)`.

Target type shape:

```ts
export interface ChartDrawingToolItem {
    id: ChartDrawingTool;
    labelKey: string;
    iconKey: string;
    shortcut?: string;
}

export interface ChartDrawingToolGroup {
    labelKey: string;
    iconKey: string;
    tools: ChartDrawingToolItem[];
}
```

Example catalog entries:

```ts
{
    labelKey: 'chart.drawing.group.lines',
    iconKey: 'line-tools',
    tools: [
        { id: 'trend-line', labelKey: 'chart.drawing.tool.trendLine', iconKey: 'trend-line', shortcut: 'Alt + T' },
        { id: 'ray', labelKey: 'chart.drawing.tool.ray', iconKey: 'ray' },
        { id: 'info-line', labelKey: 'chart.drawing.tool.infoLine', iconKey: 'info-line' },
        { id: 'extended-line', labelKey: 'chart.drawing.tool.extendedLine', iconKey: 'extended-line' },
        { id: 'trend-angle', labelKey: 'chart.drawing.tool.trendAngle', iconKey: 'trend-angle' },
        { id: 'horizontal-line', labelKey: 'chart.drawing.tool.horizontalLine', iconKey: 'horizontal-line', shortcut: 'Alt + H' },
        { id: 'horizontal-ray', labelKey: 'chart.drawing.tool.horizontalRay', iconKey: 'horizontal-ray', shortcut: 'Alt + J' },
        { id: 'vertical-line', labelKey: 'chart.drawing.tool.verticalLine', iconKey: 'vertical-line', shortcut: 'Alt + V' },
        { id: 'cross-line', labelKey: 'chart.drawing.tool.crossLine', iconKey: 'cross-line', shortcut: 'Alt + C' },
    ],
}
```

Repeat the same pattern for every existing drawing tool id:

```text
parallel-channel -> chart.drawing.tool.parallelChannel
regression-trend -> chart.drawing.tool.regressionTrend
flat-top-bottom -> chart.drawing.tool.flatTopBottom
disjoint-channel -> chart.drawing.tool.disjointChannel
fib-retracement -> chart.drawing.tool.fibRetracement
trend-based-fib-extension -> chart.drawing.tool.trendBasedFibExtension
fib-channel -> chart.drawing.tool.fibChannel
fib-time-zone -> chart.drawing.tool.fibTimeZone
fib-speed-resistance-fan -> chart.drawing.tool.fibSpeedResistanceFan
trend-based-fib-time -> chart.drawing.tool.trendBasedFibTime
fib-circles -> chart.drawing.tool.fibCircles
fib-spiral -> chart.drawing.tool.fibSpiral
fib-speed-resistance-arcs -> chart.drawing.tool.fibSpeedResistanceArcs
pitchfan -> chart.drawing.tool.pitchfan
long-position -> chart.drawing.tool.longPosition
short-position -> chart.drawing.tool.shortPosition
projection-forecast -> chart.drawing.tool.projectionForecast
bar-pattern -> chart.drawing.tool.barPattern
ghost-feed -> chart.drawing.tool.ghostFeed
sector -> chart.drawing.tool.sector
fib-wedge -> chart.drawing.tool.fibWedge
measure -> chart.drawing.tool.measure
rectangle -> chart.drawing.tool.rectangle
freehand -> chart.drawing.tool.freehand
```

---

## Task 5: Localize Chart-Only UI In CompanyDetail

- [ ] Modify `frontend/src/pages/CompanyDetail.tsx`.
- [ ] Import `formatTranslation` from the language store.
- [ ] Pass `language` into `ChartDrawingToolbar` and `ChartOnlyWatchlist`.
- [ ] Remove hardcoded watchlist headers and action titles.
- [ ] Replace chart price mode button labels in both chart-only and company chart contexts.
- [ ] Keep chart-only default ticker behavior as `VIC`.

Target changes:

```tsx
function ChartSymbolSearch({
    currentTicker,
    onSubmit,
    label,
}: {
    currentTicker: string;
    onSubmit: (ticker: string) => void;
    label: string;
}) {
    return (
        <input
            value={currentTicker}
            onChange={(event) => setDraftTicker(event.target.value)}
            onKeyDown={handleKeyDown}
            aria-label={label}
        />
    );
}
```

```tsx
function ChartDrawingToolbar({
    selectedTool,
    language,
    onSelectTool,
    onAction,
}: {
    selectedTool: ChartDrawingTool;
    language: Language;
    onSelectTool: (tool: ChartDrawingTool) => void;
    onAction: (action: ChartDrawingAction) => void;
}) {
    return (
        <div className="flex flex-wrap items-center gap-1">
            <button type="button" title={t('chart.drawing.action.cursor', language)} onClick={() => onSelectTool('cursor')} />
            <button type="button" title={t('chart.drawing.action.crosshair', language)} onClick={() => onSelectTool('crosshair')} />
            {CHART_DRAWING_TOOL_GROUPS.map((group) => (
                <div key={group.labelKey} className="group relative">
                    <button type="button" title={t(group.labelKey, language)} />
                    <div>{t(group.labelKey, language)}</div>
                    {group.tools.map((tool) => (
                        <button key={tool.id} type="button" onClick={() => onSelectTool(tool.id)}>
                            <span className="flex-1">{t(tool.labelKey, language)}</span>
                        </button>
                    ))}
                </div>
            ))}
            <button type="button" title={t('chart.drawing.action.undo', language)} onClick={() => onAction('undo')} />
            <button type="button" title={t('chart.drawing.action.redo', language)} onClick={() => onAction('redo')} />
            <button type="button" title={t('chart.drawing.action.deleteSelected', language)} onClick={() => onAction('delete-selected')} />
            <button type="button" title={t('chart.drawing.action.clearAll', language)} onClick={() => onSelectTool('clear-all')} />
        </div>
    );
}
```

```tsx
function ChartOnlyWatchlist({
    activeTicker,
    stocks,
    language,
    onSelectTicker,
}: {
    activeTicker: string;
    stocks: Record<string, StockListItem>;
    language: Language;
    onSelectTicker: (ticker: string) => void;
}) {
    return (
        <aside className="hidden w-[300px] border-l border-[#2a2a2a] bg-[#0b0b0b] xl:block">
            <div className="flex h-9 items-center justify-between border-b border-[#2a2a2a] px-3">
                <span>{t('chart.workspace.vn30', language)}</span>
                <span>{formatTranslation('chart.workspace.symbolCount', language, { count: VN30_TICKERS.length })}</span>
            </div>
            <div className="grid grid-cols-[72px_minmax(0,1fr)_64px] border-b border-[#2a2a2a] px-3 py-1.5 text-[10px] uppercase text-[#8f8f8f]">
                <span>{t('chart.workspace.symbol', language)}</span>
                <span>{t('chart.workspace.name', language)}</span>
                <span className="text-right">{t('chart.workspace.changePct', language)}</span>
            </div>
        </aside>
    );
}
```

Replace price mode labels:

```tsx
{t('chart.workspace.adjusted', language)}
{t('chart.workspace.unadjusted', language)}
```

Use this call site shape:

```tsx
<ChartSymbolSearch
    currentTicker={effectiveTicker}
    onSubmit={navigateToTicker}
    label={t('chart.workspace.searchSymbol', language)}
/>
<ChartDrawingToolbar
    selectedTool={selectedDrawingTool}
    language={language}
    onSelectTool={setSelectedDrawingTool}
    onAction={triggerDrawingAction}
/>
<ChartOnlyWatchlist
    activeTicker={effectiveTicker}
    stocks={vn30Stocks}
    language={language}
    onSelectTicker={navigateToTicker}
/>
```

---

## Task 6: Localize Drawing Measurement And Position Labels

- [ ] Modify `frontend/src/components/company/CandleVolumeChart.tsx`.
- [ ] Reuse the existing `language` value from `useLanguageStore`.
- [ ] Replace visible text for long/short position, target, stop, RR, bars, change, and range.
- [ ] Keep numeric formatting and drawing geometry unchanged.

Target helper:

```ts
const measureLabels = {
    longPosition: t('chart.measure.longPosition', language),
    shortPosition: t('chart.measure.shortPosition', language),
    target: t('chart.measure.target', language),
    stop: t('chart.measure.stop', language),
    riskReward: t('chart.measure.riskReward', language),
    bars: t('chart.measure.bars', language),
    change: t('chart.measure.change', language),
    range: t('chart.measure.range', language),
};
```

Target rendering pattern:

```tsx
<text x={labelX} y={labelY} fill="#f1f1f1">{measureLabels.longPosition}</text>
<text x={labelX} y={targetY} fill="#00c087">{measureLabels.target}: {formatPrice(targetPrice)}</text>
<text x={labelX} y={stopY} fill="#ff4d4f">{measureLabels.stop}: {formatPrice(stopPrice)}</text>
<text x={labelX} y={riskRewardY} fill="#f1f1f1">{measureLabels.riskReward}: {stats.riskReward.toFixed(2)}</text>
<text x={labelX} y={barsY} fill="#d8d8d8">{stats.bars} {measureLabels.bars}</text>
```

---

## Task 7: Localize Indicator Registry, Limits, Toolbar, Legend, And Settings Dialog

- [ ] Modify `frontend/src/lib/indicators/types.ts` so `IndicatorDefinition` has `labelKey`.
- [ ] Modify `frontend/src/lib/indicators/registry.ts` so each definition has `labelKey: 'chart.indicator.name.CODE'`.
- [ ] Modify `frontend/src/lib/indicators/manager.ts` so limit failures return translation metadata, not Vietnamese strings.
- [ ] Modify `IndicatorToolbar.tsx`, `IndicatorLegend.tsx`, and `IndicatorSettingsDialog.tsx` to use `t()` and `formatTranslation()`.

Target indicator type:

```ts
export interface IndicatorDefinition {
    code: IndicatorCode;
    label: string;
    labelKey: string;
    panel: IndicatorPanel;
    defaultParams: Record<string, number>;
    seriesCost: number;
}

export interface IndicatorEnableReason {
    key: string;
    values: Record<string, number>;
}
```

Target manager return type:

```ts
export function canEnableIndicator(
    configs: IndicatorConfig[],
    targetId?: string
): { ok: boolean; reason?: IndicatorEnableReason } {
    const activeConfigs = configs.filter((config) => config.enabled || config.id === targetId);
    if (activeConfigs.length > MAX_ACTIVE_INDICATORS) {
        return { ok: false, reason: { key: 'chart.indicator.limit.active', values: { count: MAX_ACTIVE_INDICATORS } } };
    }

    const seriesCost = activeConfigs.reduce((sum, config) => sum + INDICATOR_REGISTRY[config.code].seriesCost, 0);
    if (seriesCost > MAX_INDICATOR_SERIES) {
        return { ok: false, reason: { key: 'chart.indicator.limit.series', values: { count: MAX_INDICATOR_SERIES } } };
    }

    const subPaneCount = new Set(
        activeConfigs
            .filter((config) => INDICATOR_REGISTRY[config.code].panel === 'sub')
            .map((config) => config.id)
    ).size;
    if (subPaneCount > MAX_INDICATOR_PANES) {
        return { ok: false, reason: { key: 'chart.indicator.limit.panes', values: { count: MAX_INDICATOR_PANES } } };
    }

    return { ok: true };
}
```

Target call-site formatting in `CompanyDetail.tsx`:

```tsx
const getIndicatorDisabledReason = (code: IndicatorCode): string | undefined => {
    const previewConfig = createIndicatorConfig(code, priceMode, candleTimeframe, true);
    const result = canEnableIndicator([...indicatorConfigs, previewConfig]);
    return result.reason ? formatTranslation(result.reason.key, language, result.reason.values) : undefined;
};
```

Target toolbar label rendering:

```tsx
const language = useLanguageStore((state) => state.language);
const getIndicatorName = (code: IndicatorCode) => t(INDICATOR_REGISTRY[code].labelKey, language) || INDICATOR_REGISTRY[code].label;

<button type="button" aria-expanded={open}>
    {t('chart.indicator.button', language)}
</button>
<button
    type="button"
    disabled={Boolean(disabledReason)}
    title={disabledReason || formatTranslation('chart.indicator.addTitle', language, { name: getIndicatorName(code) })}
>
    <span className="truncate text-[#bdbdbd]">{getIndicatorName(code)}</span>
</button>
```

Target legend title rendering:

```tsx
const managerTitle = expanded ? t('chart.indicator.collapse', language) : t('chart.indicator.openManager', language);
<button type="button" title={managerTitle}>
    <span>{t('chart.indicator.title', language)} ({configs.length})</span>
</button>
<button type="button" title={config.enabled ? t('chart.indicator.hide', language) : t('chart.indicator.show', language)} />
<button type="button" title={t('chart.indicator.settings', language)} />
<button type="button" title={t('chart.indicator.remove', language)} />
```

Target settings dialog strings:

```tsx
const language = useLanguageStore((state) => state.language);
<div className="text-sm font-bold text-foreground">{t('chart.indicator.settingsTitle', language)}</div>
<button type="button" title={t('chart.indicator.close', language)} onClick={onClose} />
<span>{t('chart.indicator.color', language)}</span>
<button type="button" onClick={onClose}>{t('chart.indicator.cancel', language)}</button>
<button type="button" onClick={handleSave}>{t('chart.indicator.save', language)}</button>
```

---

## Task 8: Refactor Company Timeline Adapter To Emit Translation Keys

- [ ] Modify `frontend/src/lib/companyTimeline/types.ts`.
- [ ] Modify `frontend/src/lib/companyTimeline/adapter.ts`.
- [ ] Update `frontend/tests/companyTimeline.test.ts`.
- [ ] Keep API row shapes unchanged.
- [ ] Preserve sort order, IDs, numeric formatting, and `DividendSummary`.

Target types:

```ts
export interface CompanyTimelineDetail {
    labelKey: string;
    value: string;
    valueKey?: string;
}

export interface CompanyTimelinePoint {
    id: string;
    symbol: string;
    date: string;
    year: number;
    kind: 'cash_dividend' | 'corporate_event';
    eventType: string;
    title: string;
    titleKey?: string;
    titleValues?: Record<string, string | number>;
    color: string;
    priority: number;
    source: string | null;
    isPriceAdjusting: boolean;
    amountLabel: string | null;
    yieldLabel: string | null;
    details: CompanyTimelineDetail[];
}
```

Target adapter helpers:

```ts
function detail(labelKey: string, value: unknown, valueKey?: string): CompanyTimelineDetail | null {
    if (value === null || value === undefined || value === '') return null;
    return { labelKey, value: String(value), valueKey };
}

function compactDetails(items: Array<CompanyTimelineDetail | null>): CompanyTimelineDetail[] {
    return items.filter((item): item is CompanyTimelineDetail => Boolean(item));
}
```

Target dividend mapping:

```ts
title: `${row.symbol} - cash_dividend`,
titleKey: 'company.timeline.cashDividendTitle',
titleValues: { symbol: row.symbol },
details: compactDetails([
    detail('company.timeline.exrightDate', row.exright_date),
    detail('company.timeline.recordDate', row.record_date),
    detail('company.timeline.paymentDate', row.payment_date),
    detail('company.timeline.cashPerShare', row.cash_amount_vnd !== null ? `${formatInteger(row.cash_amount_vnd)} đ` : null),
    detail('company.timeline.previousPrice', row.prev_unadjusted_close_vnd !== null ? `${formatInteger(row.prev_unadjusted_close_vnd)} đ` : null),
    detail('company.timeline.actualYield', row.yield_pct !== null ? formatPercent(row.yield_pct) : null),
]),
```

Target event mapping:

```ts
details: compactDetails([
    detail('company.timeline.eventDate', row.event_date),
    detail('company.timeline.eventType', row.event_type),
    detail('company.timeline.eventCode', row.event_code),
    detail('company.timeline.publicDate', tooltip.public_date),
    detail('company.timeline.recordDate', tooltip.record_date),
    detail('company.timeline.paymentOrIssueDate', tooltip.payment_or_issue_date),
    detail('company.timeline.cashPerShare', tooltip.cash_amount_vnd),
    detail('company.timeline.stockRatio', tooltip.stock_ratio),
    detail('company.timeline.rightsRatio', tooltip.rights_ratio),
    detail('company.timeline.rightsIssuePrice', tooltip.rights_issue_price_vnd),
    detail(
        'company.timeline.priceAdjusting',
        isPriceAdjusting ? 'yes' : 'no',
        isPriceAdjusting ? 'company.timeline.yes' : 'company.timeline.no'
    ),
]),
```

Update `companyTimeline.test.ts` with these assertions:

```ts
assert.equal(dividendPoints[0].titleKey, 'company.timeline.cashDividendTitle');
assert.deepEqual(dividendPoints[0].titleValues, { symbol: 'FPT' });
assert.equal(dividendPoints[0].details[0].labelKey, 'company.timeline.exrightDate');
assert.equal(eventPoints[1].details.some((item) => item.labelKey === 'company.timeline.priceAdjusting' && item.valueKey === 'company.timeline.yes'), true);
```

---

## Task 9: Localize Company Timeline Rendering And Tabs

- [ ] Modify `frontend/src/components/company/timeline/CompanyTimeline.tsx`.
- [ ] Modify `frontend/src/components/company/tabs/CompanyDividendsTab.tsx`.
- [ ] Modify `frontend/src/components/company/tabs/CompanyCorporateEventsTab.tsx`.
- [ ] Use `useLanguageStore`, `t`, and `formatTranslation`.
- [ ] Keep the two tabs separate from company profile and keep their existing page tab placement.

Target timeline component:

```tsx
import { formatTranslation, t, useLanguageStore } from '../../../lib/store/languageStore';

function TimelinePointCard({ point }: { point: CompanyTimelinePoint }) {
    const language = useLanguageStore((state) => state.language);
    const title = point.titleKey
        ? formatTranslation(point.titleKey, language, point.titleValues || {})
        : point.title;

    return (
        <article className="grid grid-cols-[112px_minmax(0,1fr)] gap-3 border-b border-[#2a2a2a] py-3 last:border-b-0">
            <div className="font-mono text-xs font-bold text-[#d5c4ab]">{point.date}</div>
            <div className="min-w-0">
                <span className="truncate text-sm font-bold text-[#f1f1f1]">{title}</span>
                {point.isPriceAdjusting && (
                    <span className="border border-[#7c2d12] bg-[#2a1608] px-1.5 py-0.5 text-[10px] font-bold text-[#ffb800]">
                        {t('company.timeline.priceAdjusting', language)}
                    </span>
                )}
                <dl className="mt-2 grid grid-cols-1 gap-x-4 gap-y-1 text-xs sm:grid-cols-2">
                    {point.details.map((item) => {
                        const value = item.valueKey ? t(item.valueKey, language) : item.value;
                        return (
                            <div key={`${point.id}-${item.labelKey}`} className="flex justify-between gap-3 border-b border-[#202020] py-1">
                                <dt className="text-[#8f8f8f]">{t(item.labelKey, language)}</dt>
                                <dd title={value}>{value}</dd>
                            </div>
                        );
                    })}
                </dl>
            </div>
        </article>
    );
}

export function CompanyTimeline({ groups, isLoading, error, emptyTitle, emptyDescription }: CompanyTimelineProps) {
    const language = useLanguageStore((state) => state.language);
    if (isLoading) return <div>{t('company.timeline.loading', language)}</div>;
    if (error) return <div>{t('company.timeline.errorPrefix', language)}: {error}</div>;
    if (groups.length === 0) return <div><div>{emptyTitle}</div><p>{emptyDescription}</p></div>;
    return <div>{groups.map((group) => <TimelineYearGroup key={group.year} group={group} />)}</div>;
}
```

Target dividend tab labels:

```tsx
const language = useLanguageStore((state) => state.language);
<div>{t('company.dividends.totalCash', language)}</div>
<div>{t('company.dividends.latestYield', language)}</div>
<div>{t('company.dividends.latestDividend', language)}</div>
<div>{t('company.dividends.latestExrightDate', language)}</div>
<CompanyTimeline
    groups={groups}
    isLoading={isLoading}
    error={error}
    emptyTitle={t('company.dividends.emptyTitle', language)}
    emptyDescription={t('company.dividends.emptyDescription', language)}
/>
```

Target corporate events filters:

```tsx
const EVENT_FILTERS = [
    { labelKey: 'company.events.filter.all', types: [] as string[], priceAdjusting: null as boolean | null },
    { labelKey: 'company.events.filter.priceAdjusting', types: [] as string[], priceAdjusting: true },
    { labelKey: 'company.events.filter.dividendIssuance', types: ['cash_dividend', 'stock_dividend', 'bonus_issue', 'rights_issue'], priceAdjusting: null },
    { labelKey: 'company.events.filter.meetings', types: ['agm', 'egm'], priceAdjusting: null },
];
```

Render labels through `t(filter.labelKey, language)` and counters through:

```tsx
{t('company.events.totalEvents', language)}:
{t('company.events.priceAdjustingCount', language)}:
```

Pass localized empty state:

```tsx
<CompanyTimeline
    groups={groups}
    isLoading={isLoading}
    error={error}
    emptyTitle={t('company.events.emptyTitle', language)}
    emptyDescription={t('company.events.emptyDescription', language)}
/>
```

---

## Task 10: Localize Header Chart Nav Fallback

- [ ] Modify `frontend/src/components/layout/TerminalHeader.tsx`.
- [ ] Keep `t('nav.chartView', language)`.
- [ ] Replace fallback mojibake or Vietnamese literal with an English fallback, because the translation key now owns Vietnamese.

Target line:

```tsx
{ to: '/chart', label: t('nav.chartView', language) || 'Chart', isActive: location.pathname === '/chart' || location.pathname.startsWith('/chart/') },
```

---

## Task 11: Verification

- [ ] Run the focused i18n coverage test.
- [ ] Run existing chart drawing behavior test.
- [ ] Run existing company timeline adapter test.
- [ ] Run production build.
- [ ] Review browser UI in all four languages for `/chart/VIC`, `/stocks/VIC` dividend tab, and `/stocks/VIC` corporate events tab.

Commands:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npx.cmd -y tsx tests/i18nSessionFeatures.test.ts
npx.cmd -y tsx tests/drawingHistory.test.ts
npx.cmd -y tsx tests/companyTimeline.test.ts
npm.cmd run build
```

Expected output:

```text
session i18n feature coverage ok
drawing history behavior ok
company timeline adapter behavior ok
✓ built in
```

Manual browser smoke:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

Open:

```text
http://127.0.0.1:5173/chart/VIC
http://127.0.0.1:5173/stocks/VIC
```

Check each language from the header language menu:

- `vi`: chart tab says `Xem biểu đồ`; indicator manager says `Chỉ báo`; dividend/event tabs show Vietnamese.
- `en`: chart tab says `Chart`; watchlist headers say `Symbol`, `Name`, `Chg%`; dividend/event tabs show English.
- `cn`: chart and company timeline labels are Simplified Chinese.
- `tw`: chart and company timeline labels are Traditional Chinese.

---

## Task 12: Self Review Before Completion

- [ ] Run `git diff -- frontend/src/lib/i18n/translations.ts` and verify all new keys have four language values.
- [ ] Run `rg "label:" frontend/src/lib/chartDrawing/toolCatalog.ts` and verify it returns no results.
- [ ] Run `rg "Cổ tức tiền mặt|Tổng tiền mặt|Tất cả|Indicators \\(|Chi bao|Target|Stop|Long position|Short position" frontend/src/pages/CompanyDetail.tsx frontend/src/components/company frontend/src/lib/companyTimeline frontend/src/lib/indicators -n` and verify any remaining result is a data value, ticker/company content, or an intentional technical indicator code.
- [ ] Confirm `companyTimeline.test.ts` asserts `labelKey`, `titleKey`, and `valueKey`.
- [ ] Confirm no unrelated files were reverted.
