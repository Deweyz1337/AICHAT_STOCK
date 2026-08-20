import { useEffect, useState } from "react";
import { MobileSheet } from "../ui/mobile/MobileSheet";
import { Slider } from "../ui/ui/slider";
import { useFilterStore, type RangeFilter } from "../../lib/store/filterStore";
import { getLanguageLocale, t, useLanguageStore } from "../../lib/store/languageStore";
import type { BBPosition, MACDSignal, MADirection, MAFilter, PriceChangeFilter } from "../../types/stock";
import { MobileICBDrilldown, type MobileICBValue } from "./MobileICBDrilldown";
import { parseNumber } from "./FilterWorkbench";
import { getMobileFilterSections, type MobileFilterSection } from "./mobileFilterModel";
import {
  getMarketCapMaxDisplay,
  getMarketCapStep,
  toMarketCapDisplayRange,
  toMarketCapStoredRange,
} from "./marketCapRange";

type RangeMode = "between" | "gte" | "lte";

interface MobileFilterSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

interface DraftFilters {
  exchange: string[];
  icb: MobileICBValue;
  marketCapFilter?: RangeFilter;
  volumeFilter?: RangeFilter;
  priceChangeFilter?: PriceChangeFilter;
  peFilter?: RangeFilter;
  pbFilter?: RangeFilter;
  roeFilter?: RangeFilter;
  roaFilter?: RangeFilter;
  rsiFilter?: RangeFilter;
  maFilter?: MAFilter;
  macdFilter?: { signal: MACDSignal };
  bbFilter?: { position: BBPosition };
}

const EXCHANGES = ["HOSE", "HNX", "UPCOM"];

function cloneRange(value?: RangeFilter): RangeFilter | undefined {
  if (!value) return undefined;
  return { ...value };
}

function parseOptionalNumber(value: string, parse: (value: string) => number = Number): number | undefined {
  if (value.trim() === "") return undefined;
  const parsed = parse(value);
  return Number.isFinite(parsed) ? parsed : undefined;
}

function formatInputValue(value: number | undefined, format: (value: number) => string = String): string {
  return value === undefined ? "" : format(value);
}

