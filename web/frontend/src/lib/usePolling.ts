import { useCallback, useEffect, useRef, useState } from "react";

export interface Polled<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  updatedAt: number | null;
  refresh: () => void;
}

export function usePolling<T>(key: string, fetcher: () => Promise<T>, intervalMs: number): Polled<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [updatedAt, setUpdatedAt] = useState<number | null>(null);

  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;
  const generation = useRef(0);
  const mounted = useRef(true);

  const load = useCallback(async (showLoading: boolean) => {
    const gen = ++generation.current;
    if (showLoading) setLoading(true);
    try {
      const result = await fetcherRef.current();
      if (mounted.current && gen === generation.current) {
        setData(result);
        setError(null);
        setLoading(false);
        setUpdatedAt(Date.now());
      }
    } catch (err) {
      if (mounted.current && gen === generation.current) {
        setError(err instanceof Error ? err.message : "Gagal memuat data");
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    setError(null);
    void load(true);

    const timer = window.setInterval(() => {
      if (!document.hidden) void load(false);
    }, intervalMs);

    const onVisible = () => {
      if (!document.hidden) void load(false);
    };
    document.addEventListener("visibilitychange", onVisible);

    return () => {
      mounted.current = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [key, intervalMs, load]);

  return { data, error, loading, updatedAt, refresh: () => void load(false) };
}
