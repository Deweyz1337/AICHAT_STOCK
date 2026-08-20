import { useViewportMode } from "./useViewportMode";

export function useIsMobile(): boolean {
  return useViewportMode().isMobile;
}