function modeFromRange(value?: RangeFilter): RangeMode {
  if (value?.min !== undefined && value?.max === undefined) return "gte";
  if (value?.max !== undefined && value?.min === undefined) return "lte";
  return "between";
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function rangeToSliderValue(value: RangeFilter | undefined, min: number, max: number): [number, number] {
  return [value?.min ?? min, value?.max ?? max];
}

function rangeFromSliderValue(value: [number, number], min: number, max: number): RangeFilter | undefined {
  if (value[0] === min && value[1] === max) return undefined;
  return {
    min: value[0] > min ? value[0] : undefined,
    max: value[1] < max ? value[1] : undefined,
  };
}

function RangeDraftRow({
  label,
  value,
  onChange,
  unit,
  min,
  max,
  step,
  format = String,
  parse = Number,
}: {
  label: string;
  value?: RangeFilter;
  onChange: (value: RangeFilter | undefined) => void;
  unit?: string;
  min: number;
  max: number;
  step: number;
  format?: (value: number) => string;
  parse?: (value: string) => number;
}) {
  const language = useLanguageStore((state) => state.language);
  const [mode, setMode] = useState<RangeMode>(() => modeFromRange(value));
  const [sliderValue, setSliderValue] = useState<[number, number]>(() => rangeToSliderValue(value, min, max));

  useEffect(() => {
    setMode((currentMode) => {
      const nextMode = modeFromRange(value);
      const isPartialBetweenValue = currentMode === "between"
        && value
        && ((value.min !== undefined && value.max === undefined) || (value.max !== undefined && value.min === undefined));
      return isPartialBetweenValue ? currentMode : nextMode;
    });
    setSliderValue(rangeToSliderValue(value, min, max));
  }, [max, min, value]);

  const setModeAndTrimValue = (nextMode: RangeMode) => {
    setMode(nextMode);
    if (!value) return;
    if (nextMode === "gte") {
      onChange(value.min !== undefined ? { min: value.min } : undefined);
    } else if (nextMode === "lte") {
      onChange(value.max !== undefined ? { max: value.max } : undefined);
    }
  };

  const update = (key: "min" | "max", text: string) => {
    const parsed = parseOptionalNumber(text, parse);
    const next = mode === "between"
      ? { ...(value || {}), [key]: parsed }
      : mode === "gte"
        ? { min: parsed }
        : { max: parsed };
    if (next.min === undefined && next.max === undefined) {
      onChange(undefined);
      return;
    }
    onChange(next);
  };
  const updateBetweenInput = (key: "min" | "max", text: string) => {
    const parsed = parseOptionalNumber(text, parse);
    if (parsed === undefined) {
      update(key, text);
      return;
    }

    const clamped = clamp(parsed, min, max);
    const nextSliderValue: [number, number] = key === "min"
      ? [clamped, Math.max(clamped, sliderValue[1])]
      : [Math.min(clamped, sliderValue[0]), clamped];
    setSliderValue(nextSliderValue);
    onChange(rangeFromSliderValue(nextSliderValue, min, max));
  };
  const commitSliderValue = (next: number[]) => {
    if (next.length < 2) return;
    const normalized: [number, number] = [next[0], next[1]];
    setSliderValue(normalized);
    onChange(rangeFromSliderValue(normalized, min, max));
  };

  return (
    <div role="group" aria-label={label} data-mobile-range-row className="space-y-3 border-b border-[#242424] py-3">
      <div className="flex items-center justify-between gap-3">
        <div>
          <div className="text-sm font-semibold text-[#e2e2e2]">{label}</div>
          {unit ? <div className="text-[11px] text-[#8f8f8f]">{unit}</div> : null}
        </div>
        {value ? (
          <button
            type="button"
            onClick={() => onChange(undefined)}
            className="h-8 px-2 text-xs font-semibold text-[#ff6b6b]"
          >
            {t("action.clear", language)}
          </button>
        ) : null}
      </div>
      <div className="grid grid-cols-3 gap-1 bg-[#0c0f0f] p-1">
        {[
          ["between", t("filter.mode.between", language)],
          ["gte", t("filter.mode.gte", language)],
          ["lte", t("filter.mode.lte", language)],
        ].map(([key, text]) => (
          <button
            key={key}
            type="button"
            onClick={() => setModeAndTrimValue(key as RangeMode)}
            className={`h-9 text-[11px] font-semibold ${
              mode === key ? "bg-[#ffb800] text-[#0a0a0a]" : "text-[#d5c4ab]"
            }`}
          >
            {text}
          </button>
        ))}
      </div>
      {mode === "between" ? (
        <div className="space-y-3">
          <Slider
            min={min}
            max={max}
            step={step}
            value={sliderValue}
            onValueChange={(next) => {
              if (next.length >= 2) setSliderValue([next[0], next[1]]);
            }}
            onValueCommit={commitSliderValue}
            className="py-2 [&_[data-slot=slider-track]]:h-1.5 [&_[data-slot=slider-track]]:bg-[#3a3a3a] [&_[data-slot=slider-range]]:bg-[#ffb800] [&_[data-slot=slider-thumb]]:h-5 [&_[data-slot=slider-thumb]]:w-5 [&_[data-slot=slider-thumb]]:border-[#f4f4f4] [&_[data-slot=slider-thumb]]:bg-[#f4f4f4]"
          />
          <div className="grid grid-cols-2 gap-2">
            <input
              value={formatInputValue(sliderValue[0], format)}
              onChange={(event) => updateBetweenInput("min", event.target.value)}
              inputMode="decimal"
              placeholder={`${t("filter.from", language)}${unit ? ` ${unit}` : ""}`}
              className="h-10 border border-[#2a2a2a] bg-[#0c0f0f] px-3 text-sm text-[#f4ead3] outline-none focus:border-[#ffb800]"
            />
            <input
              value={formatInputValue(sliderValue[1], format)}
              onChange={(event) => updateBetweenInput("max", event.target.value)}
              inputMode="decimal"
              placeholder={`${t("filter.to", language)}${unit ? ` ${unit}` : ""}`}
              className="h-10 border border-[#2a2a2a] bg-[#0c0f0f] px-3 text-sm text-[#f4ead3] outline-none focus:border-[#ffb800]"
            />
          </div>
        </div>
      ) : (
        <input
          value={formatInputValue(mode === "gte" ? value?.min : value?.max, format)}
          onChange={(event) => update(mode === "gte" ? "min" : "max", event.target.value)}
          inputMode="decimal"
          placeholder={`${mode === "gte" ? "≥" : "≤"} ${t("filter.value", language)}${unit ? ` ${unit}` : ""}`}
          className="h-10 w-full border border-[#2a2a2a] bg-[#0c0f0f] px-3 text-sm text-[#f4ead3] outline-none focus:border-[#ffb800]"
        />
      )}
    </div>
  );
}

function MobileToggleRow({
  label,
  selected,
  onToggle,
}: {
  label: string;
  selected: boolean;
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onToggle}
      className={`flex min-h-12 w-full items-center justify-between border-b border-[#242424] py-3 text-left text-sm ${
        selected ? "text-[#ffb800]" : "text-[#e2e2e2]"
      }`}
    >
      <span className="font-semibold">{label}</span>
      <span className={`h-6 w-10 border transition-colors ${
        selected ? "border-[#ffb800] bg-[#ffb800]" : "border-[#4a4a4a] bg-[#111111]"
      }`}>
        <span className={`block h-full w-1/2 bg-[#f4f4f4] transition-transform ${
          selected ? "translate-x-full" : "translate-x-0"
        }`} />
      </span>
    </button>
  );
}

