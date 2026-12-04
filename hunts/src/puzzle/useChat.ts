import React from "react";

import api from "../api";
import type { ChatMessage, PuzzleId } from "../types";

export const MAX_MESSAGE_LENGTH = 2000;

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

  const retry = React.useCallback(
    (message: ChatMessage) => {
      dispatch({ type: "remove", id: message.id });
      send(message.content);
    },
    [send]
  );

  return { ...state, reload, handleSocketMessage, send, retry };
}
