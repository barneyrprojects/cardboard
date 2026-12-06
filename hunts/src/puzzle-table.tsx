import React from "react";
import { useTranslation } from "react-i18next";
import { Table as BootstrapTable } from "react-bootstrap";
import { matchSorter } from "match-sorter";
import { filterRowsBySolveState } from "./solveStateFilter";
import type {
  SOLVE_STATE_FILTER_OPTIONS,
  VoiceRoomFilter,
} from "./filterSlice";

import AnswerCell from "./AnswerCell";
import CreationCell from "./CreationCell";
import NameCell from "./NameCell";
import NotesCell from "./NotesCell";
import StatusCell from "./StatusCell";
import TagCell from "./TagCell";
import UsersCell from "./UsersCell";
import VoiceRoomCell from "./VoiceRoomCell";
import ViewersCell from "./ViewersCell";
import PriorityCell, { priorityInfo } from "./PriorityCell";
import { DEFAULT_PRIORITY } from "./constants";
import { LinkCell } from "./LinkCell";

import { useStore } from "./store";
import type { Puzzle, PuzzleRow, PuzzleTableData, PuzzleTag } from "./types";

function buildPuzzleTree(data: PuzzleTableData[]): {
  rows: PuzzleRow[];
  flatRows: PuzzleRow[];
} {
  const flatRows: PuzzleRow[] = [];

  const _dfsBuild = (
    items: PuzzleTableData[],
    depth: number,
    parentId?: string
  ): PuzzleRow[] =>
    items.map((item) => {
      const id = parentId ? `${parentId}.${item.id}` : item.id.toString();
      const row: PuzzleRow = {
        id,
        parentId,
        depth,
        original: item,
        subRows: [],
      };
      flatRows.push(row);
      if (item.subRows.length > 0) {
        row.subRows = _dfsBuild(item.subRows, depth + 1, id);
      }
      return row;
    });

  return {
    rows: _dfsBuild(data, 0),
    flatRows,
  };
}

function flattenRows(rows: PuzzleRow[], out: PuzzleRow[] = []): PuzzleRow[] {
  for (const row of rows) {
    out.push(row);
    if (row.subRows.length > 0) {
      flattenRows(row.subRows, out);
    }
  }
  return out;
}

function filterPuzzleRows(
  rows: PuzzleRow[],
  solveState: SOLVE_STATE_FILTER_OPTIONS,
  filterTags: PuzzleTag[],
  globalFilter: string,
  voiceRoomFilter: VoiceRoomFilter
): PuzzleRow[] {
  let filteredRows = filterRowsBySolveState(rows, solveState);

  if (filterTags.length > 0 || globalFilter || voiceRoomFilter !== "all") {
    let candidateFlatRows = flattenRows(filteredRows);

    if (filterTags.length > 0) {
      candidateFlatRows = candidateFlatRows.filter((row) =>
        filterTags.every((tag) =>
          row.original.tags.some((t) => t.id === tag.id)
        )
      );
    }

    if (voiceRoomFilter !== "all") {
      const wanted = voiceRoomFilter === "none" ? null : voiceRoomFilter;
      candidateFlatRows = candidateFlatRows.filter(
        (row) => (row.original.voice_room ?? null) === wanted
      );
    }

    if (globalFilter) {
      const words = globalFilter.split(" ");
      const keys = [
        (row: PuzzleRow) => row.original.name,
        (row: PuzzleRow) => row.original.tags.map(({ name }) => name).join(" "),
        (row: PuzzleRow) => row.original.status,
        (row: PuzzleRow) =>
          row.original.guesses.map(({ text }) => text).join(" "),
      ];
      candidateFlatRows = words.reduceRight(
        (results, word) => matchSorter(results, word, { keys }),
        candidateFlatRows
      );
    }

    const matchedIds = new Set(candidateFlatRows.map((row) => row.id));
    const _filter = (rowList: PuzzleRow[]): PuzzleRow[] => {
      const result: PuzzleRow[] = [];
      for (const row of rowList) {
        const matchedSubRows = _filter(row.subRows);
        if (matchedIds.has(row.id)) {
          result.push({ ...row, subRows: matchedSubRows });
        } else {
          result.push(...matchedSubRows);
        }
      }
      return result;
    };
    filteredRows = _filter(filteredRows);
  }

  return filteredRows;
}

