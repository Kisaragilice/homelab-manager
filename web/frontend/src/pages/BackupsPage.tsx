import { useEffect, useMemo, useState, type ReactNode } from "react";
import { api, API_BASE } from "../lib/api";
import { usePolling } from "../lib/usePolling";
import { useJob } from "../lib/useJob";
import { pushToast } from "../lib/toast";
import { formatBytes, formatDateTime } from "../lib/format";
import type { BackupItem, BackupsInfo, RestorePreview, RestoreReport, StorageInfo } from "../lib/types";
import {
  Badge,
  EmptyState,
  ErrorState,
  KeyValue,
  LastUpdated,
  LoadingBlock,
  PageHeader,
  SectionCard,
  Stat,
  UsageBar,
} from "../components/ui";
import { Icon } from "../components/Icon";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { JobPanel } from "../components/JobPanel";

const WEEKDAYS = [
  { value: "monday", label: "Senin" },
  { value: "tuesday", label: "Selasa" },
  { value: "wednesday", label: "Rabu" },
  { value: "thursday", label: "Kamis" },
  { value: "friday", label: "Jumat" },
  { value: "saturday", label: "Sabtu" },
  { value: "sunday", label: "Minggu" },
];

function shaBadge(item: BackupItem) {
  const status = item.sha256.status;
  if (status === "verified") return <Badge tone="ok" dot>SHA256 OK</Badge>;
  if (status === "mismatch") return <Badge tone="error" dot>mismatch</Badge>;
  if (status === "missing_sidecar" || status === "invalid_sidecar") return <Badge tone="warn" dot>tanpa checksum</Badge>;
  return <Badge tone="error" dot>error</Badge>;
}

function Warning({ children }: { children: ReactNode }) {
  return (
    <div className="flex items-start gap-2.5 rounded-lg border border-amber-500/25 bg-amber-500/5 px-3 py-2.5 text-xs leading-relaxed text-amber-200/90">
      <Icon name="alert" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
      <div>{children}</div>
    </div>
  );
}

function StorageDialog({
  open,
  storage,
  busy,
  onClose,
  onSave,
}: {
  open: boolean;
  storage: StorageInfo | null;
  busy: boolean;
  onClose: () => void;
  onSave: (root: string, subdir: string, confirm: boolean) => Promise<void>;
}) {
  const [root, setRoot] = useState("");
  const [subdir, setSubdir] = useState("");
  const [confirm, setConfirm] = useState(false);

  useEffect(() => {
    if (!open || !storage) return;
    const active = storage.allowed_roots.find((item) => item.active) ?? storage.allowed_roots[0];
    setRoot(active?.path ?? storage.root);
    setSubdir("");
    setConfirm(false);
  }, [open, storage]);

  if (!storage) return null;
  const selected = storage.allowed_roots.find((item) => item.path === root);
  const target = subdir ? `${root.replace(/\/+$/, "")}/${subdir}` : root;
  const subdirValid = !subdir || /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(subdir);

  return (
    <ConfirmDialog
      open={open}
      title="Lokasi penyimpanan backup"
      description="Pilih root yang diizinkan, lalu opsional subdirektori. Perubahan ditulis ke config/manager.conf dan dipakai backup berikutnya."
      confirmLabel="Simpan Lokasi"
      tone="primary"
      busy={busy}
      confirmDisabled={!selected || !subdirValid || !confirm}
      onConfirm={() => void onSave(root, subdir, confirm)}
      onCancel={onClose}
    >
      <div className="space-y-3">
        <div className="space-y-1.5">
          {storage.allowed_roots.map((item) => (
            <label
              key={item.path}
              className={`flex cursor-pointer items-start gap-2.5 rounded-lg border px-3 py-2 text-xs ${
                root === item.path ? "border-emerald-500/40 bg-emerald-500/5" : "border-[#2c2d32] bg-[#0c0d10]"
              }`}
            >
              <input
                type="radio"
                name="storage-root"
                checked={root === item.path}
                onChange={() => setRoot(item.path)}
                className="mt-0.5 accent-emerald-500"
              />
              <span className="min-w-0 flex-1">
                <code className="block break-all text-[11px] text-zinc-300">{item.path}</code>
                <span className="mt-0.5 block text-[10px] text-zinc-500">
                  {item.exists ? "tersedia" : "tidak ditemukan"} · {item.writable ? "dapat ditulis" : "tidak dapat ditulis"}
                  {item.disk.total ? ` · bebas ${formatBytes(item.disk.free)} dari ${formatBytes(item.disk.total)}` : ""}
                </span>
              </span>
              {item.active && <Badge tone="info">aktif</Badge>}
            </label>
          ))}
        </div>
        <div>
          <span className="label">Subdirektori (opsional)</span>
          <input
            className="input"
            placeholder="mis. backups-2tb"
            value={subdir}
            onChange={(event) => setSubdir(event.target.value)}
          />
          {!subdirValid && <p className="mt-1 text-[11px] text-red-300">Gunakan huruf, angka, titik, - atau _ (maks. 64).</p>}
          <p className="mt-1 break-all text-[11px] text-zinc-500">Tujuan: <code>{target || "—"}</code></p>
        </div>
        <Warning>
          Dashboard tidak memindahkan arsip lama dan tidak mengubah mount/permission. Backup pengaman dan timer
          berikutnya akan memakai lokasi baru.
        </Warning>
        <label className="flex cursor-pointer items-start gap-2 text-xs text-zinc-400">
          <input type="checkbox" checked={confirm} onChange={(event) => setConfirm(event.target.checked)} className="mt-0.5 accent-emerald-500" />
          Saya mengerti lokasi backup akan diubah.
        </label>
      </div>
    </ConfirmDialog>
  );
}

