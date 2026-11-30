"use client";

import { useCallback, useEffect, useReducer, useRef } from "react";
import { ApiError, isAbortError, streamQuery } from "./api";
import { initialQueryState, queryReducer, type QueryState } from "./queryReducer";

export interface QueryStream {
  state: QueryState;
  isStreaming: boolean;
  /** Start a new question; aborts any request already in flight. */
  ask: (question: string) => void;
  /** Abort the in-flight request, keeping whatever has arrived so far. */
  stop: () => void;
}

export function useQueryStream(): QueryStream {
  const [state, dispatch] = useReducer(queryReducer, initialQueryState);
  const controllerRef = useRef<AbortController | null>(null);

  const stop = useCallback(() => {
    if (controllerRef.current) {
      controllerRef.current.abort();
      controllerRef.current = null;
    }
    dispatch({ type: "cancel" });
  }, []);

  const ask = useCallback((question: string) => {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    dispatch({ type: "start", question });

    void (async () => {
      let sawTerminal = false;
      try {
        for await (const event of streamQuery(question, controller.signal)) {
          // A newer run replaced this one: drop late events.
          if (controller.signal.aborted) return;
          dispatch({ type: "event", event });
          if (event.event === "done" || event.event === "error") sawTerminal = true;
        }
        if (!sawTerminal && !controller.signal.aborted) {
          dispatch({
            type: "fail",
            error: {
              kind: "protocol",
              message: "The backend closed the stream before the answer finished.",
            },
          });
        }
      } catch (err) {
        if (controller.signal.aborted || isAbortError(err)) return;
        if (err instanceof ApiError) {
          dispatch({ type: "fail", error: { kind: err.kind, message: err.message } });
        } else {
          dispatch({
            type: "fail",
            error: {
              kind: "protocol",
              message: err instanceof Error ? err.message : "Something went wrong.",
            },
          });
        }
      } finally {
        if (controllerRef.current === controller) controllerRef.current = null;
      }
    })();
  }, []);

  // Abort on unmount.
  useEffect(() => () => controllerRef.current?.abort(), []);

  return {
    state,
    isStreaming: state.phase === "connecting" || state.phase === "streaming",
    ask,
    stop,
  };
}
