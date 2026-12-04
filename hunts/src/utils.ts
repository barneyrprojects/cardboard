import {
  DEFAULT_PRIORITY,
  SPECIAL_TAG_ORDER,
  STATUS_SORT_ORDER,
} from "./constants";
import { Puzzle, PuzzleTag } from "./types";

export function isLightColor(color: string): boolean {
  const hex = color.replace(/^#/, "");
  if (hex.length !== 6) {
    return false;
  }
  const r = parseInt(hex.slice(0, 2), 16);
  const g = parseInt(hex.slice(2, 4), 16);
  const b = parseInt(hex.slice(4, 6), 16);
  if (Number.isNaN(r) || Number.isNaN(g) || Number.isNaN(b)) {
    return false;
  }
  const brightness = (r * 299 + g * 587 + b * 114) / 1000;
  return brightness >= 140;
}

export function sortPuzzleTags(tags: PuzzleTag[]): PuzzleTag[] {
  const priorityMap = new Map(
    SPECIAL_TAG_ORDER.map((name, idx) => [name.toLowerCase(), idx])
  );
  return [...tags].sort((a, b) => {
    const aRank = priorityMap.get(a.name.toLowerCase());
    const bRank = priorityMap.get(b.name.toLowerCase());
    if (aRank !== undefined && bRank !== undefined) {
      return aRank - bRank;
    }
    if (aRank !== undefined) {
      return -1;
    }
    if (bRank !== undefined) {
      return 1;
    }
    return a.id - b.id;
  });
}

function priorityOf(puzzle: Puzzle): number {
  return puzzle.priority ?? DEFAULT_PRIORITY;
}

// Default dashboard order: solved puzzles last and feeders before metas (so
// meta groups stay together), then priority, then status, then newest first.
// `priorityDescending` flips only the priority step. With `viewerCount`,
// the most-watched puzzles come first, before priority.
export function makePuzzleComparator(
  priorityDescending = true,
  viewerCount?: (puzzle: Puzzle) => number
) {
  return (a: Puzzle, b: Puzzle) => {
    // Solved puzzles should appear below unsolved ones
    if (a.status == "SOLVED" && b.status != "SOLVED") {
      return 1;
    } else if (b.status == "SOLVED" && a.status != "SOLVED") {
      return -1;
    }
    // Feeders before metas
    if (!a.is_meta && b.is_meta) {
      return -1;
    } else if (a.is_meta && !b.is_meta) {
      return 1;
    }
    if (viewerCount) {
      const viewerDiff = viewerCount(b) - viewerCount(a);
      if (viewerDiff != 0) {
        return viewerDiff;
      }
    }
    if (priorityOf(a) != priorityOf(b)) {
      return priorityDescending
        ? priorityOf(b) - priorityOf(a)
        : priorityOf(a) - priorityOf(b);
    }
    const statusDiff =
      (STATUS_SORT_ORDER[a.status] ?? 0) - (STATUS_SORT_ORDER[b.status] ?? 0);
    if (statusDiff != 0) {
      return statusDiff;
    }
    // Newer puzzles before old ones
    return Date.parse(b.created_on) - Date.parse(a.created_on);
  };
}

export const puzzleComparator = makePuzzleComparator(true);
