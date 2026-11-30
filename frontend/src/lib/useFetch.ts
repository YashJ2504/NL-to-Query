"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError, isAbortError } from "./api";

export interface FetchState<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => void;
}

/** Fetch once on mount and whenever `reloadKey` changes or `reload()` is called. */
export function useFetch<T>(
  fetcher: (signal: AbortSignal) => Promise<T>,
  reloadKey: number = 0,
): FetchState<T> {
  const [nonce, setNonce] = useState(0);
  const [state, setState] = useState<{ data: T | null; error: string | null; loading: boolean }>({
    data: null,
    error: null,
    loading: true,
  });

  useEffect(() => {
    const controller = new AbortController();
    setState((s) => ({ ...s, loading: true, error: null }));
    fetcher(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setState({ data, error: null, loading: false });
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted || isAbortError(err)) return;
        // The page-level banner explains how to start the backend; keep panel errors short.
        const message =
          err instanceof ApiError && err.kind === "unreachable"
            ? "The backend is unreachable."
            : err instanceof Error
              ? err.message
              : "Request failed.";
        setState({ data: null, error: message, loading: false });
      });
    return () => controller.abort();
  }, [fetcher, reloadKey, nonce]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return { ...state, reload };
}