function RetentionDialog({
  open,
  data,
  busy,
  onClose,
  onSave,
}: {
  open: boolean;
  data: BackupsInfo | null;
  busy: boolean;
  onClose: () => void;
  onSave: (daily: number, weekly: number, weekday: string, confirm: boolean) => Promise<void>;
}) {
  const [daily, setDaily] = useState(7);
  const [weekly, setWeekly] = useState(4);
  const [weekday, setWeekday] = useState("sunday");
  const [confirm, setConfirm] = useState(false);

  useEffect(() => {
    if (!open || !data) return;
    setDaily(data.retention.daily);
    setWeekly(data.retention.weekly);
    setWeekday(data.retention.weekly_day);
    setConfirm(false);
  }, [open, data]);

  const lower = data ? daily < data.retention.daily || weekly < data.retention.weekly : false;
  const valid = Number.isInteger(daily) && Number.isInteger(weekly) && daily >= 0 && weekly >= 0 && daily <= 365 && weekly <= 365;

  return (
    <ConfirmDialog
      open={open}
      title="Kebijakan retensi backup"
      description="Atur jumlah arsip daily/weekly yang dipertahankan. Dashboard hanya menandai arsip melebihi retensi."
      confirmLabel="Simpan Retensi"
      busy={busy}
      confirmDisabled={!valid || !confirm}
      onConfirm={() => void onSave(daily, weekly, weekday, confirm)}
      onCancel={onClose}
    >
      <div className="grid grid-cols-2 gap-3">
        <div>
          <span className="label">Daily disimpan</span>
          <input type="number" min={0} max={365} className="input" value={daily} onChange={(event) => setDaily(Number(event.target.value))} />
        </div>
        <div>
          <span className="label">Weekly disimpan</span>
          <input type="number" min={0} max={365} className="input" value={weekly} onChange={(event) => setWeekly(Number(event.target.value))} />
        </div>
      </div>
      <div className="mt-3">
        <span className="label">Hari pembuatan weekly</span>
        <select className="input" value={weekday} onChange={(event) => setWeekday(event.target.value)}>
          {WEEKDAYS.map((item) => (
            <option key={item.value} value={item.value}>{item.label}</option>
          ))}
        </select>
      </div>
      {lower && (
        <div className="mt-3">
          <Warning>
            Menurunkan retensi tidak menghapus arsip sekarang. Engine backup yang ada akan memangkas otomatis pada
            backup berikutnya. Gunakan tombol Hapus untuk penghapusan manual.
          </Warning>
        </div>
      )}
      <label className="mt-3 flex cursor-pointer items-start gap-2 text-xs text-zinc-400">
        <input type="checkbox" checked={confirm} onChange={(event) => setConfirm(event.target.checked)} className="mt-0.5 accent-emerald-500" />
        Saya mengerti arsip di atas retensi akan dipangkas engine pada backup berikutnya.
      </label>
    </ConfirmDialog>
  );
}

