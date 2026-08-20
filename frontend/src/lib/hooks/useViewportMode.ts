import { useEffect, useState } from "react";

/**
 * Viewport tiers (Tailwind-aligned):
 * - phone:   max-width 767px   (md-)  → bottom tabs, compact chrome
 * - tablet:  768px–1023px      (md–lg) → often needs compact chart UI (no side rails)
 * - desktop: min-width 1024px  (lg+)  → full toolbars / side rails
 */
export interface ViewportMode {
  isMobile: boolean;
  isTablet: boolean;
  /** Phone + tablet: prefer compact chart/tool chrome over desktop side rails. */
  isCompactChart: boolean;
  isDesktop: boolean;
  isSmallPhone: boolean;
  isTouch: boolean;
  canHover: boolean;
}

const QUERIES = {
  mobile: "(max-width: 767px)",
  tablet: "(min-width: 768px) and (max-width: 1023px)",
  compactChart: "(max-width: 1023px)",
  desktop: "(min-width: 1024px)",
  smallPhone: "(max-width: 389px)",
  touch: "(pointer: coarse)",
  hover: "(hover: hover)",
};

const DEFAULT_VIEWPORT_MODE: ViewportMode = {
  isMobile: false,
  isTablet: false,
  isCompactChart: false,
  isDesktop: true,
  isSmallPhone: false,
  isTouch: false,
  canHover: true,
};

function readViewportMode(): ViewportMode {
  if (typeof window === "undefined") {
    return DEFAULT_VIEWPORT_MODE;
  }

  const isMobile = window.matchMedia(QUERIES.mobile).matches;
  const isTablet = window.matchMedia(QUERIES.tablet).matches;
  const isCompactChart = window.matchMedia(QUERIES.compactChart).matches;
  const isDesktop = window.matchMedia(QUERIES.desktop).matches;

  return {
    isMobile,
    isTablet,
    isCompactChart,
    isDesktop,
    isSmallPhone: window.matchMedia(QUERIES.smallPhone).matches,
    isTouch: window.matchMedia(QUERIES.touch).matches,
    canHover: window.matchMedia(QUERIES.hover).matches,
  };
}

/**
 * Lazy initial state reads matchMedia on first client render (avoids desktop flash on phones).
 */
export function useViewportMode(): ViewportMode {
  const [mode, setMode] = useState<ViewportMode>(readViewportMode);

  useEffect(() => {
    if (typeof window === "undefined") return;

    const mediaQueries = Object.values(QUERIES).map((query) => window.matchMedia(query));
    const onChange = () => setMode(readViewportMode());

    mediaQueries.forEach((mql) => mql.addEventListener("change", onChange));
    onChange();

    return () => {
      mediaQueries.forEach((mql) => mql.removeEventListener("change", onChange));
    };
  }, []);

  return mode;
}
