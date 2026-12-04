import React from "react";
import { Badge, Button, Modal, Offcanvas } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import { IconBell } from "@tabler/icons";

import { unreadAnnouncements } from "./announcementsSlice";
import { Attachment, Embed } from "./puzzle/ChatPane";
import { renderDiscordMarkdown } from "./puzzle/discordMarkdown";
import { useStore } from "./store";
import type { Announcement, HuntId } from "./types";

function AnnouncementItem({ announcement }: { announcement: Announcement }) {
  const { t } = useTranslation();
  return (
    <article className="cb-announcement">
      <header className="cb-announcement-header">
        {announcement.author.avatar_url ? (
          <img
            className="cb-chat-avatar"
            src={announcement.author.avatar_url}
            alt=""
            referrerPolicy="no-referrer"
          />
        ) : null}
        <span className="fw-semibold">{announcement.author.name}</span>
        <span
          className="cb-chat-time"
          title={new Date(announcement.created_at).toLocaleString()}
        >
          {new Date(announcement.created_at).toLocaleString([], {
            weekday: "short",
            hour: "2-digit",
            minute: "2-digit",
          })}
          {announcement.edited_at ? ` (${t("chat-edited")})` : ""}
        </span>
      </header>
      {announcement.content ? (
        <div className="cb-chat-body">
          {renderDiscordMarkdown(announcement.content, {
            mentions: announcement.mentions,
          })}
        </div>
      ) : null}
      {announcement.attachments.map((a, i) => (
        <Attachment key={i} attachment={a} />
      ))}
      {announcement.embeds.map((e, i) => (
        <Embed key={i} embed={e} mentions={announcement.mentions} />
      ))}
    </article>
  );
}

// Header bell: unread count, and a side panel with every announcement.
// Also owns the pop-up for unread ones, so each page needs only this.
export function AnnouncementsBell({ huntId }: { huntId: HuntId | null }) {
  const { t } = useTranslation();
  const { items, lastReadId, loaded, configured, load, markAllRead } = useStore(
    (store) => store.announcementsSlice
  );
  const [panelOpen, setPanelOpen] = React.useState(false);

  React.useEffect(() => {
    if (huntId) {
      load(huntId).catch(() => {
        // No announcements is fine; the bell just stays empty.
      });
    }
  }, [huntId]);

  const unread = unreadAnnouncements(items, lastReadId);

  if (!huntId) {
    return null;
  }

  const openPanel = () => {
    setPanelOpen(true);
    markAllRead(huntId);
  };

  // Closing the pop-up either way counts as having read it.
  const acknowledge = () => markAllRead(huntId);

  return (
    <>
      <button
        type="button"
        className="btn btn-sm position-relative cb-bell"
        onClick={openPanel}
        title={t("announcements")}
        aria-label={
          unread.length
            ? t("announcements-unread", { count: unread.length })
            : t("announcements")
        }
      >
        <IconBell size={22} />
        {unread.length > 0 ? (
          <Badge pill bg="danger" className="cb-bell-badge">
            {unread.length}
          </Badge>
        ) : null}
      </button>

      <Offcanvas
        show={panelOpen}
        onHide={() => setPanelOpen(false)}
        placement="end"
        className="cb-announcements-panel"
      >
        <Offcanvas.Header closeButton>
          <Offcanvas.Title>📣 {t("announcements")}</Offcanvas.Title>
        </Offcanvas.Header>
        <Offcanvas.Body>
          {loaded && items.length === 0 ? (
            <p className="text-body-secondary">
              {configured
                ? t("announcements-none")
                : t("announcements-not-configured")}
            </p>
          ) : (
            items.map((a) => <AnnouncementItem key={a.id} announcement={a} />)
          )}
        </Offcanvas.Body>
      </Offcanvas>

      <Modal
        show={unread.length > 0 && !panelOpen}
        onHide={acknowledge}
        centered
        className="cb-announcement-modal"
      >
        <Modal.Header closeButton>
          <Modal.Title>
            📣{" "}
            {unread.length > 1
              ? t("announcements-new-count", { count: unread.length })
              : t("announcements-new")}
          </Modal.Title>
        </Modal.Header>
        <Modal.Body>
          {unread.map((a) => (
            <AnnouncementItem key={a.id} announcement={a} />
          ))}
        </Modal.Body>
        <Modal.Footer>
          <Button variant="primary" onClick={acknowledge}>
            {t("announcements-got-it")}
          </Button>
        </Modal.Footer>
      </Modal>
    </>
  );
}