function draftFromStore(): DraftFilters {
  const state = useFilterStore.getState();
  return {
    exchange: state.exchange ? [...state.exchange] : [],
    icb: {
      icb_level1: state.icb_level1,
      icb_level2: state.icb_level2,
      icb_level3: state.icb_level3,
      icb_level4: state.icb_level4,
    },
    marketCapFilter: cloneRange(state.marketCapFilter),
    volumeFilter: cloneRange(state.volumeFilter),
    priceChangeFilter: state.priceChangeFilter ? { ...state.priceChangeFilter } : undefined,
    peFilter: cloneRange(state.peFilter),
    pbFilter: cloneRange(state.pbFilter),
    roeFilter: cloneRange(state.roeFilter),
    roaFilter: cloneRange(state.roaFilter),
    rsiFilter: cloneRange(state.rsiFilter),
    maFilter: state.maFilter ? { ...state.maFilter } : undefined,
    macdFilter: state.macdFilter ? { ...state.macdFilter } : undefined,
    bbFilter: state.bbFilter ? { ...state.bbFilter } : undefined,
  };
}

export function MobileFilterSheet({ open, onOpenChange }: MobileFilterSheetProps) {
  const store = useFilterStore();
  const language = useLanguageStore((state) => state.language);
  const locale = getLanguageLocale(language);
  const [draft, setDraft] = useState<DraftFilters>(() => draftFromStore());

  useEffect(() => {
    if (open) setDraft(draftFromStore());
  }, [open]);

  const sections = getMobileFilterSections(language);
  const formatNumber = (value: number) => new Intl.NumberFormat(locale).format(value);
  const updateMarketCapFilter = (value: RangeFilter | undefined) => {
    updateDraft({
      marketCapFilter: toMarketCapStoredRange(value, language),
    });
  };

  const updateDraft = (next: Partial<DraftFilters>) => {
    setDraft((current) => ({ ...current, ...next }));
  };

  const applyDraft = () => {
    store.setExchanges(draft.exchange);
    store.setICBLevel1(draft.icb.icb_level1 || null);
    store.setICBLevel2(draft.icb.icb_level2 || null);
    store.setICBLevel3(draft.icb.icb_level3 || null);
    store.setICBLevel4(draft.icb.icb_level4 || null);
    store.setMarketCapFilter(draft.marketCapFilter);
    store.setVolumeFilter(draft.volumeFilter);
    store.setPriceChangeFilter(draft.priceChangeFilter);
    store.setPEFilter(draft.peFilter);
    store.setPBFilter(draft.pbFilter);
    store.setROEFilter(draft.roeFilter);
    store.setROAFilter(draft.roaFilter);
    store.setRSIFilter(draft.rsiFilter);
    store.setMAFilter(draft.maFilter);
    store.setMACDFilter(draft.macdFilter);
    store.setBBFilter(draft.bbFilter);
    onOpenChange(false);
  };

  const clearFilters = () => {
    store.reset();
    setDraft(draftFromStore());
    onOpenChange(false);
  };

  const renderSection = (section: MobileFilterSection) => {
    if (section.id === "technical") {
      return (
        <div className="space-y-1">
          <RangeDraftRow label="RSI" min={0} max={100} step={1} value={draft.rsiFilter} onChange={(rsiFilter) => updateDraft({ rsiFilter })} />
          <MobileToggleRow
            label={t("filter.maPosition", language)}
            selected={Boolean(draft.maFilter)}
            onToggle={() => updateDraft({ maFilter: draft.maFilter ? undefined : { type: "SMA_20", direction: "above" as MADirection } })}
          />
          <MobileToggleRow
            label={t("filter.macd.bullish", language)}
            selected={Boolean(draft.macdFilter)}
            onToggle={() => updateDraft({ macdFilter: draft.macdFilter ? undefined : { signal: "bullish" } })}
          />
          <MobileToggleRow
            label={t("filter.bb.between", language)}
            selected={Boolean(draft.bbFilter)}
            onToggle={() => updateDraft({ bbFilter: draft.bbFilter ? undefined : { position: "between" } })}
          />
        </div>
      );
    }

    if (section.id === "ratios") {
      return (
        <div className="space-y-1">
          <RangeDraftRow label="P/E" min={0} max={100} step={1} value={draft.peFilter} onChange={(peFilter) => updateDraft({ peFilter })} />
          <RangeDraftRow label="P/B" min={0} max={20} step={0.5} value={draft.pbFilter} onChange={(pbFilter) => updateDraft({ pbFilter })} />
          <RangeDraftRow label="ROE" min={0} max={50} step={1} value={draft.roeFilter} onChange={(roeFilter) => updateDraft({ roeFilter })} unit="%" />
          <RangeDraftRow label="ROA" min={0} max={30} step={1} value={draft.roaFilter} onChange={(roaFilter) => updateDraft({ roaFilter })} unit="%" />
        </div>
      );
    }

    return (
      <div className="space-y-1">
        <div className="border-b border-[#242424] py-3">
          <div className="mb-2 text-sm font-semibold text-[#e2e2e2]">{t("filter.exchange", language)}</div>
          <div className="grid grid-cols-3 gap-2">
            {EXCHANGES.map((exchange) => {
              const selected = draft.exchange.includes(exchange);
              return (
                <button
                  key={exchange}
                  type="button"
                  onClick={() => updateDraft({
                    exchange: selected
                      ? draft.exchange.filter((item) => item !== exchange)
                      : [...draft.exchange, exchange],
                  })}
                  className={`mobile-touch-target h-10 text-xs font-semibold ${
                    selected ? "bg-[#ffb800] text-[#0a0a0a]" : "border border-[#2a2a2a] bg-[#0c0f0f] text-[#d5c4ab]"
                  }`}
                >
                  {exchange}
                </button>
              );
            })}
          </div>
        </div>
        <div className="border-b border-[#242424] py-3">
          <div className="mb-2 text-sm font-semibold text-[#e2e2e2]">{t("filter.icb", language)}</div>
          <MobileICBDrilldown value={draft.icb} onChange={(icb) => updateDraft({ icb })} />
        </div>
        <RangeDraftRow
          label={`${t("filter.marketCap", language)} (${t("filter.billionVnd", language)})`}
          min={0}
          max={getMarketCapMaxDisplay(language)}
          step={getMarketCapStep(language)}
          value={toMarketCapDisplayRange(draft.marketCapFilter, language)}
          onChange={updateMarketCapFilter}
          format={formatNumber}
          parse={parseNumber}
        />
        <RangeDraftRow
          label={t("screener.volume", language)}
          min={0}
          max={200000000}
          step={100000}
          value={draft.volumeFilter}
          onChange={(volumeFilter) => updateDraft({ volumeFilter })}
          format={formatNumber}
          parse={parseNumber}
        />
        <RangeDraftRow
          label={t("filter.priceChange", language)}
          min={-15}
          max={15}
          step={0.5}
          value={draft.priceChangeFilter}
          onChange={(value) => updateDraft({ priceChangeFilter: value ? { period: draft.priceChangeFilter?.period ?? "1d", ...value } : undefined })}
          unit="%"
        />
      </div>
    );
  };

  return (
    <MobileSheet
      open={open}
      onOpenChange={onOpenChange}
      title={t("filter.mobileButton", language)}
      snapPoints={["85%"]}
      snapMode="height"
    >
      <div className="pb-16">
        {sections.map((section) => (
          <section key={section.id} className="mb-5">
            <h2 className="mb-2 text-xs font-bold uppercase tracking-wide text-[#ffb800]">{section.label}</h2>
            {renderSection(section)}
          </section>
        ))}
      </div>
      <div className="fixed inset-x-0 bottom-0 z-10 grid grid-cols-3 gap-2 border-t border-[#2a2a2a] bg-[#111313] px-4 py-3 pb-safe">
        <button type="button" onClick={applyDraft} className="mobile-touch-target bg-[#ffb800] text-sm font-bold text-[#0a0a0a]">
          {t("action.apply", language)}
        </button>
        <button type="button" onClick={clearFilters} className="mobile-touch-target border border-[#2a2a2a] text-sm font-semibold text-[#ff6b6b]">
          {t("action.clear", language)}
        </button>
        <button type="button" onClick={() => onOpenChange(false)} className="mobile-touch-target border border-[#2a2a2a] text-sm font-semibold text-[#d5c4ab]">
          {t("action.close", language)}
        </button>
      </div>
    </MobileSheet>
  );
}
