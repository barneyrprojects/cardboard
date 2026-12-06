import React from "react";
import { Button, Spinner } from "react-bootstrap";
import { useTranslation } from "react-i18next";

import { avatarColor, initials } from "../ViewersCell";
import type { ChatAttachment, ChatEmbed, ChatMessage } from "../types";
import { renderDiscordMarkdown } from "./discordMarkdown";
import { MAX_MESSAGE_LENGTH, useChat } from "./useChat";

type Chat = ReturnType<typeof useChat>;

// Messages from the same author within this window share one header.
const GROUP_WINDOW_MS = 5 * 60 * 1000;
// Stay pinned to the bottom if the reader is this close to it.
const STICKY_BOTTOM_PX = 80;

const timeOf = (iso: string) =>
  new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

const dateTimeOf = (iso: string) => new Date(iso).toLocaleString();

function hashCode(text: string) {
  let hash = 0;
  for (let i = 0; i < text.length; i++) {
    hash = (hash * 31 + text.charCodeAt(i)) | 0;
  }
  return hash;
}

function MessageAvatar({ message }: { message: ChatMessage }) {
  const [broken, setBroken] = React.useState(false);
  const { name, avatar_url } = message.author;
  if (avatar_url && !broken) {
    return (
      <img
        className="cb-chat-avatar"
        src={avatar_url}
        alt=""
        referrerPolicy="no-referrer"
        onError={() => setBroken(true)}
      />
    );
  }
  return (
    <span
      className="cb-avatar cb-chat-avatar"
      style={{ backgroundColor: avatarColor(hashCode(name)), fontSize: 13 }}
    >
      {initials(name)}
    </span>
  );
}

export function Attachment({ attachment }: { attachment: ChatAttachment }) {
  const isImage =
    attachment.content_type.startsWith("image/") ||
    /\.(png|jpe?g|gif|webp)$/i.test(attachment.filename);
  if (isImage) {
    return (
      <a
        href={attachment.url}
        target="_blank"
        rel="noopener noreferrer"
        className="cb-chat-image-link"
      >
        <img
          className="cb-chat-image"
          src={attachment.url}
          alt={attachment.filename}
          loading="lazy"
          width={attachment.width ?? undefined}
          height={attachment.height ?? undefined}
        />
      </a>
    );
  }
  return (
    <a
      className="cb-chat-file"
      href={attachment.url}
      target="_blank"
      rel="noopener noreferrer"
    >
      📎 {attachment.filename}
    </a>
  );
}

export function Embed({
  embed,
  mentions,
}: {
  embed: ChatEmbed;
  mentions: Record<string, string>;
}) {
  return (
    <div className="cb-chat-embed">
      {embed.title ? (
        <div className="fw-semibold">
          {embed.url ? (
            <a href={embed.url} target="_blank" rel="noopener noreferrer">
              {embed.title}
            </a>
          ) : (
            embed.title
          )}
        </div>
      ) : null}
      {embed.description ? (
        <div>{renderDiscordMarkdown(embed.description, { mentions })}</div>
      ) : null}
      {embed.fields.length > 0 ? (
        <div className="cb-chat-embed-fields">
          {embed.fields.map((field, i) => (
            <div key={i}>
              <div className="fw-semibold small">{field.name}</div>
              <div className="small">
                {renderDiscordMarkdown(field.value, { mentions })}
              </div>
            </div>
          ))}
        </div>
      ) : null}
      {embed.image ? (
        <img
          className="cb-chat-image"
          src={embed.image}
          alt=""
          loading="lazy"
        />
      ) : null}
    </div>
  );
}

function MessageBody({ message }: { message: ChatMessage }) {
  const { t } = useTranslation();
  if (message.deleted) {
    return (
      <div className="cb-chat-body fst-italic text-body-secondary">
        {t("chat-deleted")}
      </div>
    );
  }
  return (
    <>
      {message.content ? (
        <div className="cb-chat-body">
          {renderDiscordMarkdown(message.content, {
            mentions: message.mentions,
          })}
          {message.edited_at ? (
            <span
              className="cb-chat-edited"
              title={dateTimeOf(message.edited_at)}
            >
              {" "}
              ({t("chat-edited")})
            </span>
          ) : null}
        </div>
      ) : null}
      {message.attachments.map((a, i) => (
        <Attachment key={i} attachment={a} />
      ))}
      {message.embeds.map((e, i) => (
        <Embed key={i} embed={e} mentions={message.mentions} />
      ))}
    </>
  );
}

