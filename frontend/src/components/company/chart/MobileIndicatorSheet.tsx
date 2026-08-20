import { Settings2, Trash2 } from "lucide-react";

import { MobileSheet } from "../../ui/mobile/MobileSheet";
import { INDICATOR_REGISTRY } from "../../../lib/indicators/registry";
import type { IndicatorCode, IndicatorConfig } from "../../../lib/indicators/types";

interface MobileIndicatorSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  configs: IndicatorConfig[];
  onToggle: (id: string) => void;
  onEdit: (config: IndicatorConfig) => void;
  onRemove: (id: string) => void;
  onAdd: (code: IndicatorCode) => void;
  getDisabledReason: (code: IndicatorCode) => string | undefined;
}

export function MobileIndicatorSheet({
  open,
  onOpenChange,
  configs,
  onToggle,
  onEdit,
  onRemove,
  onAdd,
  getDisabledReason,
}: MobileIndicatorSheetProps) {
  return (
    <MobileSheet open={open} onOpenChange={onOpenChange} title="Indicators" snapPoints={["55%", "85%"]}>
      <div className="space-y-4">
        <div className="space-y-2">
          {configs.length === 0 ? (
            <div className="py-3 text-sm text-[#8f8f8f]">No active indicators</div>
          ) : configs.map((config) => (
            <div key={config.id} className="flex min-h-11 items-center gap-2 border border-[#2a2a2a] bg-[#0f1111] px-3">
              <button type="button" onClick={() => onToggle(config.id)} className="flex min-h-11 flex-1 items-center justify-between text-left">
                <span className="text-sm font-semibold text-[#f1f1f1]">{config.code}</span>
                <span className={config.enabled ? "text-xs text-[#ffb800]" : "text-xs text-[#8f8f8f]"}>
                  {config.enabled ? "On" : "Off"}
                </span>
              </button>
              <button type="button" onClick={() => onEdit(config)} className="grid h-11 w-11 place-items-center text-[#d8d8d8]" aria-label={`Edit ${config.code}`}>
                <Settings2 className="h-4 w-4" />
              </button>
              <button type="button" onClick={() => onRemove(config.id)} className="grid h-11 w-11 place-items-center text-[#d8d8d8]" aria-label={`Remove ${config.code}`}>
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
          ))}
        </div>
        <div className="grid grid-cols-2 gap-2">
          {(Object.keys(INDICATOR_REGISTRY) as IndicatorCode[]).map((code) => {
            const disabledReason = getDisabledReason(code);
            return (
              <button
                key={code}
                type="button"
                onClick={() => onAdd(code)}
                disabled={Boolean(disabledReason)}
                title={disabledReason}
                className="min-h-11 border border-[#2a2a2a] bg-[#111111] px-3 text-left text-sm font-semibold text-[#f1f1f1] disabled:opacity-45"
              >
                {code}
              </button>
            );
          })}
        </div>
      </div>
    </MobileSheet>
  );
}
