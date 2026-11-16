import { useEffect, useState, type ReactNode } from "react";
import { Icon } from "./Icon";
import { NAV_ITEMS } from "../lib/router";
import { formatTime } from "../lib/format";
import type { Health } from "../lib/types";

function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-emerald-500/25 bg-emerald-500/10 text-emerald-300">
        <Icon name="activity" className="h-4 w-4" />
      </div>
      {!compact && (
        <div className="leading-tight">
          <div className="text-sm font-semibold text-zinc-100">Homelab Manager</div>
          <div className="text-[11px] text-zinc-500">Maintenance dashboard</div>
        </div>
      )}
    </div>
  );
}

function ConnectionBadge({ online }: { online: boolean }) {
  return (
    <div className="flex items-center gap-2">
      <span
        className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] font-medium ${
          online
            ? "border-emerald-500/25 bg-emerald-500/10 text-emerald-300"
            : "border-red-500/25 bg-red-500/10 text-red-300"
        }`}
      >
        <Icon name={online ? "wifi" : "wifi-off"} className="h-3 w-3" />
        {online ? "Online" : "Offline"}
      </span>
    </div>
  );
}

function NavList({
  route,
  navigate,
  onNavigate,
}: {
  route: string;
  navigate: (path: string) => void;
  onNavigate?: () => void;
}) {
  const groups = [
    { title: "Monitoring", items: NAV_ITEMS.slice(0, 5) },
    { title: "System", items: NAV_ITEMS.slice(5) },
  ];
  return (
    <nav className="space-y-5">
      {groups.map((group) => (
        <div key={group.title}>
          <p className="mb-1.5 px-3 text-[10px] font-semibold uppercase tracking-widest text-zinc-600">
            {group.title}
          </p>
          <div className="space-y-0.5">
            {group.items.map((item) => {
              const active = item.path === "/" ? route === "/" : route.startsWith(item.path);
              return (
                <button
                  key={item.path}
                  type="button"
                  onClick={() => {
                    navigate(item.path);
                    onNavigate?.();
                  }}
                  className={`nav-item w-full ${active ? "nav-item-active" : ""}`}
                  aria-current={active ? "page" : undefined}
                >
                  <Icon name={item.icon} className="h-4 w-4" />
                  {item.label}
                </button>
              );
            })}
          </div>
        </div>
      ))}
    </nav>
  );
}

export function Layout({
  children,
  route,
  navigate,
  health,
  online,
  updatedAt,
  timezone,
}: {
  children: ReactNode;
  route: string;
  navigate: (path: string) => void;
  health: Health | null;
  online: boolean;
  updatedAt: number | null;
  timezone: string;
}) {
  const [drawer, setDrawer] = useState(false);

  useEffect(() => {
    setDrawer(false);
  }, [route]);

  return (
    <div className="min-h-screen bg-[#0a0b0d]">
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 flex-col border-r border-[#1b1c20] bg-[#0d0e11] px-3 py-5 lg:flex">
        <div className="px-1">
          <Brand />
        </div>
        <div className="mt-7 flex-1 overflow-y-auto">
          <NavList route={route} navigate={navigate} />
        </div>
        <div className="space-y-2 border-t border-[#1b1c20] px-1 pt-3">
          <ConnectionBadge online={online} />
          <p className="text-[10px] text-zinc-600">
            v{health?.version ?? "—"} · dashboard
          </p>
        </div>
      </aside>

      {/* Mobile drawer */}
      {drawer && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/70" onClick={() => setDrawer(false)} aria-hidden="true" />
          <aside className="absolute inset-y-0 left-0 flex w-72 max-w-[85%] flex-col border-r border-[#26272b] bg-[#0d0e11] px-3 py-5 shadow-2xl">
            <div className="flex items-center justify-between px-1">
              <Brand />
              <button type="button" onClick={() => setDrawer(false)} aria-label="Tutup menu" className="text-zinc-500">
                <Icon name="close" />
              </button>
            </div>
            <div className="mt-7 flex-1 overflow-y-auto">
              <NavList route={route} navigate={navigate} onNavigate={() => setDrawer(false)} />
            </div>
            <div className="border-t border-[#1b1c20] px-1 pt-3">
              <ConnectionBadge online={online} />
            </div>
          </aside>
        </div>
      )}

      <div className="lg:pl-60">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-[#1b1c20] bg-[#0a0b0d]/90 px-4 backdrop-blur sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setDrawer(true)}
              className="rounded-lg border border-[#2c2d32] p-2 text-zinc-400 hover:text-zinc-200 lg:hidden"
              aria-label="Buka menu"
            >
              <Icon name="menu" className="h-4 w-4" />
            </button>
            <div className="lg:hidden">
              <Brand compact />
            </div>
            <div className="hidden items-center gap-2 text-xs text-zinc-500 lg:flex">
              <span className="font-medium text-zinc-300">{health?.status === "ok" ? "Terhubung" : "Tidak terhubung"}</span>
              <span className="text-zinc-700">/</span>
              <span>{formatTime(new Date().toISOString(), timezone)} WIB</span>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {updatedAt && (
              <span className="hidden text-[11px] text-zinc-600 sm:inline">
                data {formatTime(new Date(updatedAt).toISOString(), timezone)}
              </span>
            )}
            <span
              className={`h-2 w-2 rounded-full ${online ? "bg-emerald-400" : "bg-red-400"}`}
              title={online ? "Online" : "Offline"}
            />
            <span className="text-[11px] text-zinc-500 lg:hidden">{online ? "online" : "offline"}</span>
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl px-4 pb-24 pt-6 sm:px-6 lg:pb-12">{children}</main>
      </div>

      {/* Mobile bottom nav */}
      <nav className="fixed inset-x-0 bottom-0 z-30 border-t border-[#1b1c20] bg-[#0d0e11]/95 backdrop-blur lg:hidden">
        <div className="grid grid-cols-5">
          {[...NAV_ITEMS.slice(0, 4), { path: "__menu", label: "Menu", icon: "menu" as const }].map((item) => {
            const active = item.path === "/" ? route === "/" : route.startsWith(item.path);
            return (
              <button
                key={item.path}
                type="button"
                onClick={() => (item.path === "__menu" ? setDrawer(true) : navigate(item.path))}
                className={`flex flex-col items-center gap-1 py-2.5 text-[10px] font-medium ${
                  active && item.path !== "__menu" ? "text-emerald-300" : "text-zinc-500"
                }`}
              >
                <Icon name={item.icon} className="h-4 w-4" />
                {item.label}
              </button>
            );
          })}
        </div>
      </nav>
    </div>
  );
}
