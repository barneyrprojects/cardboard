import { useStore } from "./store";
import type { HuntId, PuzzleId } from "./types";
import { useSocket } from "./useSocket";

// Dashboard: keep viewersSlice in sync with /ws/hunts/<id>/.
export function useHuntViewers(huntId: HuntId | null) {
  const { setSnapshot, setPuzzleViewers, setConnected, setVoiceOccupancy } =
    useStore((store) => store.viewersSlice);
  const upsertAnnouncement = useStore(
    (store) => store.announcementsSlice.upsert
  );
  useSocket(huntId ? `/ws/hunts/${huntId}/` : null, {
    onStatus: setConnected,
    onMessage: (data) => {
      if (data.type === "viewers_snapshot") {
        setSnapshot(data.puzzles);
      } else if (data.type === "viewers") {
        setPuzzleViewers(data.puzzle_id as PuzzleId, data.viewers);
      } else if (data.type === "voice_occupancy") {
        setVoiceOccupancy(data.channels);
      } else if (data.type === "announcement") {
        upsertAnnouncement(data.announcement);
      }
    },
  });
}
