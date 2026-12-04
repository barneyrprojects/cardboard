import { StateCreator } from "zustand";
import { immer } from "zustand/middleware/immer"; // eslint-disable-line

import type { RootState } from "./store";
import type { PuzzleId, Viewer } from "./types";

// Live "who's looking at what", pushed over websockets (realtime app).
export interface ViewersSlice {
  viewersSlice: {
    byPuzzle: Record<string, Viewer[]>;
    connected: boolean;
    setSnapshot: (byPuzzle: Record<string, Viewer[]>) => void;
    setPuzzleViewers: (puzzleId: PuzzleId, viewers: Viewer[]) => void;
    setConnected: (connected: boolean) => void;
    // Discord voice channel id -> names of who's in it (from the bot).
    voiceOccupancy: Record<string, string[]>;
    setVoiceOccupancy: (channels: Record<string, string[]>) => void;
  };
}

const NO_VIEWERS: Viewer[] = [];

export const viewersOf = (
  byPuzzle: Record<string, Viewer[]>,
  puzzleId: PuzzleId
): Viewer[] => byPuzzle[String(puzzleId)] ?? NO_VIEWERS;

export const viewersSlice: StateCreator<
  RootState,
  [["zustand/devtools", never], ["zustand/immer", never]],
  [],
  ViewersSlice
> = (set) => ({
  viewersSlice: {
    byPuzzle: {},
    connected: false,
    voiceOccupancy: {},

    setSnapshot: (byPuzzle) => {
      set((state) => {
        state.viewersSlice.byPuzzle = byPuzzle;
      });
    },
    setPuzzleViewers: (puzzleId, viewers) => {
      set((state) => {
        if (viewers.length > 0) {
          state.viewersSlice.byPuzzle[String(puzzleId)] = viewers;
        } else {
          delete state.viewersSlice.byPuzzle[String(puzzleId)];
        }
      });
    },
    setConnected: (connected) => {
      set((state) => {
        state.viewersSlice.connected = connected;
      });
    },
    setVoiceOccupancy: (channels) => {
      set((state) => {
        state.viewersSlice.voiceOccupancy = channels;
      });
    },
  },
});

export default viewersSlice;
