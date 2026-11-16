import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { Job } from "./types";

export type ActionKind = "check-arch" | "check-docker" | "check-all" | "backup";

interface UseJob {
  job: Job | null;
  starting: boolean;
  error: string | null;
  start: (kind: ActionKind, confirmed?: boolean) => Promise<void>;
  track: (job: Job) => void;
  clear: () => void;
  running: boolean;
}

export function useJob(onFinished?: (job: Job) => void): UseJob {
  const [job, setJob] = useState<Job | null>(null);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const finishedRef = useRef(onFinished);
  finishedRef.current = onFinished;
  const notifiedFor = useRef<string | null>(null);

  const start = useCallback(async (kind: ActionKind, confirmed = false) => {
    setStarting(true);
    setError(null);
    try {
      const response = await api.startAction(kind, confirmed);
      notifiedFor.current = null;
      setJob(response.job);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Aksi gagal dijalankan");
    } finally {
      setStarting(false);
    }
  }, []);

  useEffect(() => {
    if (!job) return;
    const done = ["success", "failed", "timeout"].includes(job.status);
    if (done) {
      if (notifiedFor.current !== job.id) {
        notifiedFor.current = job.id;
        finishedRef.current?.(job);
      }
      return;
    }
    const timer = window.setInterval(async () => {
      try {
        const latest = await api.job(job.id);
        setJob(latest);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Gagal memantau aksi");
      }
    }, 1500);
    return () => window.clearInterval(timer);
  }, [job]);

  return {
    job,
    starting,
    error,
    start,
    track: (next: Job) => {
      notifiedFor.current = null;
      setError(null);
      setJob(next);
    },
    clear: () => setJob(null),
    running: starting || (job != null && ["queued", "running"].includes(job.status)),
  };
}
