import React from "react";

import api from "../api";
import type { ChatMessage, PuzzleId } from "../types";

export const MAX_MESSAGE_LENGTH = 2000;
// A message still "Sending…" after this long gets its status checked; if the
// server says it's still pending, it shows "Not sent. Retry".
export const STALE_PENDING_MS = 20 * 1000;
const STALE_CHECK_INTERVAL_MS = 5 * 1000;

// Stable across the optimistic copy (negative id) and the server's copy.
const trackingKey = (m: ChatMessage) => m.nonce || `id:${m.id}`;

// Pending messages from Cardboard that have been pending too long, given when
// each was first seen pending (or last retried). Updates `firstSeen` for new
// ones and forgets ones no longer pending.
export function stalePending(
  messages: ChatMessage[],
  firstSeen: Map<string, number>,
  now: number
): ChatMessage[] {
  const pendingKeys = new Set<string>();
  const stale: ChatMessage[] = [];
  for (const m of messages) {
    if (m.status !== "pending" || m.source !== "cardboard") {
      continue;
    }
    const key = trackingKey(m);
    pendingKeys.add(key);
    const since = firstSeen.get(key);
    if (since === undefined) {
      firstSeen.set(key, now);
    } else if (now - since >= STALE_PENDING_MS) {
      stale.push(m);
    }
  }
  for (const key of Array.from(firstSeen.keys())) {
    if (!pendingKeys.has(key)) {
      firstSeen.delete(key);
    }
  }
  return stale;
}

interface ChatState {
  loaded: boolean;
  error: string | null;
  hasChannel: boolean;
  messages: ChatMessage[];
}

type Action =
  | { type: "loaded"; messages: ChatMessage[]; hasChannel: boolean }
  | { type: "error"; error: string }
  | { type: "upsert"; message: ChatMessage }
  | { type: "fail-local"; nonce: string }
  | { type: "set-status"; id: number; status: ChatMessage["status"] }
  | { type: "remove"; id: number };

const byTime = (a: ChatMessage, b: ChatMessage) =>
  a.created_at === b.created_at
    ? a.id - b.id
    : a.created_at < b.created_at
    ? -1
    : 1;

// Same message: same server id, or the server's copy of our optimistic one.
function findIndex(messages: ChatMessage[], message: ChatMessage) {
  const i = messages.findIndex((m) => m.id === message.id);
  if (i >= 0 || !message.nonce) {
    return i;
  }
  return messages.findIndex((m) => m.id < 0 && m.nonce === message.nonce);
}

function upsert(messages: ChatMessage[], message: ChatMessage) {
  const i = findIndex(messages, message);
  if (i < 0) {
    return [...messages, message].sort(byTime);
  }
  const existing = messages[i];
  // A late "pending" (e.g. the POST response) never undoes "sent"/"failed".
  const merged =
    message.status === "pending" &&
    existing.id === message.id &&
    existing.status !== "pending"
      ? { ...message, status: existing.status }
      : message;
  const next = [...messages];
  next[i] = merged;
  return next.sort(byTime);
}

function reducer(state: ChatState, action: Action): ChatState {
  switch (action.type) {
    case "loaded": {
      // Keep optimistic messages still in flight.
      let messages = [...action.messages].sort(byTime);
      for (const local of state.messages.filter((m) => m.id < 0)) {
        if (findIndex(messages, local) < 0) {
          messages = upsert(messages, local);
        }
      }
      return {
        loaded: true,
        error: null,
        hasChannel: action.hasChannel,
        messages,
      };
    }
    case "error":
      return { ...state, loaded: true, error: action.error };
    case "upsert":
      return { ...state, messages: upsert(state.messages, action.message) };
    case "fail-local":
      return {
        ...state,
        messages: state.messages.map((m) =>
          m.id < 0 && m.nonce === action.nonce ? { ...m, status: "failed" } : m
        ),
      };
    case "set-status":
      return {
        ...state,
        messages: state.messages.map((m) =>
          m.id === action.id ? { ...m, status: action.status } : m
        ),
      };
    case "remove":
      return {
        ...state,
        messages: state.messages.filter((m) => m.id !== action.id),
      };
  }
}

