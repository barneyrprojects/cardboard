import React from "react";

import { useStore } from "../store";
import type { PuzzleId } from "../types";
import { useSocket } from "../useSocket";

export const HEARTBEAT_MS = 20 * 1000;

const presenceState = () =>
  document.visibilityState === "visible" ? "active" : "idle";

// The puzzle page's websocket: announces this tab's presence (heartbeat every
// 20s, and at once when the tab is hidden or shown) and keeps the puzzle's
// viewers in the store. `onOtherMessage` gets everything else (e.g. chat).
export function usePuzzleSocket(
  puzzleId: PuzzleId,
  onOtherMessage?: (data: any) => void
) {
  const { setPuzzleViewers, setConnected, setVoiceOccupancy } = useStore(
    (store) => store.viewersSlice
  );
  const connected = useStore((store) => store.viewersSlice.connected);

  const upsertAnnouncement = useStore(
    (store) => store.announcementsSlice.upsert
  );
  const send = useSocket(`/ws/puzzles/${puzzleId}/`, {
    onStatus: setConnected,
    onOpen: (sendNow) => sendNow({ type: "heartbeat", state: presenceState() }),
    onMessage: (data) => {
      if (data.type === "viewers") {
        setPuzzleViewers(data.puzzle_id as PuzzleId, data.viewers);
      } else if (data.type === "voice_occupancy") {
        setVoiceOccupancy(data.channels);
      } else if (data.type === "announcement") {
        upsertAnnouncement(data.announcement);
      } else {
        onOtherMessage?.(data);
      }
    },
  });

  React.useEffect(() => {
    const beat = () => send({ type: "heartbeat", state: presenceState() });
    const timer = window.setInterval(beat, HEARTBEAT_MS);
    document.addEventListener("visibilitychange", beat);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", beat);
    };
  }, [send]);

  return { send, connected };
}