function RestoreDialog({
  preview,
  loading,
  error,
  starting,
  onClose,
  onStart,
}: {
  preview: RestorePreview | null;
  loading: boolean;
  error: string | null;
  starting: boolean;
  onClose: () => void;
  onStart: (databases: boolean, acknowledge: boolean) => void;
}) {
  const [databases, setDatabases] = useState(false);
  const [ack, setAck] = useState(false);

  useEffect(() => {
    setDatabases(false);
    setAck(false);
  }, [preview?.token]);

  return (
    <ConfirmDialog
      open={loading || preview !== null || error !== null}
      title="Preview & konfirmasi restore"
      description="Periksa isi arsip sebelum menimpa data aktif. Backup pengaman dibuat otomatis sebelum restore."
      confirmLabel="Mulai Restore"
      tone="danger"
      busy={starting}
      confirmDisabled={!preview || !ack || (preview.requires_overwrite_ack && !ack)}
      onConfirm={() => preview && onStart(databases, ack)}
      onCancel={onClose}
    >
      {loading && <LoadingBlock rows={4} />}
      {error && <ErrorState message={error} compact />}
      {preview && (
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-3 text-xs">
            <div className="rounded-lg border border-[#1f2025] bg-[#0d0e11] p-3">
              <div className="text-[10px] uppercase tracking-wide text-zinc-600">Arsip</div>
              <div className="mt-1 break-all font-mono text-[11px] text-zinc-300">{preview.name}</div>
            </div>
            <div className="rounded-lg border border-[#1f2025] bg-[#0d0e11] p-3">
              <div className="text-[10px] uppercase tracking-wide text-zinc-600">Dibuat</div>
              <div className="mt-1 text-[11px] text-zinc-300">{formatDateTime(preview.archive.created_at)}</div>
            </div>
            <div className="rounded-lg border border-[#1f2025] bg-[#0d0e11] p-3">
              <div className="text-[10px] uppercase tracking-wide text-zinc-600">Ukuran / Entri</div>
              <div className="mt-1 text-[11px] text-zinc-300">{preview.size_human} · {preview.archive.entries} entri</div>
            </div>
            <div className="rounded-lg border border-[#1f2025] bg-[#0d0e11] p-3">
              <div className="text-[10px] uppercase tracking-wide text-zinc-600">Integritas</div>
              <div className="mt-1 text-[11px] text-zinc-300">{preview.verified}</div>
            </div>
          </div>

          <div className="max-h-44 overflow-y-auto rounded-lg border border-[#1f2025]">
            {preview.components.map((component) => (
              <div key={component.key} className="border-b border-[#1b1c20] px-3 py-2 last:border-0">
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="font-medium text-zinc-300">{component.label}</span>
                  {component.count != null && <Badge tone="muted">{component.count}</Badge>}
                </div>
                <p className="mt-0.5 text-[11px] leading-relaxed text-zinc-500">{component.note}</p>
                {component.targets.slice(0, 6).map((target) => (
                  <code key={target} className="mt-1 block break-all text-[10px] text-zinc-600">{target}</code>
                ))}
                {component.targets.length > 6 && (
                  <p className="mt-1 text-[10px] text-zinc-600">+{component.targets.length - 6} tujuan lainnya</p>
                )}
              </div>
            ))}
          </div>

          <div className="space-y-2">
            {preview.warnings.map((warning) => (
              <Warning key={warning}>{warning}</Warning>
            ))}
          </div>

          {preview.existing_count > 0 && (
            <p className="text-[11px] text-amber-300">
              {preview.existing_count} file tujuan sudah ada. Restore akan menimpanya setelah backup pengaman.
            </p>
          )}

          {preview.databases_available && (
            <label className="flex cursor-pointer items-start gap-2 rounded-lg border border-[#2c2d32] bg-[#0c0d10] px-3 py-2 text-xs text-zinc-300">
              <input type="checkbox" checked={databases} onChange={(event) => setDatabases(event.target.checked)} className="mt-0.5 accent-emerald-500" />
              <span>
                Restore database juga (opsional)
                <span className="mt-0.5 block text-[10px] text-zinc-500">
                  Menjalankan pg_restore/mariadb pada container database yang berjalan. Bisa menimpa isi database aktif.
                </span>
              </span>
            </label>
          )}

          <label className="flex cursor-pointer items-start gap-2 text-xs text-zinc-400">
            <input type="checkbox" checked={ack} onChange={(event) => setAck(event.target.checked)} className="mt-0.5 accent-emerald-500" />
            Saya mengerti file aktif akan ditimpa dan backup pengaman dibuat lebih dulu.
          </label>
        </div>
      )}
    </ConfirmDialog>
  );
}

