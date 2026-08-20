import { useEffect, useMemo, useState, type ReactNode } from "react";
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerHeader,
  DrawerTitle,
} from "../ui/drawer";

interface MobileSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
  snapPoints?: Array<number | string>;
  activeSnapPoint?: number | string | null;
  setActiveSnapPoint?: (snapPoint: number | string | null) => void;
  snapMode?: "snap" | "height";
}

function normalizeSnapPoint(snapPoint: number | string): number | string {
  if (typeof snapPoint !== "string") return snapPoint;
  if (!snapPoint.endsWith("%")) return snapPoint;

  const percentage = Number.parseFloat(snapPoint);
  return Number.isFinite(percentage) ? percentage / 100 : snapPoint;
}

export function MobileSheet({
  open,
  onOpenChange,
  title,
  description,
  children,
  snapPoints = [0.5, 0.85],
  activeSnapPoint,
  setActiveSnapPoint,
  snapMode = "snap",
}: MobileSheetProps) {
  const normalizedSnapPoints = useMemo(() => snapPoints.map(normalizeSnapPoint), [snapPoints]);
  const defaultSnapPoint = normalizedSnapPoints[normalizedSnapPoints.length - 1] ?? null;
  const [internalActiveSnapPoint, setInternalActiveSnapPoint] = useState<number | string | null>(defaultSnapPoint);
  const resolvedActiveSnapPoint = activeSnapPoint ?? internalActiveSnapPoint;
  const resolvedSetActiveSnapPoint = setActiveSnapPoint ?? setInternalActiveSnapPoint;
  const usesVaulSnap = snapMode === "snap";

  useEffect(() => {
    if (open) setInternalActiveSnapPoint(defaultSnapPoint);
  }, [defaultSnapPoint, open]);

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      snapPoints={usesVaulSnap ? normalizedSnapPoints : undefined}
      activeSnapPoint={usesVaulSnap ? resolvedActiveSnapPoint : undefined}
      setActiveSnapPoint={usesVaulSnap ? resolvedSetActiveSnapPoint : undefined}
    >
      <DrawerContent
        showHandle={false}
        className={`border-[#2a2a2a] bg-[#111313] pb-safe text-foreground ${
          usesVaulSnap ? "!h-[100dvh] !max-h-[100dvh]" : "max-h-[85dvh]"
        }`}
      >
        <div className="mobile-sheet-handle mx-auto mt-3 bg-[#5f5f5f]" aria-hidden="true" />
        <DrawerHeader>
          <DrawerTitle>{title}</DrawerTitle>
          {description ? <DrawerDescription>{description}</DrawerDescription> : null}
        </DrawerHeader>
        <div className="min-h-0 flex-1 overflow-auto px-4 pb-4">{children}</div>
      </DrawerContent>
    </Drawer>
  );
}
