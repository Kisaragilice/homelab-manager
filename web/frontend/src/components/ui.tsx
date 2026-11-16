import type { ReactNode } from "react";
import { Icon, type IconName } from "./Icon";
import { formatTime, tzLabel } from "../lib/format";

export function Badge({
  tone = "muted",
  children,
  dot = false,
}: {
  tone?: "ok" | "warn" | "error" | "muted" | "info";
  children: ReactNode;
  dot?: boolean;
}) {
  const toneClass = {
    ok: "badge-ok",
    warn: "badge-warn",
    error: "badge-error",
    muted: "badge-muted",
    info: "badge-info",
  }[tone];
  return (
    <span className={`badge ${toneClass}`}>
      {dot && <span className="h-1.5 w-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}

export function UsageBar({ value, tone }: { value: number; tone?: "ok" | "warn" | "error" }) {
  const safe = Number.isFinite(value) ? Math.max(0, Math.min(100, value)) : 0;
  const resolved = tone ?? (safe >= 90 ? "error" : safe >= 70 ? "warn" : "ok");
  const color = {
    ok: "bg-emerald-400/80",
    warn: "bg-amber-400/80",
    error: "bg-red-400/80",
  }[resolved];
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#22242a]">
      <div className={`h-full rounded-full ${color} transition-all duration-500`} style={{ width: `${safe}%` }} />
    </div>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-zinc-100 sm:text-2xl">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-zinc-500">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function SectionCard({
  title,
  description,
  actions,
  children,
  className = "",
}: {
  title?: string;
  description?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="flex flex-col gap-2 border-b border-[#1b1c20] px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            {title && <h2 className="text-sm font-semibold text-zinc-200">{title}</h2>}
            {description && <p className="mt-0.5 text-xs text-zinc-500">{description}</p>}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

export function LastUpdated({
  updatedAt,
  timezone = "Asia/Jakarta",
  label = "Diperbarui",
}: {
  updatedAt: number | null;
  timezone?: string;
  label?: string;
}) {
  if (!updatedAt) return null;
  return (
    <span className="text-xs text-zinc-500">
      {label} {formatTime(new Date(updatedAt).toISOString(), timezone)} {tzLabel(timezone)}
    </span>
  );
}

export function EmptyState({
  icon = "info",
  title,
  hint,
}: {
  icon?: IconName;
  title: string;
  hint?: string;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-[#2a2b30] px-6 py-12 text-center">
      <Icon name={icon} className="h-6 w-6 text-zinc-600" />
      <p className="text-sm font-medium text-zinc-400">{title}</p>
      {hint && <p className="max-w-md text-xs leading-relaxed text-zinc-600">{hint}</p>}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
  compact = false,
}: {
  message: string;
  onRetry?: () => void;
  compact?: boolean;
}) {
  return (
    <div
      className={`flex flex-col items-start gap-3 rounded-lg border border-red-500/25 bg-red-500/5 px-4 py-3 text-sm text-red-200 ${
        compact ? "" : "sm:flex-row sm:items-center sm:justify-between"
      }`}
    >
      <div className="flex items-start gap-2.5">
        <Icon name="alert" className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
        <span className="leading-relaxed">{message}</span>
      </div>
      {onRetry && (
        <button type="button" onClick={onRetry} className="btn shrink-0">
          <Icon name="refresh" className="h-3.5 w-3.5" /> Coba lagi
        </button>
      )}
    </div>
  );
}

export function LoadingBlock({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-3" aria-busy="true" aria-label="Memuat data">
      {Array.from({ length: rows }).map((_, index) => (
        <div key={index} className="skeleton h-10 w-full" />
      ))}
    </div>
  );
}

export function Stat({
  label,
  value,
  hint,
  icon,
  children,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  icon?: IconName;
  children?: ReactNode;
}) {
  return (
    <div className="card p-4 sm:p-5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium uppercase tracking-wide text-zinc-500">{label}</span>
        {icon && <Icon name={icon} className="h-4 w-4 text-zinc-600" />}
      </div>
      <div className="mt-2 text-2xl font-semibold tracking-tight text-zinc-100">{value}</div>
      {hint && <div className="mt-1 text-xs text-zinc-500">{hint}</div>}
      {children && <div className="mt-3">{children}</div>}
    </div>
  );
}

export function KeyValue({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-[#1b1c20] py-2.5 last:border-0">
      <span className="text-xs text-zinc-500">{label}</span>
      <span className="text-right text-xs font-medium text-zinc-300">{value}</span>
    </div>
  );
}