function MessageRow({
  message,
  showHeader,
  onRetry,
}: {
  message: ChatMessage;
  showHeader: boolean;
  onRetry: (message: ChatMessage) => void;
}) {
  const { t } = useTranslation();
  const classes = [
    "cb-chat-message",
    showHeader ? "cb-chat-message-first" : "",
    message.status === "pending" ? "cb-chat-pending" : "",
    message.status === "failed" ? "cb-chat-failed" : "",
  ].join(" ");
  return (
    <div className={classes}>
      <div className="cb-chat-gutter">
        {showHeader ? (
          <MessageAvatar message={message} />
        ) : (
          <span
            className="cb-chat-hover-time"
            title={dateTimeOf(message.created_at)}
          >
            {timeOf(message.created_at)}
          </span>
        )}
      </div>
      <div className="cb-chat-main">
        {showHeader ? (
          <div className="cb-chat-header">
            <span className="cb-chat-author">{message.author.name}</span>
            {message.author.is_bot ? (
              <span className="cb-chat-bot-tag">{t("chat-bot")}</span>
            ) : null}
            <span
              className="cb-chat-time"
              title={dateTimeOf(message.created_at)}
            >
              {timeOf(message.created_at)}
            </span>
            {message.pinned ? <span title={t("chat-pinned")}>📌</span> : null}
          </div>
        ) : null}
        <MessageBody message={message} />
        {message.status === "pending" ? (
          <div className="cb-chat-status">{t("chat-sending")}</div>
        ) : null}
        {message.status === "failed" ? (
          <div className="cb-chat-status text-danger">
            {t("chat-failed")}{" "}
            <button
              type="button"
              className="btn btn-link btn-sm p-0 align-baseline"
              onClick={() => onRetry(message)}
            >
              {t("chat-retry")}
            </button>
          </div>
        ) : null}
      </div>
    </div>
  );
}