function expandPuzzleRows(
  rows: PuzzleRow[],
  collapsedPuzzles: Record<string, boolean>
): PuzzleRow[] {
  const expanded: PuzzleRow[] = [];
  const walk = (rowList: PuzzleRow[]) => {
    for (const row of rowList) {
      expanded.push(row);
      if (row.subRows.length > 0 && !collapsedPuzzles[row.id]) {
        walk(row.subRows);
      }
    }
  };
  walk(rows);
  return expanded;
}

function rowClassName(row: PuzzleRow) {
  switch (row.original.status) {
    case "SOLVED":
      return "table-success";
    case "STUCK":
      return "table-danger";
    case "EXTRACTION":
      return "table-danger";
    case "PENDING":
      return "table-warning";
    default:
      return "";
  }
}

const MetaColorbarRow = React.memo(
  ({ color, colSpan }: { color: string; colSpan: number }) => (
    <tr>
      <td
        className="table-top-colorbar"
        colSpan={colSpan}
        style={{
          background: `linear-gradient(90deg, ${color}, transparent)`,
        }}
      ></td>
    </tr>
  )
);

// Left-edge accent on the priority cell; Medium (the default) gets none.
function priorityAccent(priority: Puzzle["priority"]) {
  const info = priorityInfo(priority);
  return info.value === DEFAULT_PRIORITY ? "transparent" : info.color;
}

// Same small triangle as the dropdown toggles (see .cb-sort-caret).
const SortCaret = ({ up }: { up: boolean }) => (
  <span
    className={`cb-sort-caret${up ? " cb-sort-caret-up" : ""}`}
    aria-hidden="true"
  />
);

const PuzzleTableRowCells = React.memo(
  ({ row, color }: { row: PuzzleRow; color: string; language: string }) => (
    <>
      <td
        className="table-side-colorbar"
        style={{
          backgroundColor: color,
        }}
      ></td>
      <td>
        <NameCell row={row} value={row.original.name} />
      </td>
      <td
        className="cb-priority-cell"
        style={{ borderLeftColor: priorityAccent(row.original.priority) }}
      >
        <PriorityCell row={row} />
      </td>
      <td>
        <TagCell row={row} />
      </td>
      <td>
        <NotesCell row={row} value={row.original.notes} />
      </td>
      <td>
        <UsersCell row={row} />
      </td>
      <td className="text-nowrap">
        <ViewersCell row={row} />
      </td>
      <td>
        <VoiceRoomCell row={row} />
      </td>
      <td>
        <AnswerCell row={row} />
      </td>
      <td>
        <StatusCell row={row} value={row.original.status} />
      </td>
      <td>
        <LinkCell row={row} />
      </td>
      <td>
        <CreationCell value={row.original.created_on} />
      </td>
    </>
  )
);

const PuzzleTableRow = React.memo(
  ({
    row,
    isHidden,
    color,
    language,
  }: {
    row: PuzzleRow;
    isHidden: boolean;
    color: string;
    language: string;
  }) => (
    <tr hidden={isHidden} className={rowClassName(row)}>
      <PuzzleTableRowCells row={row} color={color} language={language} />
    </tr>
  )
);

const ROUND_COLORS = [
  "crimson",
  "dodgerblue",
  "forestgreen",
  "darkorchid",
  "darkorange",
  "goldenrod",
  "coral",
  "darkslategray",
  "powderblue",
  "aquamarine",
  "palevioletred",
  "indigo",
  "olive",
  "violet",
];

// Neutral side-rail color for unassigned puzzles: the round palette is
// reserved for meta groups. Defined as a CSS var so it flips with dark mode.
const UNASSIGNED_RAIL_COLOR = "var(--cb-unassigned-rail)";

// Top-level row id that a row belongs to (rows are keyed "<id>.<id>...").
const topLevelId = (row: PuzzleRow) => parseInt(row.id.split(".")[0], 10);

