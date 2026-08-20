# TRADINGWEB — 10JQKA Terminal Design System

> Extracted from Stitch AI concept files. Use as reference when implementing React components.

## Source Files
- [market.html](market.html) — Market page with dense grid table
- [company-detail.html](company-detail.html) — Company detail with 2-panel layout
- screener.html — Screener with filter panel (pending)

## Color Tokens

### Backgrounds
| Token | Hex | Usage |
|-------|-----|-------|
| `row-dark` / L0 | `#0a0a0a` | Page background, deepest level |
| `row-light` / L1 | `#111111` | Panel backgrounds, odd rows |
| `surface-container-low` | `#1a1c1c` | Table header, panel title bars |
| `background` | `#121414` | Header background |
| `surface-variant` | `#333535` | Hover state, selected state |
| `#141414` | — | Panel title bar, even rows in side panels |

### Text
| Token | Hex | Usage |
|-------|-----|-------|
| `on-surface` | `#e2e2e2` | Primary text, ticker names |
| `on-surface-variant` | `#d5c4ab` | Secondary text, labels, muted |
| `primary` | `#ffdca1` | Logo text, active nav |

### Data Colors (CRITICAL: Chinese convention)
| Token | Hex | Meaning |
|-------|-----|---------|
| `term-up` / `secondary-container` | `#ff3b30` / `#c5020b` | **RED = PRICE UP** ⬆️ |
| `term-down` / `tertiary-container` | `#00c853` / `#3ae168` | **GREEN = PRICE DOWN** ⬇️ |
| `on-surface` | `#e2e2e2` | Flat/unchanged |

### Accent
| Token | Hex | Usage |
|-------|-----|-------|
| `primary-container` | `#ffb800` | Gold — active tab underline, radar chart, slider thumbs, checkboxes |
| `outline-variant` | `#514532` | Borders, separators |
| `grid-line` | `#2a2a2a` | Table grid lines |

## Typography

| Role | Font | Size | Weight | Line Height |
|------|------|------|--------|-------------|
| `data-primary` | JetBrains Mono | 12px | 500 | 16px |
| `data-secondary` | JetBrains Mono | 11px | 400 | 14px |
| `label-md` | Inter | 13px | 400 | 18px |
| `heading-md` | Inter | 14px | 700 | 20px |
| `heading-lg` | Inter | 16px | 700 | 24px |

## Spacing

| Token | Value | Usage |
|-------|-------|-------|
| `row-height` | 28px | Table rows, info rows |
| `header-height` | 40px | Top header bar |
| `padding-xs` | 2px | Minimal spacing |
| `padding-sm` | 4px | Inner panel padding |
| `padding-md` | 8px | Standard padding |
| `gutter` | 1px | Gap between panels |

## Component Patterns

### Table (Market/Screener)
- CSS Grid with explicit column widths
- `grid-template-columns: 80px 60px 200px 150px...`
- Visible 1px borders: `border-right: 1px solid #2a2a2a; border-bottom: 1px solid #2a2a2a`
- Frozen first column with `position: sticky; left: 0`
- Alternating rows: `#0a0a0a` / `#111111`
- Header: `#1a1c1c` background, sticky top
- Row height: 28px
- Monospace font for all data
- Entire row colored by direction (red/green), except ticker and industry columns

### Side Info Panel (Company Detail)
- Title bar: 28px height, `#141414` bg, uppercase 13px text
- Content: alternating row backgrounds `#111111` / `#141414`
- Key-value pairs: label left (muted), value right (data font)
- 1px border with `#2a2a2a`

### Radar Chart (Health Score)
- SVG pentagon with concentric grids
- Gold `#ffb800` data polygon with `opacity: 0.2` fill
- Gold dots at vertices
- Dark background `#0a0a0a`
- Labels in `data-secondary` font

### Navigation (Header)
- Height: 40px
- Active tab: gold text + bottom border-2
- Inactive: `on-surface-variant` text
- No rounded corners
- Exchange pills: 24px height, square corners

### Status Bar (Footer)
- Height: 28px
- Background: `#0c0f0f` (darkest)
- `data-secondary` font (11px)
- Market stats left, timestamp right
- Colored dots for up/down/flat counts

## Scrollbar
```css
::-webkit-scrollbar { width: 8px; height: 8px; }
::-webkit-scrollbar-track { background: #0a0a0a; border-left: 1px solid #2a2a2a; }
::-webkit-scrollbar-thumb { background: #333535; }
::-webkit-scrollbar-thumb:hover { background: #514532; }
```

## Responsive Rules
- Desktop: Full grid table, multi-panel layout
- Mobile: Card list view, stacked panels, bottom tab bar
- Breakpoint: `md` (768px) for panel split
