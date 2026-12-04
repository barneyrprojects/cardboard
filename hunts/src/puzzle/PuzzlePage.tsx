import React from "react";
import { Alert, Badge, Spinner } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import useInterval from "@use-it/interval";

import api from "../api";
import AnswerCell from "../AnswerCell";
import { createDiscordLink } from "../LinkCell";
import { ModalHost } from "../ModalHost";
import { SiteHeader } from "../SiteHeader";
import {
  IconLayoutSidebarLeftCollapse,
  IconLayoutSidebarLeftExpand,
} from "@tabler/icons";
import PriorityCell from "../PriorityCell";
import StatusCell from "../StatusCell";
import TagCell from "../TagCell";
import VoiceRoomCell from "../VoiceRoomCell";
import { useStore } from "../store";
import type { Puzzle, PuzzleRow } from "../types";
import type { PuzzlePageConfig } from "./config";
import { ViewerAvatar } from "../ViewersCell";
import { viewersOf } from "../viewersSlice";
import { ChatPane } from "./ChatPane";
import { SheetPane } from "./SheetPane";
import { useChat } from "./useChat";
import { usePuzzleSocket } from "./usePuzzleSocket";
import { useSplitter } from "./useSplitter";

type Chat = ReturnType<typeof useChat>;

const COLLAPSED_KEY = "cardboard-puzzle-pane-collapsed";

// Whether the side pane (voice, viewers, chat) is folded away; remembered.
function usePaneCollapsed(): [boolean, (collapsed: boolean) => void] {
  const [collapsed, setCollapsedState] = React.useState(() => {
    try {
      return window.localStorage.getItem(COLLAPSED_KEY) === "1";
    } catch {
      return false;
    }
  });
  const setCollapsed = (value: boolean) => {
    setCollapsedState(value);
    try {
      window.localStorage.setItem(COLLAPSED_KEY, value ? "1" : "0");
    } catch {
      // Not remembered in private mode; fine.
    }
  };
  return [collapsed, setCollapsed];
}

// The dashboard cells take a table row; give them a one-puzzle row.
const rowFor = (puzzle: Puzzle): PuzzleRow => ({
  id: `puzzle-page-${puzzle.id}`,
  depth: 0,
  original: puzzle,
  subRows: [],
});

function PaneSection({
  title,
  children,
  className = "",
}: {
  title: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={`cb-pane-section ${className}`}>
      <h2 className="cb-pane-section-title">{title}</h2>
      {children}
    </section>
  );
}

function ViewerList({ puzzle }: { puzzle: Puzzle }) {
  const { t } = useTranslation();
  const viewers = useStore((store) =>
    viewersOf(store.viewersSlice.byPuzzle, puzzle.id)
  );
  const connected = useStore((store) => store.viewersSlice.connected);

  if (!connected) {
    return (
      <span className="text-body-secondary small">
        {t("viewers-connecting")}
      </span>
    );
  }
  if (viewers.length === 0) {
    return (
      <span className="text-body-secondary small">{t("viewers-none")}</span>
    );
  }
  return (
    <ul className="cb-viewer-list">
      {viewers.map((viewer) => (
        <li key={viewer.user_id}>
          <ViewerAvatar viewer={viewer} />
          <span className={viewer.active ? "" : "text-body-secondary"}>
            {viewer.name}
            {viewer.active ? "" : ` · ${t("viewer-idle")}`}
          </span>
        </li>
      ))}
    </ul>
  );
}

function LeftPane({
  puzzle,
  chat,
  onCollapse,
}: {
  puzzle: Puzzle;
  chat: Chat;
  onCollapse: () => void;
}) {
  const { t } = useTranslation();
  const hunt = useStore((store) => store.huntSlice.hunt);
  const chatVersion = useStore((store) => store.chatSlice.version);
  const row = rowFor(puzzle);

  return (
    <div className="cb-puzzle-left">
      <div className="cb-puzzle-left-top">
        <a
          className="cb-back-link text-truncate"
          href={`/hunts/${hunt.slug}/`}
          title={t("puzzle-back-to-hunt")}
        >
          ← {t("puzzle-back-to-hunt")}
        </a>
        <button
          type="button"
          className="btn btn-sm cb-pane-toggle ms-auto"
          onClick={onCollapse}
          title={t("puzzle-pane-collapse")}
          aria-label={t("puzzle-pane-collapse")}
        >
          <IconLayoutSidebarLeftCollapse size={20} />
        </button>
      </div>

      <PaneSection title={t("table-puzzle-voice")}>
        {hunt.voice_rooms.length > 0 ? (
          <VoiceRoomCell row={row} />
        ) : (
          <span className="text-body-secondary small">
            {t("puzzle-no-voice-rooms")}
          </span>
        )}
      </PaneSection>

      <PaneSection title={t("puzzle-viewers")}>
        <ViewerList puzzle={puzzle} />
      </PaneSection>

      <ChatPane
        chat={chat}
        discordLink={createDiscordLink(puzzle, chatVersion) || null}
      />
    </div>
  );
}

