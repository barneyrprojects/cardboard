import { StateCreator } from "zustand";
import { immer } from "zustand/middleware/immer"; // eslint-disable-line

import { PuzzleTag, VoiceRoomId } from "./types";
import { RootState } from "./store";

// "all": no filtering; "none": puzzles with no voice room; else one room.
export type VoiceRoomFilter = "all" | "none" | VoiceRoomId;

export enum SOLVE_STATE_FILTER_OPTIONS {
  ALL = 1,
  UNSOLVED = 2, // Excludes all solved puzzles and their feeders.
  UNSOLVED_WITH_SOLVED_METAS = 3, // Includes unsolved feeders with solved metas.
  NEW_ONLY = 4, // Puzzles nobody has started (plus the metas they feed).
}

export interface FilterSlice {
  filterSlice: {
    filterValue: string;
    solveStateFilter: SOLVE_STATE_FILTER_OPTIONS;
    tags: PuzzleTag[];
    voiceRoomFilter: VoiceRoomFilter;
    priorityDescending: boolean;

    setFilterValue: (filterValue: string) => void;
    togglePrioritySort: () => void;
    setVoiceRoomFilter: (voiceRoomFilter: VoiceRoomFilter) => void;
    setSolveStateFilter: (solveStateFilter: SOLVE_STATE_FILTER_OPTIONS) => void;
    toggleFilterTag: (newTag: PuzzleTag) => void;
  };
}

export const filterSlice: StateCreator<
  RootState,
  [["zustand/devtools", never], ["zustand/immer", never]],
  [],
  FilterSlice
> = (set, get) => ({
  filterSlice: {
    filterValue: "",
    solveStateFilter: SOLVE_STATE_FILTER_OPTIONS.ALL,
    tags: [] as PuzzleTag[],
    voiceRoomFilter: "all" as VoiceRoomFilter,
    priorityDescending: true,

    setFilterValue: (filterValue: string) => {
      set((state) => {
        state.filterSlice.filterValue = filterValue;
      });
    },
    togglePrioritySort: () => {
      set((state) => {
        state.filterSlice.priorityDescending =
          !state.filterSlice.priorityDescending;
      });
    },
    setVoiceRoomFilter: (voiceRoomFilter: VoiceRoomFilter) => {
      set((state) => {
        state.filterSlice.voiceRoomFilter = voiceRoomFilter;
      });
    },
    setSolveStateFilter: (solveStateFilter: SOLVE_STATE_FILTER_OPTIONS) => {
      set((state) => {
        state.filterSlice.solveStateFilter = solveStateFilter;
      });
    },
    toggleFilterTag: (newTag: PuzzleTag) => {
      set((state) => {
        if (
          state.filterSlice.tags
            .map((tag: PuzzleTag) => tag.name)
            .includes(newTag.name)
        ) {
          state.filterSlice.tags = state.filterSlice.tags.filter(
            (tag: PuzzleTag) => tag.name !== newTag.name
          );
          return;
        }

        state.filterSlice.tags = state.filterSlice.tags.concat([newTag]);
      });
    },
  },
});

export default filterSlice;
