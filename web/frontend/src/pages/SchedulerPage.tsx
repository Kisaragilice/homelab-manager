import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { usePolling } from "../lib/usePolling";
import { pushToast } from "../lib/toast";
import { formatCountdown, formatDateTime } from "../lib/format";
import type { SchedulePreview, SchedulerInfo, TimerInfo } from "../lib/types";
import { Badge, EmptyState, ErrorState, LastUpdated, LoadingBlock, PageHeader } from "../components/ui";
import { Icon } from "../components/Icon";
import { ConfirmDialog } from "../components/ConfirmDialog";

const WEEKDAYS = [
  { value: "monday", label: "Senin" },
  { value: "tuesday", label: "Selasa" },
  { value: "wednesday", label: "Rabu" },
  { value: "thursday", label: "Kamis" },
  { value: "friday", label: "Jumat" },
  { value: "saturday", label: "Sabtu" },
  { value: "sunday", label: "Minggu" },
];

function useTick(intervalMs: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), intervalMs);
    return () => window.clearInterval(timer);
  }, [intervalMs]);
  return now;
}

function ScheduleDialog({
  timer,
  open,
  onClose,
  onSaved,
}: {
  timer: TimerInfo | null;
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [frequency, setFrequency] = useState<"daily" | "weekly">("daily");
  const [time, setTime] = useState("06:00");
  const [weekday, setWeekday] = useState("monday");
  const [preview, setPreview] = useState<SchedulePreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !timer) return;
    const parsed = timer.parsed;
    setFrequency(parsed.frequency ?? "daily");
    setTime(parsed.time ?? "06:00");
    setWeekday(parsed.weekday ?? "monday");
    setPreview(null);
    setError(null);
    setBusy(false);
  }, [open, timer]);

  if (!timer) return null;

  const validateAndPreview = async () => {
    setBusy(true);
    setError(null);
    try {
      const result = await api.previewSchedule(timer.key, frequency, time, frequency === "weekly" ? weekday : null);
      setPreview(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Jadwal tidak valid");
      setPreview(null);
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const result = await api.saveSchedule(timer.key, frequency, time, frequency === "weekly" ? weekday : null);
      pushToast("ok", `Jadwal ${timer.label} disimpan: ${result.proposed.summary}.`);
      onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal menyimpan jadwal");
    } finally {
      setBusy(false);
    }
  };

  return (
    <ConfirmDialog
      open={open}
      title={`Ubah jadwal — ${timer.label}`}
      description="Jadwal ditulis sebagai drop-in systemd user timer. Unit dasar tidak diubah dan tidak ada timer duplikat."
      confirmLabel={preview ? "Simpan Jadwal" : "Validasi Jadwal"}
      busy={busy}
      onConfirm={() => void (preview ? save() : validateAndPreview())}
      onCancel={onClose}
    >
      <div className="space-y-3">
        <div className="rounded-lg border border-[#1f2025] bg-[#0d0e11] px-3 py-2 text-[11px]">
          <div className="text-[10px] uppercase tracking-wide text-zinc-600">Jadwal aktif</div>
          <code className="mt-1 block break-all text-zinc-300">{timer.schedule ?? "—"}</code>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <span className="label">Frekuensi</span>
            <select
              className="input"
              value={frequency}
              onChange={(event) => {
                setFrequency(event.target.value as "daily" | "weekly");
                setPreview(null);
              }}
            >
              <option value="daily">Setiap hari</option>
              <option value="weekly">Mingguan</option>
            </select>
          </div>
          <div>
            <span className="label">Waktu (HH:MM)</span>
            <input
              className="input"
              type="time"
              value={time}
              onChange={(event) => {
                setTime(event.target.value);
                setPreview(null);
              }}
            />
          </div>
        </div>

        {frequency === "weekly" && (
          <div>
            <span className="label">Hari</span>
            <select
              className="input"
              value={weekday}
              onChange={(event) => {
                setWeekday(event.target.value);
                setPreview(null);
              }}
            >
              {WEEKDAYS.map((item) => (
                <option key={item.value} value={item.value}>{item.label}</option>
              ))}
            </select>
          </div>
        )}

        {preview && (
          <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 px-3 py-2.5 text-xs text-emerald-200">
            <p className="font-medium">{preview.proposed.summary}</p>
            <code className="mt-1 block break-all text-[11px] text-emerald-200/80">{preview.proposed.calendar}</code>
            <p className="mt-1 text-[11px] text-emerald-200/60">
              Timer akan {preview.proposed.frequency === "daily" ? "berjalan harian" : "berjalan mingguan"} pada zona waktu {preview.proposed.timezone}.
            </p>
          </div>
        )}

        {error && <ErrorState message={error} compact />}

        <p className="text-[11px] leading-relaxed text-zinc-600">
          Tekan “Validasi Jadwal” untuk memeriksa format dan melihat ringkasan sebelum menyimpan. Hanya empat timer
          Homelab Manager yang dapat diubah.
        </p>
      </div>
    </ConfirmDialog>
  );
}