export const PuzzleTable = React.memo(
  ({
    data,
    filterSolved,
    filterTags,
  }: {
    data: PuzzleTableData[];
    filterSolved: number;
    filterTags: PuzzleTag[];
  }) => {
    const { t, i18n } = useTranslation();
    const filter = useStore((state) => state.filterSlice.filterValue);
    const voiceRoomFilter = useStore(
      (state) => state.filterSlice.voiceRoomFilter
    );
    const hasVoiceRooms = useStore(
      (state) => state.huntSlice.hunt.voice_rooms.length > 0
    );
    const priorityDescending = useStore(
      (state) => state.filterSlice.priorityDescending
    );
    const togglePrioritySort = useStore(
      (state) => state.filterSlice.togglePrioritySort
    );
    const sortBy = useStore((state) => state.filterSlice.sortBy);
    const toggleViewersSort = useStore(
      (state) => state.filterSlice.toggleViewersSort
    );
    const collapsedPuzzles = useStore((state) =>
      state.collapsedPuzzlesSlice.getCollapsedPuzzles(
        CURRENT_HUNT_ID.toString()
      )
    );

    const tree = React.useMemo(() => buildPuzzleTree(data), [data]);

    const filteredRows = React.useMemo(
      () =>
        filterPuzzleRows(
          tree.rows,
          filterSolved as SOLVE_STATE_FILTER_OPTIONS,
          filterTags,
          filter,
          voiceRoomFilter
        ),
      [tree.rows, filterSolved, filterTags, filter, voiceRoomFilter]
    );

    const visibleRows = React.useMemo(
      () => expandPuzzleRows(filteredRows, collapsedPuzzles),
      [filteredRows, collapsedPuzzles]
    );

    const visibleRowIds = new Set(visibleRows.map((row) => row.id));

    // A "group" is a top-level meta (plus its feeder rows) or the single
    // unassigned block. Metas are keyed by their id, unassigned rows by 0.
    const metaGroupIds = React.useMemo(
      () =>
        new Set(
          tree.rows.filter((row) => row.original.is_meta).map(topLevelId)
        ),
      [tree.rows]
    );
    const groupOf = (row: PuzzleRow) => {
      const id = topLevelId(row);
      return metaGroupIds.has(id) ? id : 0;
    };
    const visibleGroupIds = new Set(visibleRows.map(groupOf));

    const headerColSpan = 12;
    const language = i18n.resolvedLanguage || "en";
    const rowsList: React.ReactNode[] = [];
    let seenVisibleGroup = false;

    tree.flatRows.forEach((row, i) => {
      const groupId = groupOf(row);
      const isMetaGroup = groupId !== 0;
      const color = isMetaGroup
        ? ROUND_COLORS[groupId % ROUND_COLORS.length]
        : UNASSIGNED_RAIL_COLOR;

      if (i == 0 || groupId != groupOf(tree.flatRows[i - 1])) {
        const groupVisible = visibleGroupIds.has(groupId);
        // Separate groups with a spacer, except before the first visible one.
        // Unassigned puzzles get no colorbar: they are one continuous block.
        if (i > 0 && groupVisible && seenVisibleGroup) {
          rowsList.push(
            <tr key={`group-spacer-${row.id}`} className="table-group-spacer" />
          );
        }
        if (isMetaGroup && groupVisible) {
          rowsList.push(
            <MetaColorbarRow
              key={`group-colorbar-${groupId}`}
              color={color}
              colSpan={headerColSpan}
            />
          );
        }
        if (groupVisible) {
          seenVisibleGroup = true;
        }
      }

      rowsList.push(
        <PuzzleTableRow
          key={row.id}
          row={row}
          isHidden={!visibleRowIds.has(row.id)}
          color={color}
          language={language}
        />
      );
    });

    return (
      <BootstrapTable size="sm">
        <thead>
          <tr>
            <th className="table-side-colorbar"></th>
            <th className="col-2">{t("table-puzzle-name")}</th>
            <th
              className="cb-sortable-header cb-priority-col text-nowrap"
              role="button"
              title={t("priority-sort-toggle")}
              aria-sort={
                sortBy !== "priority"
                  ? "none"
                  : priorityDescending
                  ? "descending"
                  : "ascending"
              }
              onClick={togglePrioritySort}
            >
              {t("table-puzzle-priority")}
              {sortBy === "priority" ? (
                <SortCaret up={!priorityDescending} />
              ) : null}
            </th>
            <th className="col-2">{t("table-puzzle-tags")}</th>
            <th className="col-2">{t("table-puzzle-notes")}</th>
            <th></th>
            <th
              className="cb-sortable-header cb-viewers-header text-nowrap"
              role="button"
              title={t("viewers-column")}
              aria-label={t("viewers-sort-toggle")}
              aria-sort={sortBy === "viewers" ? "descending" : "none"}
              onClick={toggleViewersSort}
            >
              {sortBy === "viewers" ? <SortCaret up={false} /> : null}
            </th>
            <th>{hasVoiceRooms ? t("table-puzzle-voice") : ""}</th>
            <th className="col-2">{t("table-puzzle-answer")}</th>
            <th className="col-1">{t("table-puzzle-status")}</th>
            <th className="col-1">{t("table-puzzle-links")}</th>
            <th className="col-1">{t("table-puzzle-created")}</th>
          </tr>
        </thead>
        <tbody>{rowsList}</tbody>
      </BootstrapTable>
    );
  }
);