let localId = 0;
const newNonce = () =>
  `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

// The puzzle page's chat: loads history over the API, takes live changes
// from the puzzle websocket (pass handleSocketMessage to usePuzzleSocket),
// and sends with an optimistic copy that the server's answer replaces.
export function useChat(puzzleId: PuzzleId, me: { name: string }) {
  const [state, dispatch] = React.useReducer(reducer, {
    loaded: false,
    error: null,
    hasChannel: false,
    messages: [],
  });

  const reload = React.useCallback(() => {
    api
      .getPuzzleChat(puzzleId)
      .then((data) =>
        dispatch({
          type: "loaded",
          messages: data.messages,
          hasChannel: data.has_channel,
        })
      )
      .catch((e: Error) => dispatch({ type: "error", error: e.message }));
  }, [puzzleId]);

  React.useEffect(reload, [reload]);

  const handleSocketMessage = React.useCallback((data: any) => {
    if (data.type === "chat" && data.message) {
      dispatch({ type: "upsert", message: data.message as ChatMessage });
    }
  }, []);

  const send = React.useCallback(
    (content: string) => {
      const nonce = newNonce();
      dispatch({
        type: "upsert",
        message: {
          id: -++localId,
          nonce,
          source: "cardboard",
          status: "pending",
          discord_message_id: null,
          author: {
            name: me.name,
            avatar_url: "",
            user_id: null,
            is_bot: false,
          },
          content,
          attachments: [],
          embeds: [],
          mentions: {},
          pinned: false,
          created_at: new Date().toISOString(),
          edited_at: null,
          deleted: false,
        },
      });
      api
        .sendPuzzleChat(puzzleId, content, nonce)
        .then((message: ChatMessage) => dispatch({ type: "upsert", message }))
        .catch(() => dispatch({ type: "fail-local", nonce }));
    },
    [puzzleId, me.name]
  );

  // Messages stuck at "Sending…" (a lost task, a stalled worker): after
  // STALE_PENDING_MS ask the server; if it's still pending, offer Retry.
  const firstSeen = React.useRef(new Map<string, number>());
  const messagesRef = React.useRef(state.messages);
  messagesRef.current = state.messages;
  React.useEffect(() => {
    const timer = window.setInterval(() => {
      const stale = stalePending(
        messagesRef.current,
        firstSeen.current,
        Date.now()
      );
      for (const m of stale) {
        // Checked once; a still-pending answer restarts the clock.
        firstSeen.current.delete(trackingKey(m));
        if (m.id < 0) {
          // The send request itself never came back.
          dispatch({ type: "fail-local", nonce: m.nonce });
          continue;
        }
        api
          .getPuzzleChatMessage(puzzleId, m.id)
          .then((latest: ChatMessage) => {
            if (latest.status === "pending") {
              dispatch({ type: "set-status", id: m.id, status: "failed" });
            } else {
              dispatch({ type: "upsert", message: latest });
            }
          })
          .catch(() =>
            dispatch({ type: "set-status", id: m.id, status: "failed" })
          );
      }
    }, STALE_CHECK_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [puzzleId]);

  const retry = React.useCallback(
    (message: ChatMessage) => {
      if (message.id < 0) {
        // Never reached the server: send it afresh.
        dispatch({ type: "remove", id: message.id });
        send(message.content);
        return;
      }
      // Re-queue the same message, so a late original can't double-post.
      dispatch({ type: "set-status", id: message.id, status: "pending" });
      firstSeen.current.set(trackingKey(message), Date.now());
      api
        .retryPuzzleChat(puzzleId, message.id)
        .then((latest: ChatMessage) => {
          // Already sent (409): show it as sent. Pending: wait as usual.
          if (latest.status !== "pending") {
            dispatch({ type: "upsert", message: latest });
          }
        })
        .catch(() =>
          dispatch({ type: "set-status", id: message.id, status: "failed" })
        );
    },
    [send, puzzleId]
  );

  return { ...state, reload, handleSocketMessage, send, retry };
}
