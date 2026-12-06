import React from "react";
import Cookies from "js-cookie";
import Button from "react-bootstrap/Button";
import OverlayTrigger from "react-bootstrap/OverlayTrigger";
import Tooltip from "react-bootstrap/Tooltip";
import Badge from "react-bootstrap/Badge";
import Dropdown from "react-bootstrap/Dropdown";
import { useTranslation } from "react-i18next";
import { DarkModeToggle } from "./DarkModeToggle";
import { ChatVersionSelector } from "./chatSelector";
import { LanguageSelector } from "./LanguageSelector";
import GlobalFilter from "./GlobalFilter";
import { SolvedStateFilter } from "./solveStateFilter";
import { VoiceRoomFilterDropdown } from "./VoiceRoomCell";
import { IconPlus, IconTool, IconUser } from "@tabler/icons";
import { AnnouncementsBell } from "./Announcements";
import api from "./api";
import { useStore } from "./store";
import type { HuntId } from "./types";

const GoogleDriveIcon = () => (
  <svg
    xmlns="http://www.w3.org/2000/svg"
    width="24"
    height="24"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    className="icon icon-tabler icons-tabler-outline icon-tabler-brand-google-drive"
  >
    <path stroke="none" d="M0 0h24v24H0z" fill="none" />
    <path d="M12 10l-6 10l-3 -5l6 -10l3 5" />
    <path d="M9 15h12l-3 5h-12" />
    <path d="M15 15l-6 -10h6l6 10l-6 0" />
  </svg>
);

const ChartBarIcon = () => (
  <svg
    xmlns="http://www.w3.org/2000/svg"
    width="24"
    height="24"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    className="icon icon-tabler icons-tabler-outline icon-tabler-chart-bar"
  >
    <path stroke="none" d="M0 0h24v24H0z" fill="none" />
    <path d="M3 13a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v6a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1l0 -6" />
    <path d="M15 9a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v10a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1l0 -10" />
    <path d="M9 5a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v14a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1l0 -14" />
    <path d="M4 20h14" />
  </svg>
);

interface AnswerQueueState {
  enabled: boolean;
  pending: number;
  url: string;
}

const QUEUE_POLL_MS = 15 * 1000;

