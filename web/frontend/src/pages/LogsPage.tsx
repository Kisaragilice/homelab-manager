import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { usePolling } from "../lib/usePolling";
import type { LogsInfo } from "../lib/types";
import { Badge, EmptyState, ErrorState, LastUpdated, PageHeader, SectionCard } from "../components/ui";
import { Icon } from "../components/Icon";

const CATEGORIES = [
  { value: "", label: "Semua kategori" },
  { value: "arch", label: "Arch" },
  { value: "docker", label: "Docker" },
  { value: "backup", label: "Backup" },
  { value: "report", label: "Report" },
  { value: "telegram", label: "Telegram" },
  { value: "system", label: "System" },
];

const LEVELS = [
  { value: "", label: "Semua level" },
  { value: "info", label: "Info" },
  { value: "warn", label: "Warning" },
  { value: "error", label: "Error" },
];

const CATEGORY_TONE: Record<string, "ok" | "warn" | "error" | "info" | "muted"> = {
  arch: "info",
  docker: "ok",
  backup: "warn",
  report: "muted",
  telegram: "info",
  system: "muted",
};

const LIMIT = 100;

export function LogsPage() {
  const [category, setCategory] = useState("");
  const [level, setLevel] = useState("");
  const [search, setSearch] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setAppliedSearch(search.trim());
      setOffset(0);
    }, 400);
    return () => window.clearTimeout(timer);
  }, [search]);

  const key = `${category}|${level}|${appliedSearch}|${offset}`;
  const logs = usePolling<LogsInfo>(
    key,
    () =>
      api.logs({
        category: category || undefined,
        level: level || undefined,
        q: appliedSearch || undefined,
        limit: LIMIT,
        offset,
      }),
    30000,
  );

  const data = logs.data;
  const totalPages = data ? Math.max(1, Math.ceil(data.total / LIMIT)) : 1;
  const page = Math.floor(offset / LIMIT) + 1;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Logs"
        subtitle="Sumber tunggal: logs/manager.log — dashboard tidak membaca file lain"
        actions={
          <div className="flex items-center gap-3">
            <LastUpdated updatedAt={logs.updatedAt} />
            <button type="button" className="btn" onClick={logs.refresh} disabled={logs.loading}>
              <Icon name="refresh" className={`h-3.5 w-3.5 ${logs.loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        }
      />

      <SectionCard
        title="Filter"
        actions={
          <span className="text-[11px] text-zinc-600">
            {data ? `${data.returned} dari ${data.total} baris` : ""}
          </span>
        }
      >
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label className="label" htmlFor="log-category">Kategori</label>
            <select
              id="log-category"
              value={category}
              onChange={(event) => {
                setCategory(event.target.value);
                setOffset(0);
              }}
              className="input"
            >
              {CATEGORIES.map((item) => (
                <option key={item.value} value={item.value}>{item.label}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="log-level">Level</label>
            <select
              id="log-level"
              value={level}
              onChange={(event) => {
                setLevel(event.target.value);
                setOffset(0);
              }}
              className="input"
            >
              {LEVELS.map((item) => (
                <option key={item.value} value={item.value}>{item.label}</option>
              ))}
            </select>
          </div>
          <div className="sm:col-span-2">
            <label className="label" htmlFor="log-search">Pencarian teks</label>
            <div className="relative">
              <Icon name="search" className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-zinc-600" />
              <input
                id="log-search"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="misal: docker, gagal, backup"
                className="input pl-9"
                maxLength={120}
              />
            </div>
          </div>
        </div>
        {data && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {Object.entries(data.counts).map(([name, count]) => (
              <span key={name} className="text-[10px] text-zinc-600">
                {name}: {count}
              </span>
            ))}
          </div>
        )}
      </SectionCard>

      {logs.error && (
        <ErrorState message={data ? `Data mungkin tidak terbaru: ${logs.error}` : logs.error} onRetry={logs.refresh} />
      )}

      <SectionCard
        title="Log"
        description={data ? `${data.source} · snapshot, bukan streaming` : undefined}
        actions={
          data && (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                className="btn px-2 py-1"
                onClick={() => setOffset(Math.max(0, offset - LIMIT))}
                disabled={offset === 0}
                aria-label="Halaman sebelumnya"
              >
                <Icon name="left" className="h-3.5 w-3.5" />
              </button>
              <span className="min-w-16 text-center text-[11px] text-zinc-500">
                {page} / {totalPages}
              </span>
              <button
                type="button"
                className="btn px-2 py-1"
                onClick={() => setOffset(offset + LIMIT)}
                disabled={offset + LIMIT >= data.total}
                aria-label="Halaman berikutnya"
              >
                <Icon name="right" className="h-3.5 w-3.5" />
              </button>
            </div>
          )
        }
      >
        {data && !data.available && <ErrorState message={data.error ?? "Log tidak tersedia"} compact />}
        {data && data.items.length === 0 && data.available && (
          <EmptyState icon="logs" title="Tidak ada log yang cocok" hint="Ubah filter atau kata kunci pencarian." />
        )}
        {data && data.items.length > 0 && (
          <div className="divide-y divide-[#1b1c20]">
            {data.items.map((entry, index) => (
              <div key={`${entry.timestamp}-${index}`} className="flex flex-col gap-1.5 py-2.5 sm:flex-row sm:gap-3">
                <div className="flex shrink-0 items-center gap-2 sm:w-44">
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      entry.level === "error" ? "bg-red-400" : entry.level === "warn" ? "bg-amber-400" : "bg-zinc-600"
                    }`}
                  />
                  <span className="font-mono text-[10px] text-zinc-500">{entry.time}</span>
                  <Badge tone={CATEGORY_TONE[entry.category] ?? "muted"}>{entry.category}</Badge>
                </div>
                <p className="whitespace-pre-wrap break-words font-mono text-[11px] leading-relaxed text-zinc-400">
                  {entry.message}
                </p>
              </div>
            ))}
          </div>
        )}
        {!data && logs.loading && (
          <div className="space-y-2">
            {Array.from({ length: 6 }).map((_, index) => (
              <div key={index} className="skeleton h-6 w-full" />
            ))}
          </div>
        )}
      </SectionCard>
    </div>
  );
}
