/**
 * export-policies.mjs
 * 
 * Reads data.ts (via tsx loader) and exports a JSON fixture for Django import.
 * 
 * Usage:
 *   node --import tsx frontend/scripts/export-policies.mjs
 * 
 * Output:
 *   backend/policies/fixtures/policies.json
 */
import { writeFileSync, mkdirSync } from 'fs';
import { resolve, dirname } from 'path';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);
const ROOT = resolve(__dirname, '../..');

// Import the TS modules using tsx loader
const { POLICY_DATA } = await import('../src/lib/policyTimeline/data.ts');
const { POLICY_CATEGORIES } = await import('../src/lib/policyTimeline/helpers.ts');

// Build categories (skip 'all' — it's a UI-only filter)
const categories = POLICY_CATEGORIES
    .filter(c => c.code !== 'all')
    .map((c, i) => ({
        code: c.code,
        label: c.label,
        color: c.color,
        text_color: c.textColor,
        sort_order: i,
    }));

// Build policies
const policies = POLICY_DATA.map(p => ({
    id: p.id,
    legal_ref: p.legal_ref,
    category_code: p.category,
    effective_date: p.effective_date,
    end_date: p.end_date || null,
    source_url: p.source_url,
    extra_sources: p.extra_sources || [],
    impact_sectors: p.impact_sectors || [],
    title: p.title,
    one_liner: p.one_liner,
    context: p.context,
    key_provisions: p.key_provisions,
    impact: p.impact,
    conclusion: p.conclusion,
    affected_groups: p.affected_groups,
    opportunity_sectors: p.opportunity_sectors,
}));

const fixture = { categories, policies };

// Write output
const outDir = resolve(ROOT, 'backend/policies/fixtures');
mkdirSync(outDir, { recursive: true });
const outPath = resolve(outDir, 'policies.json');
writeFileSync(outPath, JSON.stringify(fixture, null, 2), 'utf-8');

console.log(`✅ Exported ${categories.length} categories and ${policies.length} policies`);
console.log(`   → ${outPath}`);
