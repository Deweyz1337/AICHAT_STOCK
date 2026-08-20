import { RotateCcw, RotateCw, Trash2 } from "lucide-react";

import { MobileSheet } from "../../ui/mobile/MobileSheet";
import type { ChartDrawingAction, ChartDrawingTool } from "../CandleVolumeChart";
import { CHART_DRAWING_TOOL_GROUPS } from "../../../lib/chartDrawing/toolCatalog";
import { t, type Language } from "../../../lib/store/languageStore";

interface MobileDrawingSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  selectedTool: ChartDrawingTool;
  language: Language;
  onSelectTool: (tool: ChartDrawingTool) => void;
  onAction: (action: ChartDrawingAction) => void;
}

export function MobileDrawingSheet({
  open,
  onOpenChange,
  selectedTool,
  language,
  onSelectTool,
  onAction,
}: MobileDrawingSheetProps) {
  const selectTool = (tool: ChartDrawingTool) => {
    onSelectTool(tool);
    onOpenChange(false);
  };

  return (
    <MobileSheet open={open} onOpenChange={onOpenChange} title="Draw" snapPoints={["55%", "85%"]}>
      <div className="space-y-4">
        <div className="grid grid-cols-4 gap-2">
          <button type="button" onClick={() => onAction("undo")} className="grid min-h-11 place-items-center border border-[#2a2a2a] bg-[#111111] text-[#f1f1f1]" aria-label="Undo drawing">
            <RotateCcw className="h-4 w-4" />
          </button>
          <button type="button" onClick={() => onAction("redo")} className="grid min-h-11 place-items-center border border-[#2a2a2a] bg-[#111111] text-[#f1f1f1]" aria-label="Redo drawing">
            <RotateCw className="h-4 w-4" />
          </button>
          <button type="button" onClick={() => onAction("delete-selected")} className="grid min-h-11 place-items-center border border-[#2a2a2a] bg-[#111111] text-[#f1f1f1]" aria-label="Delete selected drawing">
            <Trash2 className="h-4 w-4" />
          </button>
          <button type="button" onClick={() => selectTool("crosshair")} className={`min-h-11 border border-[#2a2a2a] px-2 text-xs font-bold ${selectedTool === "crosshair" ? "bg-[#ffb800] text-[#0a0a0a]" : "bg-[#111111] text-[#f1f1f1]"}`}>
            Cross
          </button>
        </div>
        {CHART_DRAWING_TOOL_GROUPS.map((group) => (
          <div key={group.labelKey} className="space-y-2">
            <div className="text-xs font-bold uppercase tracking-wide text-[#8f8f8f]">{t(group.labelKey, language)}</div>
            <div className="grid grid-cols-2 gap-2">
              {group.tools.map((tool) => (
                <button
                  key={tool.id}
                  type="button"
                  onClick={() => selectTool(tool.id)}
                  className={`min-h-11 border border-[#2a2a2a] px-3 text-left text-xs font-semibold ${selectedTool === tool.id ? "bg-[#ffb800] text-[#0a0a0a]" : "bg-[#111111] text-[#f1f1f1]"}`}
                >
                  {t(tool.labelKey, language)}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
    </MobileSheet>
  );
}
