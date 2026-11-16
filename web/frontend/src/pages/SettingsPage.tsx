import { useState } from "react";
import { api, getToken, setToken } from "../lib/api";
import { usePolling } from "../lib/usePolling";
import { pushToast } from "../lib/toast";
import { formatDateTime } from "../lib/format";
import type { SettingsInfo } from "../lib/types";
import { Badge, ErrorState, KeyValue, LastUpdated, LoadingBlock, PageHeader, SectionCard } from "../components/ui";
import { Icon } from "../components/Icon";

function Status({ ok, text }: { ok: boolean; text: string }) {
  return <Badge tone={ok ? "ok" : "warn"} dot>{text}</Badge>;
}

export function SettingsPage() {
  const settings = usePolling<SettingsInfo>("settings", api.settings, 60000);
  const [token, setTokenValue] = useState(() => getToken());
  const [showToken, setShowToken] = useState(false);
  const data = settings.data;

  const saveToken = () => {
    setToken(token.trim());
    pushToast("info", token.trim() ? "Token disimpan di sesi browser ini." : "Token dihapus dari sesi.");
    settings.refresh();
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Settings"
        subtitle="Konfigurasi read-only — nilai diambil dari manager.conf dan environment"
        actions={
          <div className="flex items-center gap-3">
            <LastUpdated updatedAt={settings.updatedAt} />
            <button type="button" className="btn" onClick={settings.refresh} disabled={settings.loading}>
              <Icon name="refresh" className={`h-3.5 w-3.5 ${settings.loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        }
      />

      <div className="flex items-start gap-3 rounded-lg border border-[#2c2d32] bg-[#101114] px-4 py-3 text-sm text-zinc-400">
        <Icon name="shield" className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
        <p className="text-xs leading-relaxed">
          Semua pengaturan di halaman ini <strong className="text-zinc-300">read-only</strong>. Tidak ada token, password,
          atau isi environment file yang ditampilkan atau dikirim ke browser.
        </p>
      </div>

      {settings.error && (
        <ErrorState message={data ? `Data mungkin tidak terbaru: ${settings.error}` : settings.error} onRetry={settings.refresh} />
      )}

      {!data && settings.loading && <LoadingBlock rows={6} />}

      {data && (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <SectionCard title="Server & tampilan" description="Dari config/manager.conf">
              <div className="space-y-0.5">
                <KeyValue label="Nama server" value={data.server_name} />
                <KeyValue label="Timezone tampilan" value={data.timezone} />
                <KeyValue label="Versi dashboard" value={data.web.version} />
                <KeyValue label="Mode" value={<Badge tone="muted">read-only</Badge>} />
              </div>
            </SectionCard>

            <SectionCard title="Web & deployment" description="Dari environment / web.env">
              <div className="space-y-0.5">
                <KeyValue label="Bind address" value={<code>{data.web.bind_host}</code>} />
                <KeyValue label="Port" value={data.web.port} />
                <KeyValue label="Root path" value={<code>{data.web.root_path}</code>} />
                <KeyValue label="Polling UI" value={`${(data.web.poll_ms / 1000).toFixed(0)} dtk`} />
                <KeyValue label="Interval sampling" value={`${data.web.metrics_interval_seconds} dtk`} />
                <KeyValue label="Retensi metrik" value={`${data.web.metrics_retention_days} hari`} />
                <KeyValue
                  label="Autentikasi token"
                  value={<Status ok={!data.web.auth_enabled} text={data.web.auth_enabled ? "aktif" : "nonaktif (LAN)"} />}
                />
              </div>
            </SectionCard>

            <SectionCard title="Pemeriksaan update">
              <div className="space-y-0.5">
                <KeyValue label="Arch checker" value={<Status ok={data.checks.arch_enabled} text={data.checks.arch_enabled ? "enabled" : "disabled"} />} />
                <KeyValue label="AUR" value={<Status ok={data.checks.aur_enabled} text={data.checks.aur_enabled ? "enabled" : "disabled"} />} />
                <KeyValue label="Sync timeout" value={`${data.checks.sync_timeout_seconds} dtk`} />
                <KeyValue label="Docker checker" value={<Status ok={data.checks.docker_enabled} text={data.checks.docker_enabled ? "enabled" : "disabled"} />} />
                <KeyValue label="Registry timeout" value={`${data.checks.docker_timeout_seconds} dtk`} />
              </div>
            </SectionCard>

            <SectionCard title="Backup">
              <div className="space-y-0.5">
                <KeyValue label="Retensi daily" value={`${data.backup.keep_daily} arsip`} />
                <KeyValue label="Retensi weekly" value={`${data.backup.keep_weekly} arsip`} />
                <KeyValue label="Hari weekly" value={data.backup.weekly_day} />
                <KeyValue label="Minimum free space" value={`${data.backup.min_free_gb} GB`} />
                <KeyValue label="Lokasi" value={<Badge tone="warn">disk lokal saja</Badge>} />
              </div>
            </SectionCard>
          </div>

          <SectionCard title="Notifikasi Telegram" description="Status saja — token tidak pernah dibaca atau ditampilkan">
            <div className="space-y-0.5">
              <KeyValue
                label="Environment file"
                value={<Status ok={data.telegram.env_file_present} text={data.telegram.env_file_present ? "ada" : "tidak ada"} />}
              />
              <KeyValue
                label="Konfigurasi"
                value={<Status ok={data.telegram.configured} text={data.telegram.configured ? "terisi" : "belum terisi"} />}
              />
              <KeyValue
                label="Pengiriman"
                value={<Status ok={data.telegram.delivery_works} text={data.telegram.delivery_works ? "pernah berhasil" : "belum ada bukti"} />}
              />
              <KeyValue label="Event terkirim" value={data.telegram.delivered_events} />
              <KeyValue label="Pengiriman terakhir" value={formatDateTime(data.telegram.last_delivery)} />
              <KeyValue label="Riwayat error" value={`${data.telegram.recent_errors} entri`} />
            </div>
            {data.telegram.last_error && (
              <p className="mt-3 rounded-md border border-amber-500/20 bg-amber-500/5 px-3 py-2 text-[11px] text-amber-200/80">
                Error terakhir {formatDateTime(data.telegram.last_error.at ?? null)} — {data.telegram.last_error.error}
              </p>
            )}
            <p className="mt-3 text-[11px] leading-relaxed text-zinc-600">
              Riwayat error dapat berisi kegagalan lama sebelum kredensial diisi; status “pernah berhasil” menunjukkan
              pengiriman yang benar-benar sukses.
            </p>
          </SectionCard>

          <SectionCard title="Catatan deployment">
            <ul className="space-y-1.5 text-[11px] leading-relaxed text-zinc-500">
              <li>• Bind address dan port diubah lewat <code>HM_WEB_HOST</code> / <code>HM_WEB_PORT</code>, tanpa mengubah kode.</li>
              <li>• Sub-path didukung dengan <code>HM_WEB_ROOT_PATH</code> serta build <code>VITE_BASE_PATH</code>.</li>
              <li>• Frontend memakai path relatif; tidak ada URL backend yang di-hardcode.</li>
              <li>• Dashboard tidak mengubah firewall, DNS, tunnel, atau konfigurasi reverse proxy.</li>
            </ul>
          </SectionCard>
        </>
      )}

      <SectionCard
        title="Token akses dashboard"
        description="Disimpan hanya di sessionStorage browser ini dan dikirim sebagai header Authorization"
      >
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            type={showToken ? "text" : "password"}
            value={token}
            onChange={(event) => setTokenValue(event.target.value)}
            placeholder={data?.web.auth_enabled ? "Token diperlukan untuk mengakses API" : "Opsional (server tidak meminta token)"}
            className="input flex-1 font-mono text-xs"
            autoComplete="off"
            spellCheck={false}
          />
          <div className="flex gap-2">
            <button type="button" className="btn" onClick={() => setShowToken((value) => !value)}>
              {showToken ? "Sembunyikan" : "Tampilkan"}
            </button>
            <button type="button" className="btn btn-primary" onClick={saveToken}>
              Simpan
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => {
                setTokenValue("");
                setToken("");
                pushToast("info", "Token dihapus dari sesi.");
                settings.refresh();
              }}
            >
              Hapus
            </button>
          </div>
        </div>
        <p className="mt-2 text-[11px] leading-relaxed text-zinc-600">
          Server saat ini {data ? (data.web.auth_enabled ? "mewajibkan token" : "tidak mewajibkan token (cocok untuk LAN)") : "tidak dapat dibaca — jika API menolak akses, isi token di sini"}.
          Untuk akses internet, isi <code>HM_WEB_AUTH_TOKEN</code> di <code>web/config/web.env</code> dan tempatkan
          dashboard di belakang reverse proxy.
        </p>
      </SectionCard>
    </div>
  );
}
