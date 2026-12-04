import React from "react";

const MAX_BACKOFF_MS = 30 * 1000;

export function socketUrl(path: string) {
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.host}${path}`;
}

// Close codes the server uses when the user may never connect (see
// realtime/consumers.py): don't keep retrying those.
const PERMANENT_CLOSE_CODES = new Set([4401, 4403, 4404]);

export interface SocketHandlers {
  onMessage: (data: any) => void;
  onOpen?: (send: (data: object) => void) => void;
  onStatus?: (connected: boolean) => void;
}

// A JSON websocket that reconnects with backoff. Returns a send function
// (a no-op while disconnected).
export function useSocket(path: string | null, handlers: SocketHandlers) {
  const handlersRef = React.useRef(handlers);
  handlersRef.current = handlers;
  const socketRef = React.useRef<WebSocket | null>(null);

  React.useEffect(() => {
    if (!path) {
      return;
    }
    let stopped = false;
    let attempt = 0;
    let retryTimer: number | undefined;

    const connect = () => {
      const ws = new WebSocket(socketUrl(path));
      socketRef.current = ws;
      ws.onopen = () => {
        attempt = 0;
        handlersRef.current.onStatus?.(true);
        handlersRef.current.onOpen?.((data) => ws.send(JSON.stringify(data)));
      };
      ws.onmessage = (event) => {
        try {
          handlersRef.current.onMessage(JSON.parse(event.data));
        } catch (e) {
          console.error("Bad websocket message", e);
        }
      };
      ws.onclose = (event) => {
        handlersRef.current.onStatus?.(false);
        if (stopped || PERMANENT_CLOSE_CODES.has(event.code)) {
          return;
        }
        const delay = Math.min(1000 * 2 ** attempt, MAX_BACKOFF_MS);
        attempt += 1;
        retryTimer = window.setTimeout(connect, delay * (0.5 + Math.random()));
      };
    };

    connect();
    return () => {
      stopped = true;
      window.clearTimeout(retryTimer);
      socketRef.current?.close();
      socketRef.current = null;
    };
  }, [path]);

  return React.useCallback((data: object) => {
    const ws = socketRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(data));
    }
  }, []);
}
