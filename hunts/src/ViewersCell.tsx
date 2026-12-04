import React from "react";
import { OverlayTrigger, Tooltip } from "react-bootstrap";
import { useTranslation } from "react-i18next";

import { useStore } from "./store";
import type { PuzzleRow, Viewer } from "./types";
import { viewersOf } from "./viewersSlice";

// Stable colour per user for avatar circles.
const AVATAR_COLORS = [
  "#0d6efd",
  "#6610f2",
  "#d63384",
  "#fd7e14",
  "#198754",
  "#20c997",
  "#0dcaf0",
  "#6f42c1",
  "#dc3545",
  "#495057",
];

export const avatarColor = (userId: number) =>
  AVATAR_COLORS[Math.abs(userId) % AVATAR_COLORS.length];

export const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]!.toUpperCase())
    .join("") || "?";

export function ViewerAvatar({
  viewer,
  size = 28,
}: {
  viewer: Viewer;
  size?: number;
}) {
  const { t } = useTranslation();
  return (
    <span
      className={`cb-avatar${viewer.active ? "" : " cb-avatar-idle"}`}
      style={{
        width: size,
        height: size,
        fontSize: size * 0.4,
        backgroundColor: avatarColor(viewer.user_id),
      }}
      title={`${viewer.name}${viewer.active ? "" : ` (${t("viewer-idle")})`}`}
    >
      {initials(viewer.name)}
    </span>
  );
}

export function viewerNames(viewers: Viewer[], idleLabel: string) {
  return viewers
    .map((v) => (v.active ? v.name : `${v.name} (${idleLabel})`))
    .join(", ");
}

// Dashboard column: 👁 N, with the names on hover.
export default function ViewersCell({ row }: { row: PuzzleRow }) {
  const { t } = useTranslation();
  const viewers = useStore((store) =>
    viewersOf(store.viewersSlice.byPuzzle, row.original.id)
  );
  if (viewers.length === 0) {
    return null;
  }
  const activeCount = viewers.filter((v) => v.active).length;
  return (
    <OverlayTrigger
      placement="left"
      overlay={
        <Tooltip id={`viewers-${row.id}`}>
          {viewerNames(viewers, t("viewer-idle"))}
        </Tooltip>
      }
    >
      <span
        className={`cb-viewers-count${
          activeCount === 0 ? " text-body-secondary" : ""
        }`}
        aria-label={t("viewers-count", { count: viewers.length })}
      >
        👁 {viewers.length}
      </span>
    </OverlayTrigger>
  );
}
