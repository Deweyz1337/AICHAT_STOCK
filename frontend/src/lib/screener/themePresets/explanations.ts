import type { ThemeScoredStock } from "./types";

export function buildThemeExplanation(scored: ThemeScoredStock): string[] {
    return scored.reasons.slice(0, 4);
}