export function BackupsPage() {
  const backups = usePolling<BackupsInfo>("backups", api.backups, 60000);
  const storage = usePolling<StorageInfo>("backup-storage", api.storage, 60000);

  const [runOpen, setRunOpen] = useState(false);
  const [runAck, setRunAck] = useState(false);
  const [storageOpen, setStorageOpen] = useState(false);
  const [storageBusy, setStorageBusy] = useState(false);
  const [retentionOpen, setRetentionOpen] = useState(false);
  const [retentionBusy, setRetentionBusy] = useState(false);
  const [deleteItem, setDeleteItem] = useState<BackupItem | null>(null);
  const [deleteName, setDeleteName] = useState("");
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadBusy, setUploadBusy] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadOverwriteNeeded, setUploadOverwriteNeeded] = useState(false);
  const [restorePreview, setRestorePreview] = useState<RestorePreview | null>(null);
  const [restoreLoading, setRestoreLoading] = useState(false);
  const [restoreError, setRestoreError] = useState<string | null>(null);
  const [restoreStarting, setRestoreStarting] = useState(false);
  const [restoreReport, setRestoreReport] = useState<RestoreReport | null>(null);

  const job = useJob((finished) => {
    backups.refresh();
    storage.refresh();
    if (finished.kind === "restore") {
      void api.restoreReport(finished.id).then(setRestoreReport).catch(() => setRestoreReport(null));
    }
    if (finished.status === "success") {
      pushToast("ok", finished.kind === "restore" ? "Restore selesai — lihat laporan hasil." : "Backup selesai. Riwayat diperbarui.");
    } else {
      pushToast("error", `${finished.label} ${finished.status}: ${finished.error ?? "lihat output"}`);
    }
  });

  const data = backups.data;
  const storageData = storage.data;
  const uploadMax = storageData?.upload_max_mb ?? 512;
  const deleteValid = Boolean(deleteItem && deleteName.trim() === deleteItem.name);

  const overRetention = useMemo(() => data?.history.filter((item) => item.over_retention) ?? [], [data]);

  const requestDownload = async (item: BackupItem) => {
    try {
      const ticket = await api.downloadTicket(item.kind, item.name);
      const link = document.createElement("a");
      link.href = `${API_BASE}/backups/download?ticket=${encodeURIComponent(ticket.ticket)}`;
      link.download = item.name;
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch (err) {
      pushToast("error", err instanceof Error ? err.message : "Gagal membuat tautan download");
    }
  };

  const openRestore = async (item: BackupItem) => {
    setRestoreError(null);
    setRestorePreview(null);
    setRestoreLoading(true);
    try {
      const preview = await api.restorePreview(item.kind, item.name);
      setRestorePreview(preview);
    } catch (err) {
      setRestoreError(err instanceof Error ? err.message : "Preview restore gagal");
    } finally {
      setRestoreLoading(false);
    }
  };

  const closeRestore = () => {
    setRestorePreview(null);
    setRestoreError(null);
    setRestoreLoading(false);
  };

  const submitRestore = async (databases: boolean, acknowledge: boolean) => {
    if (!restorePreview) return;
    setRestoreStarting(true);
    try {
      const response = await api.startRestore(restorePreview.token, databases, acknowledge);
      closeRestore();
      setRestoreReport(null);
      job.track(response.job);
      pushToast("ok", "Restore dimulai. Jangan tutup halaman sampai selesai.");
    } catch (err) {
      setRestoreError(err instanceof Error ? err.message : "Restore gagal dimulai");
    } finally {
      setRestoreStarting(false);
    }
  };

  const submitUpload = async (overwrite: boolean) => {
    if (!uploadFile) return;
    setUploadBusy(true);
    setUploadError(null);
    setUploadProgress(0);
    try {
      const result = await api.uploadBackup(uploadFile, overwrite, setUploadProgress);
      pushToast("ok", `${result.name} diunggah (${result.size_human}).`);
      setUploadOpen(false);
      setUploadFile(null);
      setUploadOverwriteNeeded(false);
      backups.refresh();
      storage.refresh();
    } catch (err) {
      const message = err instanceof Error ? err.message : "Upload gagal";
      setUploadError(message);
      if (message.toLowerCase().includes("sudah ada") || message.toLowerCase().includes("penimpaan")) {
        setUploadOverwriteNeeded(true);
      }
    } finally {
      setUploadBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Backups"
        subtitle="Kelola lokasi, retensi, transfer, dan restore arsip backup"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <LastUpdated updatedAt={backups.updatedAt} />
            <button type="button" className="btn" onClick={() => { backups.refresh(); storage.refresh(); }} disabled={backups.loading}>
              <Icon name="refresh" className={`h-3.5 w-3.5 ${backups.loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
            <button type="button" className="btn" onClick={() => { setUploadError(null); setUploadOverwriteNeeded(false); setUploadOpen(true); }} disabled={job.running}>
              <Icon name="archive" className="h-3.5 w-3.5" />
              Upload
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                setRunAck(false);
                setRunOpen(true);
              }}
              disabled={job.running}
            >
              <Icon name="play" className="h-3.5 w-3.5" />
              Run Backup
            </button>
          </div>
        }
      />

      {backups.error && (
        <ErrorState message={data ? `Data mungkin tidak terbaru: ${backups.error}` : backups.error} onRetry={backups.refresh} />
      )}
      {storage.error && <ErrorState message={`Storage: ${storage.error}`} onRetry={storage.refresh} compact />}
      {job.error && <ErrorState message={job.error} compact />}
      {job.job && <JobPanel job={job.job} onDismiss={job.clear} />}

      {restoreReport && (
        <SectionCard
          title={restoreReport.ok ? "Laporan restore berhasil" : "Laporan restore GAGAL"}
          description={`${restoreReport.kind}/${restoreReport.name}`}
          actions={<button type="button" className="btn" onClick={() => setRestoreReport(null)}>Tutup</button>}
        >
          <div className="space-y-2 text-xs text-zinc-300">
            {restoreReport.ok ? (
              <p className="flex items-center gap-2 text-emerald-300"><Icon name="check" className="h-4 w-4" /> {restoreReport.applied_files} file dipulihkan.</p>
            ) : (
              <p className="flex items-center gap-2 text-red-300"><Icon name="alert" className="h-4 w-4" /> {restoreReport.error ?? "Restore tidak berhasil."}</p>
            )}
            <KeyValue label="File diterapkan" value={restoreReport.applied_files} />
            <KeyValue label="Backup pengaman" value={restoreReport.safety_backup ? <code className="break-all">{restoreReport.safety_backup}</code> : "—"} />
            {Object.keys(restoreReport.databases).length > 0 && (
              <KeyValue
                label="Database"
                value={Object.entries(restoreReport.databases)
                  .map(([name, info]) => `${name}: ${info.ok ? "ok" : "gagal"}`)
                  .join(" · ")}
              />
            )}
            {!restoreReport.ok && restoreReport.note && <p className="text-[11px] text-amber-300">{restoreReport.note}</p>}
          </div>
        </SectionCard>
      )}

      {!data && backups.loading && <LoadingBlock rows={6} />}

      {data && (
        <>
          <div className="flex items-start gap-3 rounded-lg border border-amber-500/25 bg-amber-500/5 px-4 py-3 text-sm text-amber-200">
            <Icon name="alert" className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
            <div>
              <p className="font-medium">Backup hanya di disk lokal</p>
              <p className="mt-0.5 text-xs text-amber-200/70">{data.warning}</p>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label="Total arsip" value={data.counts.total} hint={`${data.counts.daily} daily · ${data.counts.weekly} weekly`} icon="backups" />
            <Stat label="Terverifikasi" value={data.verification.verified} hint="SHA256 cocok" icon="shield" />
            <Stat
              label="Bermasalah"
              value={data.verification.mismatch + data.verification.missing + data.verification.error}
              hint="mismatch / tanpa checksum"
              icon="alert"
            />
            <Stat label="Melebihi retensi" value={data.counts.over_retention} hint="ditandai, tidak dihapus otomatis" icon="clock" />
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <SectionCard
              title="Lokasi penyimpanan"
              description={storageData?.note}
              className="lg:col-span-2"
              actions={
                <button type="button" className="btn" onClick={() => setStorageOpen(true)} disabled={!storageData}>
                  Ubah Lokasi
                </button>
              }
            >
              {!storageData ? (
                <LoadingBlock rows={3} />
              ) : (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <code className="break-all text-sm text-zinc-200">{storageData.root}</code>
                    {storageData.allowed ? <Badge tone="ok" dot>terkelola</Badge> : <Badge tone="error" dot>di luar allowlist</Badge>}
                  </div>
                  <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                    <div>
                      <div className="text-[10px] uppercase tracking-wide text-zinc-600">Total</div>
                      <div className="mt-1 text-xs text-zinc-300">{formatBytes(storageData.disk.total)}</div>
                    </div>
                    <div>
                      <div className="text-[10px] uppercase tracking-wide text-zinc-600">Terpakai</div>
                      <div className="mt-1 text-xs text-zinc-300">{formatBytes(storageData.disk.used)}</div>
                    </div>
                    <div>
                      <div className="text-[10px] uppercase tracking-wide text-zinc-600">Tersedia</div>
                      <div className="mt-1 text-xs text-zinc-300">{formatBytes(storageData.disk.free)}</div>
                    </div>
                    <div>
                      <div className="text-[10px] uppercase tracking-wide text-zinc-600">Arsip backup</div>
                      <div className="mt-1 text-xs text-zinc-300">{storageData.backup_bytes_human}</div>
                    </div>
                  </div>
                  <div className="mt-3">
                    <div className="mb-1 flex justify-between text-[10px] text-zinc-600">
                      <span>Penggunaan disk</span>
                      <span>{storageData.disk.percent ?? "—"}%</span>
                    </div>
                    <UsageBar value={storageData.disk.percent ?? 0} />
                  </div>
                  <div className="mt-3 flex flex-wrap gap-2 text-[11px] text-zinc-500">
                    <span>{storageData.root_config_value} di manager.conf</span>
                    <span>·</span>
                    <span>{storageData.exists ? "direktori ada" : "direktori belum ada"}</span>
                    <span>·</span>
                    <span>{storageData.writable ? "dapat ditulis" : "tidak dapat ditulis"}</span>
                  </div>
                </>
              )}
            </SectionCard>

            <SectionCard
              title="Retensi"
              actions={<button type="button" className="btn" onClick={() => setRetentionOpen(true)} disabled={!data}>Ubah</button>}
            >
              <div className="space-y-0.5">
                <KeyValue label="Daily disimpan" value={`${data.retention.daily} arsip`} />
                <KeyValue label="Weekly disimpan" value={`${data.retention.weekly} arsip`} />
                <KeyValue label="Hari weekly" value={data.retention.weekly_day} />
                <KeyValue label="Daily melebihi" value={data.retention.over_daily} />
                <KeyValue label="Weekly melebihi" value={data.retention.over_weekly} />
              </div>
              <p className="mt-3 text-[11px] leading-relaxed text-zinc-600">
                Arsip melebihi retensi ditandai dan tidak dihapus otomatis oleh dashboard. Engine backup yang ada
                memangkas pada backup berikutnya bila retensi diturunkan.
              </p>
            </SectionCard>
          </div>

          {overRetention.length > 0 && (
            <div className="flex items-start gap-3 rounded-lg border border-amber-500/25 bg-amber-500/5 px-4 py-3 text-xs text-amber-200">
              <Icon name="alert" className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
              <p>
                {overRetention.length} arsip melebihi retensi saat ini:{" "}
                <span className="font-mono">{overRetention.slice(0, 3).map((item) => item.name).join(", ")}</span>
                {overRetention.length > 3 ? `, +${overRetention.length - 3} lainnya` : ""}. Hapus manual bila diinginkan.
              </p>
            </div>
          )}

          <SectionCard title="Riwayat backup" description={`${data.history.length} arsip · ${data.total_size_human}`}>
            {data.history.length === 0 ? (
              <EmptyState icon="backups" title="Riwayat kosong" hint="Jalankan backup atau unggah arsip." />
            ) : (
              <div className="overflow-x-auto rounded-lg border border-[#1f2025]">
                <table className="w-full min-w-[760px] text-xs">
                  <thead className="bg-[#0d0e11]">
                    <tr>
                      <th className="table-head px-3 py-2">Nama</th>
                      <th className="table-head px-3 py-2">Jenis</th>
                      <th className="table-head px-3 py-2">Waktu</th>
                      <th className="table-head px-3 py-2">Ukuran</th>
                      <th className="table-head px-3 py-2">Status</th>
                      <th className="table-head px-3 py-2 text-right">Aksi</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.history.map((item) => (
                      <tr key={`${item.kind}-${item.name}`} className="table-row">
                        <td className="px-3 py-2">
                          <span className="font-mono text-[11px] text-zinc-300">{item.name}</span>
                          <div className="mt-1 flex flex-wrap gap-1">
                            {item.hardlinked && <span className="text-[10px] text-zinc-600">hardlink</span>}
                            {item.over_retention && <Badge tone="warn">melebihi retensi</Badge>}
                          </div>
                        </td>
                        <td className="px-3 py-2">
                          <Badge tone={item.kind === "weekly" ? "info" : "muted"}>{item.kind}</Badge>
                        </td>
                        <td className="px-3 py-2 text-zinc-400">{formatDateTime(item.created_at)}</td>
                        <td className="px-3 py-2 text-zinc-400">{item.size_human}</td>
                        <td className="px-3 py-2">{shaBadge(item)}</td>
                        <td className="px-3 py-2">
                          <div className="flex flex-wrap justify-end gap-1.5">
                            <button type="button" className="btn px-2 py-1 text-[11px]" onClick={() => void requestDownload(item)}>
                              <Icon name="archive" className="h-3 w-3" /> Download
                            </button>
                            <button
                              type="button"
                              className="btn px-2 py-1 text-[11px]"
                              onClick={() => void openRestore(item)}
                              disabled={job.running}
                            >
                              <Icon name="refresh" className="h-3 w-3" /> Restore
                            </button>
                            <button
                              type="button"
                              className="btn btn-danger px-2 py-1 text-[11px]"
                              onClick={() => {
                                setDeleteItem(item);
                                setDeleteName("");
                              }}
                              disabled={job.running}
                            >
                              <Icon name="close" className="h-3 w-3" /> Hapus
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <p className="mt-3 text-[11px] text-zinc-600">
              Semua aksi file dibatasi ke root backup aktif. Tidak ada penghapusan otomatis dari dashboard.
            </p>
          </SectionCard>
        </>
      )}

      {/* Run backup */}
      <ConfirmDialog
        open={runOpen}
        title="Jalankan backup sekarang?"
        description="Backup membuat arsip compose/config/database memakai engine yang sudah ada. Proses berjalan di background."
        confirmLabel="Jalankan Backup"
        tone="primary"
        busy={job.starting}
        confirmDisabled={!runAck}
        onConfirm={() => {
          if (!runAck) return;
          setRunOpen(false);
          void job.start("backup", true);
        }}
        onCancel={() => setRunOpen(false)}
      >
        <Warning>{data?.warning ?? "Backup hanya tersimpan di disk yang sama dengan server."}</Warning>
        <label className="mt-3 flex cursor-pointer items-start gap-2 text-xs text-zinc-400">
          <input type="checkbox" checked={runAck} onChange={(event) => setRunAck(event.target.checked)} className="mt-0.5 accent-emerald-500" />
          Saya mengerti backup ini hanya berada di disk lokal.
        </label>
      </ConfirmDialog>

      <StorageDialog
        open={storageOpen}
        storage={storageData}
        busy={storageBusy}
        onClose={() => setStorageOpen(false)}
        onSave={async (root, subdir, confirm) => {
          setStorageBusy(true);
          try {
            const result = await api.setStorage(root, subdir || null, confirm);
            pushToast("ok", `Lokasi backup diubah ke ${result.root}.`);
            setStorageOpen(false);
            storage.refresh();
            backups.refresh();
          } catch (err) {
            pushToast("error", err instanceof Error ? err.message : "Gagal mengubah lokasi");
          } finally {
            setStorageBusy(false);
          }
        }}
      />

      <RetentionDialog
        open={retentionOpen}
        data={data}
        busy={retentionBusy}
        onClose={() => setRetentionOpen(false)}
        onSave={async (daily, weekly, weekday, confirm) => {
          setRetentionBusy(true);
          try {
            await api.setRetention(daily, weekly, weekday, confirm);
            pushToast("ok", "Retensi backup disimpan.");
            setRetentionOpen(false);
            backups.refresh();
          } catch (err) {
            pushToast("error", err instanceof Error ? err.message : "Gagal menyimpan retensi");
          } finally {
            setRetentionBusy(false);
          }
        }}
      />

      {/* Delete */}
      <ConfirmDialog
        open={deleteItem !== null}
        title="Hapus backup?"
        description="File backup dan sidecar SHA256 akan dihapus permanen. Tindakan ini tidak bisa dibatalkan."
        confirmLabel="Hapus Permanen"
        tone="danger"
        busy={deleteBusy}
        confirmDisabled={!deleteValid}
        onConfirm={async () => {
          if (!deleteItem) return;
          setDeleteBusy(true);
          try {
            await api.deleteBackup(deleteItem.kind, deleteItem.name, deleteName.trim(), deleteItem.size);
            pushToast("ok", `${deleteItem.name} dihapus.`);
            setDeleteItem(null);
            backups.refresh();
            storage.refresh();
          } catch (err) {
            pushToast("error", err instanceof Error ? err.message : "Gagal menghapus backup");
          } finally {
            setDeleteBusy(false);
          }
        }}
        onCancel={() => setDeleteItem(null)}
      >
        {deleteItem && (
          <div className="space-y-3">
            <div className="rounded-lg border border-[#1f2025] bg-[#0d0e11] p-3 text-xs">
              <div className="text-[10px] uppercase tracking-wide text-zinc-600">File</div>
              <code className="mt-1 block break-all text-[11px] text-zinc-300">{deleteItem.name}</code>
              <div className="mt-2 text-[10px] uppercase tracking-wide text-zinc-600">Ukuran</div>
              <div className="mt-0.5 text-[11px] text-zinc-300">{deleteItem.size_human}</div>
            </div>
            <div>
              <span className="label">Ketik nama file untuk konfirmasi</span>
              <input className="input" value={deleteName} onChange={(event) => setDeleteName(event.target.value)} placeholder={deleteItem.name} />
            </div>
          </div>
        )}
      </ConfirmDialog>

      {/* Upload */}
      <ConfirmDialog
        open={uploadOpen}
        title="Upload backup"
        description={`Arsip divalidasi (zstd, tar, struktur, MANIFEST) sebelum disimpan. Maksimum ${uploadMax} MB.`}
        confirmLabel={uploadOverwriteNeeded ? "Timpa & Simpan" : "Upload"}
        busy={uploadBusy}
        confirmDisabled={!uploadFile || (uploadFile != null && uploadFile.size > uploadMax * 1024 * 1024)}
        onConfirm={() => void submitUpload(uploadOverwriteNeeded)}
        onCancel={() => {
          if (uploadBusy) return;
          setUploadOpen(false);
          setUploadFile(null);
          setUploadError(null);
          setUploadOverwriteNeeded(false);
        }}
      >
        <div className="space-y-3">
          <div>
            <span className="label">File arsip (.tar.zst)</span>
            <input
              type="file"
              accept=".tar.zst,application/zstd"
              className="input file:mr-3 file:rounded file:border-0 file:bg-[#22242a] file:px-2 file:py-1 file:text-xs file:text-zinc-300"
              onChange={(event) => {
                setUploadFile(event.target.files?.[0] ?? null);
                setUploadError(null);
                setUploadOverwriteNeeded(false);
              }}
            />
            <p className="mt-1 text-[11px] text-zinc-500">
              Nama harus berbentuk <code>backup-*.tar.zst</code>. Path traversal ditolak.
            </p>
          </div>
          {uploadFile && (
            <p className="text-[11px] text-zinc-400">
              {uploadFile.name} · {formatBytes(uploadFile.size)}
              {uploadFile.size > uploadMax * 1024 * 1024 && <span className="ml-2 text-red-300">melebihi batas {uploadMax} MB</span>}
            </p>
          )}
          {uploadBusy && (
            <div>
              <div className="mb-1 flex justify-between text-[10px] text-zinc-500">
                <span>Mengunggah…</span>
                <span>{uploadProgress}%</span>
              </div>
              <UsageBar value={uploadProgress} tone="ok" />
            </div>
          )}
          {uploadError && <ErrorState message={uploadError} compact />}
          {uploadOverwriteNeeded && <Warning>Nama file sudah ada. Centang konfirmasi di bawah lalu tekan “Timpa & Simpan”.</Warning>}
        </div>
      </ConfirmDialog>

      <RestoreDialog
        preview={restorePreview}
        loading={restoreLoading}
        error={restoreError}
        starting={restoreStarting}
        onClose={closeRestore}
        onStart={(databases, acknowledge) => void submitRestore(databases, acknowledge)}
      />
    </div>
  );
}
