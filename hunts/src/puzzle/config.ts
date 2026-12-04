import type { HuntId, PuzzleId } from "../types";

// Server-rendered settings for the puzzle page (see ReactPuzzleView), passed
// through a json_script tag so nothing is interpolated into JS by hand.
export interface PuzzlePageConfig {
  huntId: HuntId;
  huntSlug: string;
  puzzleId: PuzzleId;
  // The sheet's own URL, for "open in new tab". Empty if there is no sheet.
  sheetUrl: string;
  // The iframe URL, or null if the sheet can't be embedded.
  sheetEmbedUrl: string | null;
}

export function readPuzzlePageConfig(): PuzzlePageConfig {
  const el = document.getElementById("puzzle-page-config");
  return JSON.parse(el?.textContent ?? "{}") as PuzzlePageConfig;
}