function PinnedMessages({ messages }: { messages: ChatMessage[] }) {
  const { t } = useTranslation();
  const [open, setOpen] = React.useState(true);
  if (messages.length === 0) {
    return null;
  }
  return (
    <div className="cb-chat-pins">
      <button
        type="button"
        className="cb-chat-pins-toggle"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
      >
        📌 {t("chat-pinned-count", { count: messages.length })}{" "}
        {open ? "▾" : "▸"}
      </button>
      {open ? (
        <div className="cb-chat-pins-list">
          {messages.map((message) => (
            <div key={message.id} className="cb-chat-pin">
              <span className="fw-semibold">{message.author.name}: </span>
              <MessageBody message={message} />
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function Composer({
  disabled,
  onSend,
}: {
  disabled: boolean;
  onSend: (text: string) => void;
}) {
  const { t } = useTranslation();
  const [text, setText] = React.useState("");
  const trimmed = text.trim();
  const tooLong = trimmed.length > MAX_MESSAGE_LENGTH;

  const submit = () => {
    if (!trimmed || tooLong || disabled) {
      return;
    }
    onSend(trimmed);
    setText("");
  };

  return (
    <form
      className="cb-chat-composer"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <div className="flex-grow-1">
        <textarea
          className="form-control form-control-sm"
          rows={2}
          value={text}
          placeholder={
            disabled ? t("puzzle-chat-no-channel") : t("chat-placeholder")
          }
          disabled={disabled}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            // Enter sends; Shift+Enter (or Enter while composing with an
            // input method) adds a line.
            if (
              e.key === "Enter" &&
              !e.shiftKey &&
              !e.nativeEvent.isComposing
            ) {
              e.preventDefault();
              submit();
            }
          }}
          aria-label={t("chat-input-label")}
        />
        {trimmed.length > MAX_MESSAGE_LENGTH - 200 ? (
          <div
            className={`small ${
              tooLong ? "text-danger" : "text-body-secondary"
            }`}
          >
            {trimmed.length} / {MAX_MESSAGE_LENGTH}
          </div>
        ) : null}
      </div>
      <Button
        type="submit"
        size="sm"
        disabled={disabled || !trimmed || tooLong}
      >
        {t("send")}
      </Button>
    </form>
  );
}

export function ChatPane({
  chat,
  discordLink,
}: {
  chat: Chat;
  discordLink: string | null;
}) {
  const { t } = useTranslation();
  const listRef = React.useRef<HTMLDivElement>(null);
  const atBottomRef = React.useRef(true);
  const [showJump, setShowJump] = React.useState(false);

  const scrollToBottom = () => {
    const el = listRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
    atBottomRef.current = true;
    setShowJump(false);
  };

  const onScroll = () => {
    const el = listRef.current;
    if (!el) {
      return;
    }
    atBottomRef.current =
      el.scrollHeight - el.scrollTop - el.clientHeight < STICKY_BOTTOM_PX;
    if (atBottomRef.current) {
      setShowJump(false);
    }
  };

  // Follow new messages if the reader is at the bottom; otherwise offer a
  // jump button. Images loading later also keep us pinned (onLoad below).
  const lastId = chat.messages[chat.messages.length - 1]?.id;
  React.useLayoutEffect(() => {
    if (atBottomRef.current) {
      scrollToBottom();
    } else {
      setShowJump(true);
    }
  }, [lastId, chat.messages.length, chat.loaded]);

  const pinned = chat.messages.filter((m) => m.pinned && !m.deleted);

  let body: React.ReactNode;
  if (!chat.loaded) {
    body = (
      <div className="text-center p-3">
        <Spinner animation="border" size="sm" />
      </div>
    );
  } else if (chat.error) {
    body = (
      <p className="text-danger small">
        {t("chat-load-failed")}{" "}
        <button
          type="button"
          className="btn btn-link btn-sm p-0 align-baseline"
          onClick={chat.reload}
        >
          {t("chat-retry")}
        </button>
      </p>
    );
  } else if (chat.messages.length === 0) {
    body = (
      <p className="text-body-secondary small mb-0">
        {chat.hasChannel ? t("chat-empty") : t("puzzle-chat-no-channel")}
      </p>
    );
  } else {
    body = chat.messages.map((message, i) => {
      const prev = chat.messages[i - 1];
      const showHeader =
        !prev ||
        prev.author.name !== message.author.name ||
        prev.deleted ||
        new Date(message.created_at).getTime() -
          new Date(prev.created_at).getTime() >
          GROUP_WINDOW_MS;
      return (
        <MessageRow
          key={message.id < 0 ? `local-${message.nonce}` : message.id}
          message={message}
          showHeader={showHeader}
          onRetry={chat.retry}
        />
      );
    });
  }

  return (
    <section className="cb-chat-pane">
      <div className="d-flex align-items-baseline justify-content-between">
        <h2 className="cb-pane-section-title">{t("puzzle-chat")}</h2>
        {discordLink ? (
          <a
            className="small"
            href={discordLink}
            target="_blank"
            rel="noopener noreferrer"
          >
            {t("puzzle-chat-open-discord")} ↗
          </a>
        ) : null}
      </div>
      <PinnedMessages messages={pinned} />
      <div className="cb-chat-scroll-wrap">
        <div
          className="cb-chat-messages"
          ref={listRef}
          onScroll={onScroll}
          onLoadCapture={() => atBottomRef.current && scrollToBottom()}
          aria-live="polite"
        >
          {body}
        </div>
        {showJump ? (
          <button
            type="button"
            className="btn btn-sm btn-primary cb-chat-jump"
            onClick={scrollToBottom}
          >
            {t("chat-new-messages")} ↓
          </button>
        ) : null}
      </div>
      <Composer
        disabled={chat.loaded && !chat.hasChannel}
        onSend={(text) => {
          // Your own message always scrolls into view.
          atBottomRef.current = true;
          chat.send(text);
        }}
      />
    </section>
  );
}