// Whether the hunt's answer queue is on, and how many answers wait in it.
function useAnswerQueue(huntId: HuntId | null | undefined) {
  const [queue, setQueue] = React.useState<AnswerQueueState | null>(null);
  React.useEffect(() => {
    if (!huntId) return;
    let cancelled = false;
    const load = () =>
      api
        .getAnswerQueue(huntId)
        .then((data: AnswerQueueState) => !cancelled && setQueue(data))
        .catch(() => {
          // Leave the menu as it was; the next poll tries again.
        });
    load();
    const timer = window.setInterval(load, QUEUE_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [huntId]);
  return queue;
}

// The signed-in account: name, person icon and a caret, opening what used to
// be the side drawer (settings, links, preferences, logout).
function AccountMenu() {
  const { t } = useTranslation();
  const hunt = useStore((state) => state.huntSlice.hunt);
  const name = window.LOGGED_IN_NAME || window.LOGGED_IN_USER;
  const queue = useAnswerQueue(hunt.id);
  const waiting = queue?.enabled ? queue.pending : 0;

  return (
    <Dropdown align="end" autoClose="outside">
      <Dropdown.Toggle
        as="button"
        className="btn btn-sm d-inline-flex align-items-center gap-1 cb-account-toggle"
        id="account-menu"
        title={t("logged-in-as", { user: window.LOGGED_IN_USER })}
      >
        <IconUser size={20} />
        <span className="cb-account-name text-truncate">{name}</span>
        {waiting > 0 ? (
          <Badge
            pill
            bg="danger"
            className="cb-account-badge"
            title={t("answer-queue-waiting", { count: waiting })}
          >
            {waiting}
          </Badge>
        ) : null}
      </Dropdown.Toggle>
      <Dropdown.Menu className="cb-account-menu">
        <Dropdown.ItemText className="small text-body-secondary">
          {t("logged-in-as", { user: window.LOGGED_IN_USER })}
        </Dropdown.ItemText>
        <Dropdown.Divider />
        {hunt.is_admin && hunt.slug ? (
          <Dropdown.Item href={`/hunts/${hunt.slug}/edit`}>
            {t("hunt-settings")}
          </Dropdown.Item>
        ) : null}
        {queue?.enabled ? (
          <Dropdown.Item
            href={queue.url}
            className="d-flex align-items-center justify-content-between gap-2"
          >
            {t("answer-queue")}
            {waiting > 0 ? (
              <Badge
                pill
                bg="danger"
                title={t("answer-queue-waiting", { count: waiting })}
              >
                {waiting}
              </Badge>
            ) : null}
          </Dropdown.Item>
        ) : null}
        <Dropdown.Item href="/hunts">{t("back-to-index")}</Dropdown.Item>
        <Dropdown.Item href="/tools">{t("tools-and-references")}</Dropdown.Item>
        <Dropdown.Divider />
        <div className="cb-account-section">
          <div className="cb-account-section-title">{t("language")}</div>
          <LanguageSelector />
        </div>
        <div className="cb-account-section">
          <div className="cb-account-section-title">{t("chat-settings")}</div>
          <ChatVersionSelector />
        </div>
        <div className="cb-account-section">
          <div className="cb-account-section-title">{t("appearance")}</div>
          <DarkModeToggle />
        </div>
        <Dropdown.Divider />
        <form method="post" action="/accounts/logout/" className="m-0">
          <input
            type="hidden"
            name="csrfmiddlewaretoken"
            value={Cookies.get("csrftoken") ?? ""}
          />
          <button type="submit" className="dropdown-item">
            {t("logout")}
          </button>
        </form>
      </Dropdown.Menu>
    </Dropdown>
  );
}

// The fixed header shared by the hunt dashboard and puzzle pages. The table
// filters only make sense on the dashboard, so the puzzle page leaves them out.
export const SiteHeader = ({
  huntId,
  variant = "dashboard",
}: {
  huntId?: HuntId;
  variant?: "dashboard" | "puzzle";
}) => {
  const [headerHeight, setHeaderHeight] = React.useState(44);
  const navRef = React.useRef<HTMLElement>(null);
  const hunt = useStore((state) => state.huntSlice.hunt);
  const modal = useStore((state) => state.modalSlice);
  const { t } = useTranslation();

  React.useLayoutEffect(() => {
    const nav = navRef.current;
    if (!nav) return;
    const updateHeight = () => {
      setHeaderHeight(nav.offsetHeight);
      // The puzzle page sizes itself to the space below the header.
      document.documentElement.style.setProperty(
        "--cb-header-height",
        `${nav.offsetHeight}px`
      );
    };
    updateHeight();
    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver(updateHeight);
      observer.observe(nav);
      return () => observer.disconnect();
    }
    window.addEventListener("resize", updateHeight);
    return () => window.removeEventListener("resize", updateHeight);
  }, []);

  const huntPath = hunt.slug ? `/hunts/${hunt.slug}` : null;

  const driveRedirect =
    hunt.has_drive && huntPath ? (
      <OverlayTrigger
        placement="bottom"
        overlay={
          <Tooltip id="tooltip-gdrive">{t("google-drive-folder")}</Tooltip>
        }
      >
        <a
          className="btn btn-sm"
          href={`${huntPath}/drive`}
          aria-label={t("google-drive-folder")}
        >
          <GoogleDriveIcon />
        </a>
      </OverlayTrigger>
    ) : null;

  return (
    <>
      <nav
        ref={navRef}
        className="navbar navbar-expand-lg navbar-themed fixed-top py-1 border-bottom cb-masthead"
      >
        <div className="cb-shell d-flex align-items-center flex-wrap gap-2">
          <div
            className="d-flex align-items-center text-nowrap"
            style={{ marginRight: "3rem" }}
          >
            <a href="/" className="me-2 d-flex align-items-center">
              <img width="48" src={`/static/${window.FAVICON}`} alt="" />
            </a>
            <a className="navbar-brand py-0 me-0" href="/">
              {window.APP_SHORT_TITLE}
            </a>
            {hunt.name && (
              <a
                className="cb-header-hunt text-body-secondary ms-3"
                href={huntPath ? `${huntPath}/` : "#"}
                title={t("puzzle-back-to-hunt")}
              >
                {hunt.name}
              </a>
            )}
          </div>

          <div className="d-flex align-items-center justify-content-between flex-grow-1 flex-wrap gap-2">
            {variant === "dashboard" ? (
              <div className="d-flex align-items-center gap-2 flex-wrap">
                <GlobalFilter />
                <div className="d-flex align-items-center text-nowrap">
                  <SolvedStateFilter />
                </div>
                <div className="d-flex align-items-center text-nowrap">
                  <VoiceRoomFilterDropdown />
                </div>
              </div>
            ) : null}

            <div className="d-flex align-items-center flex-nowrap ms-auto">
              <Button
                variant="primary"
                size="sm"
                className="d-inline-flex align-items-center gap-1 text-nowrap btn-add-puzzle"
                style={{ marginRight: "2.5rem" }}
                onClick={() =>
                  modal.showModal({
                    type: "ADD_PUZZLE",
                    props: {
                      huntId: huntId ?? hunt.id ?? CURRENT_HUNT_ID,
                    },
                  })
                }
              >
                <IconPlus size={16} />
                {t("add-puzzle")}
              </Button>

              <div className="d-flex fw-bold text-center align-items-center flex-nowrap">
                {huntPath ? (
                  <div className="text-nowrap">
                    <OverlayTrigger
                      placement="bottom"
                      overlay={
                        <Tooltip id="tooltip-stats">{t("stats")}</Tooltip>
                      }
                    >
                      <a
                        className="btn btn-sm"
                        href={`${huntPath}/stats`}
                        aria-label={t("stats")}
                      >
                        <ChartBarIcon />
                      </a>
                    </OverlayTrigger>
                  </div>
                ) : null}
                <div className="text-nowrap">{driveRedirect}</div>
                <OverlayTrigger
                  placement="bottom"
                  overlay={
                    <Tooltip id="tooltip-tools">
                      {t("tools-and-references")}
                    </Tooltip>
                  }
                >
                  <a
                    className="btn btn-sm"
                    href="/tools"
                    // From a puzzle, open alongside so the sheet stays put.
                    target={variant === "puzzle" ? "_blank" : undefined}
                    rel="noopener noreferrer"
                    aria-label={t("tools-and-references")}
                  >
                    <IconTool size={22} />
                  </a>
                </OverlayTrigger>
                <AnnouncementsBell huntId={hunt.id ?? huntId ?? null} />
                <AccountMenu />
              </div>
            </div>
          </div>
        </div>
      </nav>
      <div style={{ height: `${headerHeight}px`, marginBottom: "5px" }} />
    </>
  );
};
