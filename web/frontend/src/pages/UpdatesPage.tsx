import { useState } from "react";
import { api } from "../lib/api";
import { usePolling } from "../lib/usePolling";
import { useJob } from "../lib/useJob";
import { pushToast } from "../lib/toast";
import { formatDateTime } from "../lib/format";
import type { UpdatesInfo } from "../lib/types";
import { Badge, EmptyState, ErrorState, LastUpdated, LoadingBlock, PageHeader, SectionCard } from "../components/ui";
import { Icon } from "../components/Icon";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { JobPanel } from "../components/JobPanel";

function statusBadge(status: string) {
  if (status === "ok") return <Badge tone="ok" dot>OK</Badge>;
  if (status === "never") return <Badge tone="muted">belum pernah</Badge>;
  if (status === "error") return <Badge tone="error" dot>error</Badge>;
  return <Badge tone="warn" dot>gagal</Badge>;
}

export function UpdatesPage() {
  const updates = usePolling<UpdatesInfo>("updates", api.updates, 60000);
  const [confirmAll, setConfirmAll] = useState(false);
  const job = useJob((finished) => {
    updates.refresh();
    if (finished.status === "success") pushToast("ok", `${finished.label}: selesai.`);
    else pushToast("error", `${finished.label}: ${finished.error ?? finished.status}.`);
  });

  const data = updates.data;
  const running = job.running;

  const run = (kind: "check-arch" | "check-docker") => void job.start(kind);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Updates"
        subtitle="Hasil checker Arch & Docker yang sudah ada — tidak ada upgrade/pull dari dashboard"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <LastUpdated updatedAt={updates.updatedAt} />
            <button type="button" className="btn" onClick={() => run("check-arch")} disabled={running}>
              <Icon name="refresh" className={`h-3.5 w-3.5 ${running ? "opacity-50" : ""}`} />
              Check Arch
            </button>
            <button type="button" className="btn" onClick={() => run("check-docker")} disabled={running}>
              <Icon name="docker" className="h-3.5 w-3.5" />
              Check Docker
            </button>
            <button type="button" className="btn btn-primary" onClick={() => setConfirmAll(true)} disabled={running}>
              <Icon name="play" className="h-3.5 w-3.5" />
              Check All
            </button>
          </div>
        }
      />

      {updates.error && (
        <ErrorState message={data ? `Data mungkin tidak terbaru: ${updates.error}` : updates.error} onRetry={updates.refresh} />
      )}

      {data?.state_error && <ErrorState message={`State file bermasalah: ${data.state_error}`} compact />}

      {job.error && <ErrorState message={job.error} compact />}

      {job.job && <JobPanel job={job.job} onDismiss={job.clear} />}

      {!data && updates.loading && <LoadingBlock rows={6} />}

      {data && (
        <>
          <SectionCard
            title="Arch Linux"
            description={
              data.arch.checked_at
                ? `Terakhir diperiksa ${formatDateTime(data.arch.checked_at)} WIB`
                : "Belum ada hasil pemeriksaan"
            }
            actions={
              <div className="flex items-center gap-2">
                {statusBadge(data.arch.status)}
                <Badge tone="muted">{data.arch.official_count} official</Badge>
                <Badge tone="muted">{data.arch.aur_count} AUR</Badge>
              </div>
            }
          >
            {!data.arch.ok && data.arch.error && (
              <ErrorState message={data.arch.error} compact />
            )}

            <div className="grid gap-4 lg:grid-cols-2">
              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-zinc-500">
                  Official packages ({data.arch.official_count})
                </h3>
                {data.arch.official.length === 0 ? (
                  <EmptyState icon="check" title="Tidak ada update resmi" hint="Sistem Arch sudah up-to-date menurut pemeriksaan terakhir." />
                ) : (
                  <div className="overflow-x-auto rounded-lg border border-[#1f2025]">
                    <table className="w-full text-xs">
                      <thead className="bg-[#0d0e11]">
                        <tr>
                          <th className="table-head px-3 py-2">Paket</th>
                          <th className="table-head px-3 py-2">Versi</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.arch.official.map((item) => (
                          <tr key={item.name} className="table-row">
                            <td className="px-3 py-2 font-medium text-zinc-300">{item.name}</td>
                            <td className="px-3 py-2 font-mono text-[11px] text-zinc-500">
                              {item.old ?? "?"} → <span className="text-emerald-300">{item.new ?? "?"}</span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-zinc-500">
                  AUR packages ({data.arch.aur_count})
                </h3>
                {data.arch.aur.length === 0 ? (
                  <EmptyState icon="check" title="Tidak ada update AUR" />
                ) : (
                  <div className="overflow-x-auto rounded-lg border border-[#1f2025]">
                    <table className="w-full text-xs">
                      <thead className="bg-[#0d0e11]">
                        <tr>
                          <th className="table-head px-3 py-2">Paket</th>
                          <th className="table-head px-3 py-2">Versi</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.arch.aur.map((item) => (
                          <tr key={item.name} className="table-row">
                            <td className="px-3 py-2 font-medium text-zinc-300">{item.name}</td>
                            <td className="px-3 py-2 font-mono text-[11px] text-zinc-500">
                              {item.old ?? "?"} → <span className="text-emerald-300">{item.new ?? "?"}</span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>

            {data.arch.errors.length > 0 && (
              <div className="mt-4 rounded-lg border border-amber-500/20 bg-amber-500/5 px-3 py-2">
                <p className="mb-1 text-[11px] font-medium uppercase tracking-wide text-amber-300/80">Catatan pemeriksaan</p>
                <ul className="space-y-0.5 text-[11px] text-amber-200/70">
                  {data.arch.errors.map((error, index) => (
                    <li key={index}>• {error}</li>
                  ))}
                </ul>
              </div>
            )}
          </SectionCard>

          <SectionCard
            title="Docker images"
            description={
              data.docker.checked_at
                ? `Terakhir diperiksa ${formatDateTime(data.docker.checked_at)} WIB`
                : "Belum ada hasil pemeriksaan"
            }
            actions={
              <div className="flex flex-wrap items-center gap-2">
                {statusBadge(data.docker.status)}
                <Badge tone={data.docker.update_count > 0 ? "warn" : "ok"}>{data.docker.update_count} update</Badge>
                <Badge tone="muted">{data.docker.up_to_date_count} up-to-date</Badge>
                <Badge tone="muted">{data.docker.skipped_count} tak terverifikasi</Badge>
              </div>
            }
          >
            {!data.docker.ok && data.docker.error && <ErrorState message={data.docker.error} compact />}

            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-zinc-500">
              Update tersedia ({data.docker.update_count})
            </h3>
            {data.docker.updates.length === 0 ? (
              <EmptyState icon="check" title="Semua image yang dapat diverifikasi sudah terbaru" />
            ) : (
              <div className="overflow-x-auto rounded-lg border border-[#1f2025]">
                <table className="w-full text-xs">
                  <thead className="bg-[#0d0e11]">
                    <tr>
                      <th className="table-head px-3 py-2">Image</th>
                      <th className="table-head px-3 py-2">Project</th>
                      <th className="table-head px-3 py-2">Tag</th>
                      <th className="table-head px-3 py-2">Container</th>
                      <th className="table-head px-3 py-2">Digest</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.docker.updates.map((item) => (
                      <tr key={`${item.image}-${item.containers ?? ""}`} className="table-row">
                        <td className="px-3 py-2 font-mono text-[11px] text-zinc-200">{item.image}</td>
                        <td className="px-3 py-2 text-zinc-400">{item.project ?? "—"}</td>
                        <td className="px-3 py-2 text-zinc-400">{item.tag ?? "—"}</td>
                        <td className="px-3 py-2 text-zinc-500">{item.containers ?? "—"}</td>
                        <td className="px-3 py-2 font-mono text-[10px] text-zinc-600">
                          {item.local_digest?.slice(7, 19) ?? "—"} → {item.remote_digest?.slice(7, 19) ?? "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <div className="mt-5 grid gap-4 lg:grid-cols-2">
              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-zinc-500">
                  Up-to-date ({data.docker.up_to_date_count})
                </h3>
                {data.docker.up_to_date.length === 0 ? (
                  <p className="text-xs text-zinc-600">Tidak ada data.</p>
                ) : (
                  <div className="flex flex-wrap gap-1.5">
                    {data.docker.up_to_date.map((item) => (
                      <span
                        key={`${item.image}-${item.project ?? ""}`}
                        className="inline-flex items-center gap-1 rounded-md border border-emerald-500/20 bg-emerald-500/5 px-2 py-1 font-mono text-[10px] text-emerald-300/80"
                        title={item.project}
                      >
                        <Icon name="check" className="h-3 w-3" />
                        {item.image}
                      </span>
                    ))}
                  </div>
                )}
              </div>
              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-zinc-500">
                  Tidak dapat diverifikasi ({data.docker.skipped_count})
                </h3>
                {data.docker.skipped.length === 0 ? (
                  <p className="text-xs text-zinc-600">Tidak ada data.</p>
                ) : (
                  <div className="space-y-1.5">
                    {data.docker.skipped.map((item, index) => (
                      <div key={`${item.image}-${index}`} className="rounded-md border border-[#24252a] bg-[#0d0e11] px-2.5 py-1.5">
                        <div className="font-mono text-[10px] text-zinc-400">{item.image}</div>
                        <div className="text-[10px] text-zinc-600">{item.reason ?? "tidak dapat diverifikasi"}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {data.docker.errors.length > 0 && (
              <div className="mt-4 rounded-lg border border-amber-500/20 bg-amber-500/5 px-3 py-2">
                <p className="mb-1 text-[11px] font-medium uppercase tracking-wide text-amber-300/80">Catatan pemeriksaan</p>
                <ul className="space-y-0.5 text-[11px] text-amber-200/70">
                  {data.docker.errors.map((error, index) => (
                    <li key={index}>• {error}</li>
                  ))}
                </ul>
              </div>
            )}
          </SectionCard>
        </>
      )}

      <ConfirmDialog
        open={confirmAll}
        title="Jalankan Check All?"
        description="Menjalankan pemeriksaan Arch lalu Docker secara berurutan. Hanya membaca data dan mengirim notifikasi Telegram — tidak ada upgrade atau pull image."
        confirmLabel="Jalankan"
        busy={job.starting}
        onConfirm={() => {
          setConfirmAll(false);
          void job.start("check-all");
        }}
        onCancel={() => setConfirmAll(false)}
      />
    </div>
  );
}
