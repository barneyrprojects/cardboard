import { create } from "zustand";
import { devtools } from "zustand/middleware";
import { immer } from "zustand/middleware/immer";

import { alertSlice, AlertSlice } from "./alertSlice";
import { announcementsSlice, AnnouncementsSlice } from "./announcementsSlice";
import { chatSlice, ChatSlice } from "./chatSlice";
import {
  collapsedPuzzlesSlice,
  CollapsedPuzzlesSlice,
} from "./collapsedPuzzlesSlice";
import { filterSlice, FilterSlice } from "./filterSlice";
import { huntSlice, HuntSlice } from "./huntSlice";
import { modalSlice, ModalSlice } from "./modalSlice";
import { puzzlesSlice, PuzzlesSlice } from "./puzzlesSlice";
import { viewersSlice, ViewersSlice } from "./viewersSlice";

export type RootState = AlertSlice &
  AnnouncementsSlice &
  ChatSlice &
  CollapsedPuzzlesSlice &
  FilterSlice &
  HuntSlice &
  ModalSlice &
  PuzzlesSlice &
  ViewersSlice;

export const useStore = create<
  RootState,
  [["zustand/devtools", never], ["zustand/immer", never]]
>(
  devtools(
    immer((...a) => ({
      ...alertSlice(...a),
      ...announcementsSlice(...a),
      ...chatSlice(...a),
      ...collapsedPuzzlesSlice(...a),
      ...filterSlice(...a),
      ...huntSlice(...a),
      ...modalSlice(...a),
      ...puzzlesSlice(...a),
      ...viewersSlice(...a),
    }))
  )
);
