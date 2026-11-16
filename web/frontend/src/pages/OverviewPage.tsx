import { useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../lib/api";
import { usePolling } from "../lib/usePolling";
import { formatBytes, formatDuration, formatShortTime } from "../lib/format";
import type { History, SystemInfo } from "../lib/types";
import { Badge, EmptyState, ErrorState, KeyValue, LastUpdated, LoadingBlock, PageHeader, SectionCard, Stat, UsageBar } from "../components/ui";
import { Icon } from "../components/Icon";

const RANGES = [
  { key: "1h", label: "1 jam" },
  { key: "6h", label: "6 jam" },
  { key: "24h", label: "24 jam" },
] as const;

type RangeKey = (typeof RANGES)[number]["key"];

interface TooltipProps {
  active?: boolean;
  payload?: Array<{ value?: number; dataKey?: string; name?: string }>;
  label?: number;
}

function ChartTooltip({ active, payload, label }: TooltipProps) {
  if (!active || !payload?.length) return null;
  const cpu = payload.find((entry) => entry.dataKey === "cpu")?.value;
  const mem = payload.find((entry) => entry.dataKey === "mem")?.value;
  return (
    <div className="rounded-md border border-[#2c2d32] bg-[#121316] px-3 py-2 text-[11px] shadow-lg">
      <div className="mb-1 text-zinc-500">{label ? formatShortTime(label) : ""} WIB</div>
      {cpu != null && <div className="text-emerald-300">CPU {cpu.toFixed(1)}%</div>}
      {mem != null && <div className="text-sky-300">RAM {mem.toFixed(1)}%</div>}
    </div>
  );
}

function UsageChart({
  data,
  dataKey,
  color,
  title,
  current,
}: {
  data: Array<{ t: number; cpu: number; mem: number | null }>;
  dataKey: "cpu" | "mem";
  color: string;
  title: string;
  current: number | null;
}) {
  return (
    <div>
      <div className="mb-2 flex items-baseline justify-between">
        <span className="text-xs font-medium text-zinc-400">{title}</span>
        <span className="text-sm font-semibold text-zinc-200">
          {current == null ? "Tidak tersedia" : `${current.toFixed(1)}%`}
        </span>
      </div>
      <div className="h-40 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: -22 }}>
            <defs>
              <linearGradient id={`fill-${dataKey}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={color} stopOpacity={0.28} />
                <stop offset="100%" stopColor={color} stopOpacity={0.02} />
              </linearGradient>
            </defs>
            <CartesianGrid stroke="#1d1e23" strokeDasharray="3 3" vertical={false} />
            <XAxis
              dataKey="t"
              tickFormatter={(value: number) => formatShortTime(value)}
              tick={{ fill: "#5b5c63", fontSize: 10 }}
              axisLine={false}
              tickLine={false}
              minTickGap={40}
            />
            <YAxis
              domain={[0, 100]}
              tick={{ fill: "#5b5c63", fontSize: 10 }}
              axisLine={false}
              tickLine={false}
              width={40}
              tickFormatter={(value: number) => `${value}%`}
            />
            <Tooltip content={<ChartTooltip />} />
            <Area
              type="monotone"
              dataKey={dataKey}
              stroke={color}
              strokeWidth={1.6}
              fill={`url(#fill-${dataKey})`}
              isAnimationActive={false}
              dot={false}
              connectNulls
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export function OverviewPage({ pollMs }: { pollMs: number }) {
  const [range, setRange] = useState<RangeKey>("1h");
  const system = usePolling<SystemInfo>("system", api.system, pollMs);
  const history = usePolling<History>(`history-${range}`, () => api.history(range), Math.max(pollMs, 30000));

  const data = system.data;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Overview"
        subtitle={
          data
            ? `${data.hostname} · ${data.os.name} · kernel ${data.kernel.running}`
            : "Ringkasan kondisi server"
        }
        actions={
          <div className="flex items-center gap-3">
            <LastUpdated updatedAt={system.updatedAt} />
            <button type="button" onClick={system.refresh} className="btn" disabled={system.loading}>
              <Icon name="refresh" className={`h-3.5 w-3.5 ${system.loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        }
      />

      {system.error && (
        <ErrorState
          message={data ? `Data mungkin tidak terbaru: ${system.error}` : system.error}
          onRetry={system.refresh}
        />
      )}

      {!data && system.loading && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {Array.from({ length: 4 }).map((_, index) => (
              <div key={index} className="card p-5">
                <div className="skeleton h-3 w-16" />
                <div className="skeleton mt-3 h-7 w-24" />
                <div className="skeleton mt-3 h-1.5 w-full" />
              </div>
            ))}
          </div>
          <div className="card card-pad">
            <LoadingBlock rows={5} />
          </div>
        </div>
      )}

      {!data && !system.loading && !system.error && <EmptyState title="Data sistem tidak tersedia" />}

      {data && (
        <>
          {data.kernel.reboot_required && (
            <div className="flex items-start gap-3 rounded-lg border border-amber-500/25 bg-amber-500/5 px-4 py-3 text-sm text-amber-200">
              <Icon name="alert" className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
              <div>
                <p className="font-medium">Reboot diperlukan</p>
                <p className="mt-0.5 text-xs text-amber-200/70">
                  Kernel berjalan {data.kernel.running}, terpasang {data.kernel.installed}. Reboot dilakukan manual —
                  dashboard tidak pernah me-reboot server.
                </p>
              </div>
            </div>
          )}

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label="CPU" value={data.cpu.percent == null ? "—" : `${data.cpu.percent.toFixed(0)}%`} hint={`${data.cpu.cores ?? "—"} core · load ${data.cpu.load["1m"]?.toFixed(2) ?? "—"}`} icon="cpu">
              <UsageBar value={data.cpu.percent ?? 0} />
            </Stat>
            <Stat
              label="RAM"
              value={data.memory.percent == null ? "—" : `${data.memory.percent.toFixed(0)}%`}
              hint={`${formatBytes(data.memory.used)} / ${formatBytes(data.memory.total)}`}
              icon="server"
            >
              <UsageBar value={data.memory.percent ?? 0} />
            </Stat>
            <Stat
              label="Disk /"
              value={data.disk.percent == null ? "—" : `${data.disk.percent.toFixed(0)}%`}
              hint={`bebas ${formatBytes(data.disk.free)} dari ${formatBytes(data.disk.total)}`}
              icon="disk"
            >
              <UsageBar value={data.disk.percent ?? 0} />
            </Stat>
            <Stat label="Uptime" value={data.uptime.human ?? "—"} hint={data.uptime.boot_time ? `boot ${formatShortTime(Math.floor(new Date(data.uptime.boot_time).getTime() / 1000))} WIB` : "—"} icon="clock" />
          </div>

          <SectionCard
            title="Riwayat CPU & RAM"
            description={`Sampling ${history.data?.interval_seconds ?? 30} detik · retensi ${history.data?.retention_days ?? 7} hari`}
            actions={
              <div className="flex rounded-lg border border-[#2c2d32] p-0.5">
                {RANGES.map((item) => (
                  <button
                    key={item.key}
                    type="button"
                    onClick={() => setRange(item.key)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                      range === item.key ? "bg-[#22242a] text-zinc-100" : "text-zinc-500 hover:text-zinc-300"
                    }`}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            }
          >
            {history.error && <ErrorState message={history.error} onRetry={history.refresh} compact />}
            {!history.error && history.data && !history.data.available && (
              <EmptyState
                icon="activity"
                title="Riwayat belum tersedia"
                hint="Sampler baru berjalan. Grafik akan muncul setelah beberapa sampel terkumpul (sekitar 1 menit)."
              />
            )}
            {!history.error && history.data?.available && (
              <div className="space-y-6">
                <UsageChart
                  data={history.data.points}
                  dataKey="cpu"
                  color="#34d399"
                  title="CPU"
                  current={data.cpu.percent}
                />
                <UsageChart
                  data={history.data.points}
                  dataKey="mem"
                  color="#38bdf8"
                  title="RAM"
                  current={data.memory.percent}
                />
              </div>
            )}
            {!history.data && history.loading && <LoadingBlock rows={4} />}
          </SectionCard>

          <SectionCard title="Server" description="Informasi host dan kernel">
            <div className="space-y-0.5">
              <KeyValue label="Hostname" value={data.hostname} />
              <KeyValue label="Sistem operasi" value={data.os.name} />
              <KeyValue label="Kernel berjalan" value={<code>{data.kernel.running}</code>} />
              <KeyValue
                label="Kernel terpasang"
                value={
                  <span className="flex items-center gap-2">
                    <code>{data.kernel.installed ?? "—"}</code>
                    {data.kernel.reboot_required ? (
                      <Badge tone="warn">reboot</Badge>
                    ) : (
                      <Badge tone="ok">sama</Badge>
                    )}
                  </span>
                }
              />
              <KeyValue label="Uptime" value={formatDuration(data.uptime.seconds)} />
              <KeyValue label="Swap terpakai" value={formatBytes(data.memory.swap_used)} />
              <KeyValue
                label="Load average"
                value={`${data.cpu.load["1m"]?.toFixed(2) ?? "—"} / ${data.cpu.load["5m"]?.toFixed(2) ?? "—"} / ${data.cpu.load["15m"]?.toFixed(2) ?? "—"}`}
              />
            </div>
          </SectionCard>
        </>
      )}
    </div>
  );
}
