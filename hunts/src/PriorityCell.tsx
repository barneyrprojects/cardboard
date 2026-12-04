import React from "react";
import { Badge, Dropdown } from "react-bootstrap";
import { useTranslation } from "react-i18next";

import { AlertWindowType } from "./alertSlice";
import { DEFAULT_PRIORITY, PUZZLE_PRIORITIES } from "./constants";
import type { PuzzlePriority, PuzzleRow } from "./types";
import { useStore } from "./store";

export function priorityInfo(priority: PuzzlePriority | undefined) {
  return (
    PUZZLE_PRIORITIES.find((p) => p.value === priority) ??
    PUZZLE_PRIORITIES.find((p) => p.value === DEFAULT_PRIORITY)!
  );
}

export default function PriorityCell({ row }: { row: PuzzleRow }) {
  const { t } = useTranslation();
  const updatePuzzle = useStore((store) => store.puzzlesSlice.updatePuzzle);
  const showAlert = useStore((store) => store.alertSlice.showAlert);

  const current = priorityInfo(row.original.priority);

  return (
    <Dropdown
      onSelect={(key: string | null) => {
        if (key === null || Number(key) === current.value) {
          return;
        }
        updatePuzzle(row.original.id, {
          priority: Number(key) as PuzzlePriority,
        }).catch((e: Error) => showAlert(AlertWindowType.DANGER, e.message));
      }}
    >
      <Dropdown.Toggle
        as="button"
        className="cb-filter-dd-toggle p-0"
        id={`priority-dropdown-${row.id}`}
        title={t("priority-choose")}
      >
        <Badge
          bg=""
          style={{ backgroundColor: current.color, color: current.textColor }}
        >
          {t(current.labelKey)}
        </Badge>
      </Dropdown.Toggle>
      <Dropdown.Menu>
        {PUZZLE_PRIORITIES.map((p) => (
          <Dropdown.Item
            eventKey={String(p.value)}
            key={p.value}
            active={p.value === current.value}
          >
            <span
              className="d-inline-block rounded-circle me-2"
              style={{ width: 10, height: 10, backgroundColor: p.color }}
            />
            {t(p.labelKey)}
          </Dropdown.Item>
        ))}
      </Dropdown.Menu>
    </Dropdown>
  );
}
