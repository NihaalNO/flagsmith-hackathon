"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";

type Loaded<T> = { key: string; data: T | null; error: string | null };

/**
 * GET `path` on mount and whenever it changes (null: fetch nothing). `data` and `error`
 * always belong to the current path: while a new path loads, both are null.
 * `reload` fetches again; `setData` replaces the data locally (an optimistic update).
 */
export function useData<T>(path: string | null) {
  const [nonce, setNonce] = useState(0);
  const [loaded, setLoaded] = useState<Loaded<T> | null>(null);
  const [local, setLocal] = useState<{ path: string; data: T | null } | null>(null);
  const key = path ? `${path}#${nonce}` : null;

  useEffect(() => {
    if (!path || !key) return;
    let cancelled = false;
    api<T>(path)
      .then((data) => { if (!cancelled) setLoaded({ key, data, error: null }); })
      .catch((e: Error) => { if (!cancelled) setLoaded({ key, data: null, error: e.message }); });
    return () => { cancelled = true; };
  }, [path, key]);

  const current = loaded && path && loaded.key.startsWith(`${path}#`) ? loaded : null;
  const fresh = current?.key === key;
  const data = local && local.path === path ? local.data : current?.data ?? null;

  const reload = useCallback(() => { setLocal(null); setNonce((n) => n + 1); }, []);
  const setData = useCallback((update: T | null | ((prev: T | null) => T | null)) => {
    if (!path) return;
    setLocal((prev) => {
      const base = prev && prev.path === path ? prev.data : current?.data ?? null;
      return { path, data: typeof update === "function" ? (update as (p: T | null) => T | null)(base) : update };
    });
  }, [path, current]);

  return { data, error: current?.error ?? null, loading: Boolean(path) && !fresh, reload, setData };
}
