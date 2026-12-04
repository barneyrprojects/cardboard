import React from "react";

const STORAGE_KEY = "cardboard-puzzle-left-pane-width";
export const DEFAULT_LEFT_WIDTH = 360;
export const MIN_LEFT_WIDTH = 240;
// Always leave at least this much room for the sheet.
export const MIN_RIGHT_WIDTH = 420;
const KEYBOARD_STEP = 24;

export function clampLeftWidth(width: number, containerWidth: number) {
  const max = Math.max(MIN_LEFT_WIDTH, containerWidth - MIN_RIGHT_WIDTH);
  return Math.round(Math.min(Math.max(width, MIN_LEFT_WIDTH), max));
}

function readStoredWidth(): number {
  try {
    const stored = Number(window.localStorage.getItem(STORAGE_KEY));
    return Number.isFinite(stored) && stored > 0 ? stored : DEFAULT_LEFT_WIDTH;
  } catch {
    return DEFAULT_LEFT_WIDTH;
  }
}

function storeWidth(width: number) {
  try {
    window.localStorage.setItem(STORAGE_KEY, String(width));
  } catch {
    // Private mode or storage full: the width just won't persist.
  }
}

// A draggable vertical divider between two panes. Returns the left pane's
// width, whether a drag is in progress (so iframes can be covered: they
// swallow pointer events mid-drag), and props for the divider element.
export function useSplitter(containerRef: React.RefObject<HTMLElement | null>) {
  const [leftWidth, setLeftWidth] = React.useState(readStoredWidth);
  const [dragging, setDragging] = React.useState(false);

  const containerWidth = () =>
    containerRef.current?.getBoundingClientRect().width ?? window.innerWidth;

  // Keep the stored width valid if the window shrinks.
  React.useEffect(() => {
    const onResize = () =>
      setLeftWidth((w) => clampLeftWidth(w, containerWidth()));
    onResize();
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const commit = (width: number) => {
    const clamped = clampLeftWidth(width, containerWidth());
    setLeftWidth(clamped);
    storeWidth(clamped);
  };

  // A ref, not state: pointer events can arrive before React re-renders.
  const draggingRef = React.useRef(false);

  const widthAt = (clientX: number) => {
    const left = containerRef.current?.getBoundingClientRect().left ?? 0;
    return clampLeftWidth(clientX - left, containerWidth());
  };

  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    draggingRef.current = true;
    setDragging(true);
  };

  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (draggingRef.current) {
      setLeftWidth(widthAt(e.clientX));
    }
  };

  const onPointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!draggingRef.current) {
      return;
    }
    draggingRef.current = false;
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId);
    }
    setDragging(false);
    commit(widthAt(e.clientX));
  };

  // A cancelled pointer has no meaningful position: keep what we have.
  const onPointerCancel = () => {
    if (draggingRef.current) {
      draggingRef.current = false;
      setDragging(false);
      commit(leftWidth);
    }
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "ArrowLeft") {
      e.preventDefault();
      commit(leftWidth - KEYBOARD_STEP);
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      commit(leftWidth + KEYBOARD_STEP);
    }
  };

  const onDoubleClick = () => commit(DEFAULT_LEFT_WIDTH);

  return {
    leftWidth,
    dragging,
    dividerProps: {
      role: "separator",
      "aria-orientation": "vertical" as const,
      "aria-valuenow": leftWidth,
      "aria-valuemin": MIN_LEFT_WIDTH,
      tabIndex: 0,
      onPointerDown,
      onPointerMove,
      onPointerUp,
      onPointerCancel,
      onKeyDown,
      onDoubleClick,
    },
  };
}
