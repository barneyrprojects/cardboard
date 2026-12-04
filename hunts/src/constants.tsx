import type { PuzzlePriority, PuzzleStatus } from "./types";

export const BACKSOLVED_TAG_COLOR = "#198754";

export const SELECTABLE_TAG_COLORS = {
  white: ["White", "#f8f9fa"],
  coral: ["Coral", "#f87171"],
  pink: ["Pink", "#e83e8c"],
  peach: ["Peach", "#fed7aa"],
  orange: ["Orange", "#fd7e14"],
  cream: ["Cream", "#fef08a"],
  mint: ["Mint", "#a7f3d0"],
  lime: ["Lime", "#84cc16"],
  "dark-teal": ["Dark Teal", "#0d9488"],
  "sky-blue": ["Sky Blue", "#bae6fd"],
  blue: ["Blue", "#0d6efd"],
  indigo: ["Indigo", "#4f46e5"],
} as const;

export const DEFAULT_TAG_COLOR = SELECTABLE_TAG_COLORS.white[1];

export const SPECIAL_TAG_ORDER = [
  "High priority",
  "Low priority",
  "Backsolved",
  "Freebie",
  "On campus",
  "Remote",
  "Slog",
  "Grunt work",
  "Grid logic",
  "Non-grid logic",
  "Crossword",
  "Cryptics",
  "Wordplay",
  "Phonetic",
  "Art ID",
  "Image ID",
  "Music ID",
  "Black box",
  "Interactive",
  "Minipuzzles",
  "Meta Matching",
  "Code 🐒",
  "Forensics",
  "Media manipulation",
  "Bio",
  "Chem",
  "Foreign languages",
  "Social Studies",
  "Literature",
  "Geography",
  "Math",
  "Physics",
  "Anime",
  "Board games",
  "Movies",
  "Music Theory",
  "Musical/Theatre",
  "Sports",
  "TV",
  "Video games",
  "MIT knowledge",
  "Submission",
  "Physical puzzle",
  "Live interaction",
  "Jigsaw",
];

export const SHEET_REDIRECT_BASE = "/puzzles/s";
export const CHAT_PLATFORM = "discord";

// Statuses a user can pick directly. SOLVED is offered separately once the
// puzzle has a correct answer; PENDING only comes from the answer queue.
export const USER_SETTABLE_STATUSES: PuzzleStatus[] = [
  "NEW",
  "SOLVING",
  "STUCK",
  "EXTRACTION",
];

// Order used when sorting puzzles of equal priority.
export const STATUS_SORT_ORDER: Record<PuzzleStatus, number> = {
  NEW: 0,
  SOLVING: 1,
  EXTRACTION: 2,
  STUCK: 3,
  PENDING: 4,
  SOLVED: 5,
};

// Highest first, as shown in the priority dropdown.
export const PUZZLE_PRIORITIES: {
  value: PuzzlePriority;
  labelKey: string;
  color: string;
  // Badge text colour that stays readable on `color`.
  textColor: string;
}[] = [
  {
    value: 4,
    labelKey: "priority-urgent",
    color: "#dc3545",
    textColor: "#fff",
  },
  { value: 3, labelKey: "priority-high", color: "#fd7e14", textColor: "#fff" },
  {
    value: 2,
    labelKey: "priority-medium",
    color: "#ffc107",
    textColor: "#212529",
  },
  {
    value: 1,
    labelKey: "priority-low",
    color: "#0dcaf0",
    textColor: "#212529",
  },
];
export const DEFAULT_PRIORITY: PuzzlePriority = 2;