export function SchedulerPage() {
  const scheduler = usePolling<SchedulerInfo>("scheduler", api.scheduler, 60000);
  const tick = useTick(30000);
  const [editTimer, setEditTimer] = useState<TimerInfo | null>(null);
  const [toggleTimer, setToggleTimer] = useState<TimerInfo | null>(null);
  const [toggleBusy, setToggleBusy] = useState(false);
  const data = scheduler.data;

  const confirmToggle = async () => {
    if (!toggleTimer) return;
    setToggleBusy(true);
    try {
      const result = await api.toggleTimer(toggleTimer.key, !toggleTimer.enabled);
      pushToast(
        "ok",
        `${toggleTimer.label} ${result.enabled ? "diaktifkan" : "dinonaktifkan"}${result.active ? " dan berjalan" : ""}.`,
      );
      setToggleTimer(null);
      scheduler.refresh();
    } catch (err) {
      pushToast("error", err instanceof Error ? err.message : "Gagal mengubah status timer");
    } finally {
      setToggleBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Scheduler"
        subtitle="Kelola jadwal dan status systemd user timer Homelab Manager"
        actions={
          <div className="flex items-center gap-3">
            <LastUpdated updatedAt={scheduler.updatedAt} />
            <button type="button" className="btn" onClick={scheduler.refresh} disabled={scheduler.loading}>
              <Icon name="refresh" className={`h-3.5 w-3.5 ${scheduler.loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        }
      />

      <div className="flex items-start gap-3 rounded-lg border border-sky-500/20 bg-sky-500/5 px-4 py-3 text-sm text-sky-200">
        <Icon name="info" className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
        <p className="text-xs leading-relaxed text-sky-200/80">
          Perubahan jadwal memakai drop-in <code>50-dashboard.conf</code> pada systemd user timer yang sudah ada.
          Timer <code>dockge-sync-stacks</code> dan timer lain di luar Homelab Manager tidak pernah disentuh.
          Notifikasi tetap dikirim oleh sistem maintenance.
        </p>
      </div>

      {scheduler.error && (
        <ErrorState message={data ? `Data mungkin tidak terbaru: ${scheduler.error}` : scheduler.error} onRetry={scheduler.refresh} />
      )}

      {!data && scheduler.loading && <LoadingBlock rows={5} />}

      {data && !data.available && (
        <EmptyState icon="scheduler" title="Status timer tidak tersedia" hint="systemctl --user tidak dapat dihubungi dari proses ini." />
      )}

      {data && data.available && (
        <div className="space-y-3">
          {data.timers.map((timer) => {
            const remaining = timer.next_trigger ? timer.next_trigger - Math.floor(tick / 1000) : null;
            return (
              <div key={timer.unit} className="card p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-sm font-semibold text-zinc-100">{timer.label}</h2>
                      <Badge tone={timer.active ? "ok" : "muted"} dot>
                        {timer.active ? "active" : timer.active_state}
                      </Badge>
                      <Badge tone={timer.enabled ? "info" : "muted"}>
                        {timer.enabled ? "enabled" : timer.enabled_state}
                      </Badge>
                      {timer.persistent && <Badge tone="muted">Persistent</Badge>}
                      {timer.has_override && <Badge tone="info">jadwal dashboard</Badge>}
                    </div>
                    <code className="mt-1 block text-[11px] text-zinc-600">{timer.unit}</code>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <button type="button" className="btn" onClick={() => setEditTimer(timer)}>
                      <Icon name="scheduler" className="h-3.5 w-3.5" /> Ubah jadwal
                    </button>
                    <button
                      type="button"
                      className={`btn ${timer.enabled ? "btn-danger" : "btn-primary"}`}
                      onClick={() => setToggleTimer(timer)}
                    >
                      <Icon name={timer.enabled ? "wifi-off" : "play"} className="h-3.5 w-3.5" />
                      {timer.enabled ? "Nonaktifkan" : "Aktifkan"}
                    </button>
                  </div>
                </div>

                <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-lg border border-[#1f2025] bg-[#0d0e11] p-3">
                    <div className="text-[10px] uppercase tracking-wide text-zinc-600">Jadwal</div>
                    <code className="mt-1 block break-all text-[11px] text-zinc-300">{timer.schedule ?? "—"}</code>
                  </div>
                  <div className="rounded-lg border border-[#1f2025] bg-[#0d0e11] p-3">
                    <div className="text-[10px] uppercase tracking-wide text-zinc-600">Terakhir</div>
                    <div className="mt-1 text-[11px] text-zinc-300">{formatDateTime(timer.last_trigger_iso)}</div>
                  </div>
                  <div className="rounded-lg border border-[#1f2025] bg-[#0d0e11] p-3">
                    <div className="text-[10px] uppercase tracking-wide text-zinc-600">Berikutnya</div>
                    <div className="mt-1 text-[11px] text-zinc-300">{formatDateTime(timer.next_trigger_iso)}</div>
                  </div>
                  <div className="rounded-lg border border-[#1f2025] bg-[#0d0e11] p-3">
                    <div className="text-[10px] uppercase tracking-wide text-zinc-600">Hitungan mundur</div>
                    <div className="mt-1 text-[11px] text-zinc-300">{formatCountdown(remaining)}</div>
                  </div>
                </div>

                <div className="mt-2 flex flex-wrap items-center gap-2 text-[10px] text-zinc-600">
                  <Icon name="scheduler" className="h-3 w-3" />
                  <span>{timer.service}</span>
                  <span>· service {timer.service_state}</span>
                  <span>· hasil terakhir {timer.last_result ?? "—"}</span>
                  {timer.last_exit_status && <span>· exit {timer.last_exit_status}</span>}
                </div>
              </div>
            );
          })}
        </div>
      )}

      <ScheduleDialog
        timer={editTimer}
        open={editTimer !== null}
        onClose={() => setEditTimer(null)}
        onSaved={scheduler.refresh}
      />

      <ConfirmDialog
        open={toggleTimer !== null}
        title={toggleTimer?.enabled ? "Nonaktifkan timer?" : "Aktifkan timer?"}
        description={
          toggleTimer
            ? toggleTimer.enabled
              ? `Timer ${toggleTimer.label} akan dihentikan dan di-disable. Tidak ada timer yang dihapus.`
              : `Timer ${toggleTimer.label} akan di-enable dan dijalankan sekarang.`
            : undefined
        }
        confirmLabel={toggleTimer?.enabled ? "Nonaktifkan" : "Aktifkan"}
        tone={toggleTimer?.enabled ? "danger" : "primary"}
        busy={toggleBusy}
        onConfirm={() => void confirmToggle()}
        onCancel={() => setToggleTimer(null)}
      >
        {toggleTimer && (
          <div className="rounded-lg border border-[#1f2025] bg-[#0d0e11] px-3 py-2 text-[11px]">
            <code className="break-all text-zinc-300">{toggleTimer.unit}</code>
            <p className="mt-1 text-zinc-500">Jadwal: {toggleTimer.schedule ?? "—"}</p>
          </div>
        )}
      </ConfirmDialog>
    </div>
  );
}
