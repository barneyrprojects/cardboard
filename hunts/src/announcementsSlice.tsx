import { StateCreator } from "zustand";
import { immer } from "zustand/middleware/immer"; // eslint-disable-line

import api from "./api";
import type { RootState } from "./store";
import type { Announcement, HuntId } from "./types";

// The team's announcements (mirrored from Discord): the list under the bell,
// and this user's read position, which drives the unread badge and pop-up.
export interface AnnouncementsSlice {
  announcementsSlice: {
    items: Announcement[];
    lastReadId: number;
    loaded: boolean;
    configured: boolean;
    load: (huntId: HuntId) => Promise<void>;
    upsert: (announcement: Announcement) => void;
    markAllRead: (huntId: HuntId) => void;
  };
}

const newestFirst = (a: Announcement, b: Announcement) =>
  a.created_at === b.created_at
    ? b.id - a.id
    : a.created_at < b.created_at
    ? 1
    : -1;

export const unreadAnnouncements = (
  items: Announcement[],
  lastReadId: number
) => items.filter((a) => a.id > lastReadId && !a.deleted);

export const announcementsSlice: StateCreator<
  RootState,
  [["zustand/devtools", never], ["zustand/immer", never]],
  [],
  AnnouncementsSlice
> = (set, get) => ({
  announcementsSlice: {
    items: [],
    lastReadId: 0,
    loaded: false,
    configured: false,

    load: async (huntId) => {
      const data = await api.getAnnouncements(huntId);
      set((state) => {
        const s = state.announcementsSlice;
        s.items = data.announcements;
        // Never move backwards (a read may have raced this load).
        s.lastReadId = Math.max(s.lastReadId, data.last_read_id);
        s.configured = data.channel_configured;
        s.loaded = true;
      });
    },
    upsert: (announcement) => {
      set((state) => {
        const s = state.announcementsSlice;
        const others = s.items.filter((a) => a.id !== announcement.id);
        s.items = announcement.deleted
          ? others
          : [...others, announcement].sort(newestFirst);
      });
    },
    markAllRead: (huntId) => {
      const { items, lastReadId } = get().announcementsSlice;
      const newest = Math.max(lastReadId, ...items.map((a) => a.id));
      if (newest <= lastReadId) {
        return;
      }
      set((state) => {
        state.announcementsSlice.lastReadId = newest;
      });
      api.markAnnouncementsRead(huntId, newest).catch(() => {
        // It'll pop up again on the next load; nothing else to do.
      });
    },
  },
});

export default announcementsSlice;