function PuzzleHeader({
  puzzle,
  sheetUrl,
}: {
  puzzle: Puzzle;
  sheetUrl: string;
}) {
  const { t } = useTranslation();
  const row = rowFor(puzzle);

  return (
    <header className="cb-puzzle-header">
      <div className="cb-puzzle-header-title">
        <a
          href={puzzle.url}
          target="_blank"
          rel="noopener noreferrer"
          className="cb-puzzle-name text-truncate"
          title={t("puzzle-open-puzzle")}
        >
          {puzzle.name}
        </a>
        {puzzle.is_meta ? (
          <Badge bg="dark" text="white">
            {t("meta")}
          </Badge>
        ) : null}
      </div>
      <div className="cb-puzzle-header-fields">
        <StatusCell row={row} value={puzzle.status} />
        <PriorityCell row={row} />
        <div className="cb-puzzle-header-tags">
          <TagCell row={row} />
        </div>
        <AnswerCell row={row} />
        {sheetUrl ? (
          <a
            className="small text-nowrap ms-auto"
            href={sheetUrl}
            target="_blank"
            rel="noopener noreferrer"
          >
            {t("puzzle-open-sheet-new-tab")} ↗
          </a>
        ) : null}
      </div>
    </header>
  );
}

export const PuzzlePage = ({ config }: { config: PuzzlePageConfig }) => {
  const { t } = useTranslation();
  const huntSet = useStore((store) => store.huntSlice.set);
  const { fetchAllPuzzles } = useStore((store) => store.puzzlesSlice);
  const puzzle = useStore(
    (store) => store.puzzlesSlice.puzzles[config.puzzleId]
  ) as Puzzle | undefined;
  const alert = useStore((store) => store.alertSlice);
  const [loaded, setLoaded] = React.useState(false);

  const containerRef = React.useRef<HTMLDivElement>(null);
  const { leftWidth, dragging, dividerProps } = useSplitter(containerRef);
  const [collapsed, setCollapsed] = usePaneCollapsed();

  React.useEffect(() => {
    api.getHunt(config.huntId).then((response) => {
      huntSet(response);
      fetchAllPuzzles().finally(() => setLoaded(true));
    });
  }, [config.huntId]);

  useInterval(fetchAllPuzzles, 10 * 1000);
  // Presence, chat and voice occupancy for this puzzle, over one websocket.
  const chat = useChat(config.puzzleId, { name: window.LOGGED_IN_NAME });
  const { connected } = usePuzzleSocket(
    config.puzzleId,
    chat.handleSocketMessage
  );
  // After a dropped connection, catch up on chat missed meanwhile.
  const everConnected = React.useRef(false);
  const dropped = React.useRef(false);
  React.useEffect(() => {
    if (connected) {
      if (dropped.current) {
        dropped.current = false;
        chat.reload();
      }
      everConnected.current = true;
    } else if (everConnected.current) {
      dropped.current = true;
    }
  }, [connected]);

  React.useEffect(() => {
    if (puzzle) {
      document.title = `${puzzle.name} · ${window.APP_SHORT_TITLE}`;
    }
  }, [puzzle?.name]);

  React.useEffect(() => {
    if (alert.show) {
      const timer = setTimeout(alert.hideAlert, 8 * 1000);
      return () => clearTimeout(timer);
    }
  }, [alert.id]);

  if (!puzzle) {
    return (
      <>
        <SiteHeader huntId={config.huntId} variant="puzzle" />
        <div className="cb-puzzle-page-status">
          {loaded ? (
            <>
              <p>{t("puzzle-not-found")}</p>
              <a href={`/hunts/${config.huntSlug}/`}>
                {t("puzzle-back-to-hunt")}
              </a>
            </>
          ) : (
            <Spinner animation="border" role="status" />
          )}
        </div>
      </>
    );
  }

  return (
    <>
      <SiteHeader huntId={config.huntId} variant="puzzle" />
      <div
        ref={containerRef}
        className={`cb-puzzle-page${dragging ? " cb-dragging" : ""}`}
      >
        {collapsed ? (
          <div className="cb-puzzle-rail">
            <button
              type="button"
              className="btn btn-sm cb-pane-toggle"
              onClick={() => setCollapsed(false)}
              title={t("puzzle-pane-expand")}
              aria-label={t("puzzle-pane-expand")}
            >
              <IconLayoutSidebarLeftExpand size={20} />
            </button>
            <button
              type="button"
              className="cb-puzzle-rail-label"
              onClick={() => setCollapsed(false)}
              title={t("puzzle-pane-expand")}
            >
              💬 {t("puzzle-chat")}
            </button>
          </div>
        ) : (
          <>
            <div className="cb-puzzle-left-wrap" style={{ width: leftWidth }}>
              <LeftPane
                puzzle={puzzle}
                chat={chat}
                onCollapse={() => setCollapsed(true)}
              />
            </div>
            <div
              className="cb-splitter"
              aria-label={t("puzzle-resize-panes")}
              title={t("puzzle-resize-panes")}
              {...dividerProps}
            />
          </>
        )}
        <div className="cb-puzzle-right">
          <PuzzleHeader puzzle={puzzle} sheetUrl={config.sheetUrl} />
          <Alert
            dismissible
            variant={alert.variant}
            show={alert.show}
            onClose={() => alert.hideAlert()}
            className="m-2"
          >
            {alert.text}
          </Alert>
          <SheetPane
            puzzleName={puzzle.name}
            sheetUrl={config.sheetUrl}
            sheetEmbedUrl={config.sheetEmbedUrl}
            hasSheetNow={puzzle.has_sheet}
            coverForDrag={dragging}
          />
        </div>
        <ModalHost />
      </div>
    </>
  );
};
