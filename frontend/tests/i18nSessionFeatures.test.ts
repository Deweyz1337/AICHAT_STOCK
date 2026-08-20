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
    'nav.aboutMe',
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
    '>Target',
    'Stop ',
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
