import { formatTime } from "../lib/format";
import type { Job } from "../lib/types";
import { Badge } from "./ui";
import { Icon } from "./Icon";

const STATUS: Record<Job["status"], { tone: "ok" | "warn" | "error" | "muted" | "info"; label: string }> = {
  queued: { tone: "muted", label: "Menunggu" },
  running: { tone: "info", label: "Berjalan" },
  success: { tone: "ok", label: "Selesai" },
  failed: { tone: "error", label: "Gagal" },
  timeout: { tone: "error", label: "Timeout" },
};

export function JobPanel({ job, onDismiss }: { job: Job; onDismiss?: () => void }) {
  const status = STATUS[job.status];
  const running = job.status === "running" || job.status === "queued";

  return (
    <div className="card overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1b1c20] px-5 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={status.tone} dot>
            {status.label}
          </Badge>
          <span className="text-sm font-medium text-zinc-200">{job.label}</span>
          {job.duration_seconds != null && (
            <span className="text-xs text-zinc-500">{job.duration_seconds.toFixed(1)} dtk</span>
          )}
        </div>
        <div className="flex items-center gap-2">
          {job.finished_at && (
            <span className="text-xs text-zinc-500">{formatTime(job.finished_at)} WIB</span>
          )}
          {onDismiss && !running && (
            <button type="button" onClick={onDismiss} className="text-zinc-500 hover:text-zinc-300" aria-label="Tutup">
              <Icon name="close" className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>
      <div className="px-5 py-3">
        <div className="mb-2 flex items-center gap-2 text-[11px] text-zinc-500">
          <Icon name="activity" className="h-3.5 w-3.5" />
          <code className="truncate">{job.command}</code>
        </div>
        {job.error && <p className="mb-2 text-xs text-red-300">{job.error}</p>}
        <pre className="max-h-64 overflow-auto rounded-md border border-[#1f2025] bg-[#0b0c0e] px-3 py-2 font-mono text-[11px] leading-relaxed text-zinc-400">
          {job.output.length ? job.output.join("\n") : running ? "Menjalankan…" : "Tidak ada output."}
        </pre>
        {job.truncated && <p className="mt-2 text-[11px] text-zinc-600">Output dipotong (hanya baris terakhir ditampilkan).</p>}
      </div>
    </div>
  );
}
