import React from "react";
import { Alert } from "react-bootstrap";
import PropTypes from "prop-types";
import { useTranslation } from "react-i18next";
import api from "./api";
import { PuzzleTable } from "./puzzle-table";
import { ModalHost } from "./ModalHost";
import useInterval from "@use-it/interval";
import TagPill from "./TagPill";
import { SiteHeader } from "./SiteHeader";
import { makePuzzleComparator } from "./utils";
import { useHuntViewers } from "./useHuntViewers";
import { viewersOf } from "./viewersSlice";

import { useStore, RootState } from "./store";
import type { HuntId, PuzzleId, Puzzle, PuzzleTableData } from "./types";

const makePuzzleTableData = (
  ids: Puzzle[],
  priorityDescending: boolean,
  viewerCount?: (puzzle: Puzzle) => number
): PuzzleTableData[] => {
  const puzzleComparator = makePuzzleComparator(
    priorityDescending,
    viewerCount
  );
  // Make a deep copy of everything first
  const rowsCopy: PuzzleTableData[] = ids.map((id) => ({
    ...id,
    subRows: [],
  }));
  const rowMap: { [id: PuzzleId]: PuzzleTableData } = {};
  rowsCopy.forEach((row) => {
    rowMap[row.id] = row;
  });
  // First give every meta references to all its children
  rowsCopy.forEach((row) => {
    if (row.feeders.length > 0) {
      row.subRows = [];
      row.feeders.forEach((subRowId) => {
        // This check is needed to deal with inconsistent data:
        // if we just deleted a puzzle, it may still appear as a feeder for
        // another puzzle if we haven't done a full refresh of the data yet
        if (subRowId in rowMap) {
          row.subRows.push(rowMap[subRowId]);
        }
      });
    }
  });
  // Once all the meta-child relationships are there, we can sort
  // every list of puzzles: all the subRows lists, and the list of outer puzzles as well.
  rowsCopy.forEach((row) => {
    row.subRows.sort(puzzleComparator);
  });
  const outerRows = rowsCopy.filter((row) => row.metas.length == 0);
  outerRows.sort(puzzleComparator);
  return outerRows;
};

export const HuntViewMain = (props: { huntId: HuntId }) => {
  const hunt = useStore((state) => state.huntSlice);
  const alert = useStore((state) => state.alertSlice);
  const { t } = useTranslation();
  const {
    fetchAllPuzzles,
    puzzles,
    numPuzzlesUnlocked,
    numPuzzlesSolved,
    numMetasUnlocked,
    numMetasSolved,
  } = useStore((state) => state.puzzlesSlice);
  const { tags: filterTags, toggleFilterTag } = useStore(
    (state) => state.filterSlice
  );
  const filterSolved = useStore((state) => state.filterSlice.solveStateFilter);
  const priorityDescending = useStore(
    (state) => state.filterSlice.priorityDescending
  );
  const { hideAlert } = useStore((state) => state.alertSlice);

  const l = useStore((state) => state.puzzlesSlice.lastUpdate);

  useInterval(fetchAllPuzzles, 10 * 1000);

  React.useEffect(() => {
    api.getHunt(props.huntId).then((response) => {
      hunt.set(response);
      fetchAllPuzzles();
    });
  }, [props.huntId]);

  React.useEffect(() => {
    if (alert.show) {
      const timer = setTimeout(hideAlert, 8 * 1000);
      return () => clearTimeout(timer);
    }
  }, [alert.id]);

  // Live viewer counts over the hunt websocket. The 10s puzzle polling above
  // stays as the fallback for everything else.
  useHuntViewers(props.huntId);
  const sortBy = useStore((state) => state.filterSlice.sortBy);
  const viewersByPuzzle = useStore((state) => state.viewersSlice.byPuzzle);

  const tableData = React.useMemo(
    () =>
      makePuzzleTableData(
        Object.values(puzzles),
        priorityDescending,
        sortBy === "viewers"
          ? (puzzle) => viewersOf(viewersByPuzzle, puzzle.id).length
          : undefined
      ),
    // Viewer changes only re-sort when sorting by viewers.
    [
      puzzles,
      priorityDescending,
      sortBy,
      sortBy === "viewers" ? viewersByPuzzle : null,
    ]
  );

  return (
    <>
      <SiteHeader huntId={props.huntId} />
      <div className="cb-shell">
        <Alert
          dismissible
          variant={alert.variant}
          show={alert.show}
          onClose={() => hideAlert()}
        >
          {alert.text}
        </Alert>
        <div className="d-flex ms-3 my-1 gap-4 pb-1 mb-2 fw-bold text-center align-items-center">
          <div>
            <div className="small">{t("metas")}</div>
            <div>
              <span className="text-primary" style={{ fontSize: "1.25rem" }}>
                {numMetasSolved()}
              </span>{" "}
              / <span className="text-secondary">{numMetasUnlocked()}</span>
            </div>
          </div>
          <div>
            <div className="small">{t("puzzles")}</div>
            <div>
              <span className="text-success" style={{ fontSize: "1.25rem" }}>
                {numPuzzlesSolved()}
              </span>{" "}
              / <span className="text-secondary">{numPuzzlesUnlocked()}</span>
            </div>
          </div>
          <div>
            {filterTags.length > 0 ? t("viewing-with-tags") : ""}
            {filterTags.map((tag) => {
              // This use of toggleFilterTag will remove the tag from the list
              return (
                <TagPill
                  name={tag.name}
                  color={tag.color}
                  key={tag.name}
                  onClick={() => toggleFilterTag(tag)}
                />
              );
            })}
          </div>
        </div>

        <PuzzleTable
          data={tableData}
          filterSolved={filterSolved}
          filterTags={filterTags}
        />
        <ModalHost />
      </div>
    </>
  );
};

HuntViewMain.propTypes = {
  huntId: PropTypes.string.isRequired,
};
