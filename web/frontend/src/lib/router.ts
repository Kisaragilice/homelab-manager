import { useEffect, useState } from "react";

const BASE = import.meta.env.BASE_URL.replace(/\/+$/, "");

export const NAV_ITEMS = [
  { path: "/", label: "Overview", icon: "overview" as const },
  { path: "/updates", label: "Updates", icon: "updates" as const },
  { path: "/backups", label: "Backups", icon: "backups" as const },
  { path: "/logs", label: "Logs", icon: "logs" as const },
  { path: "/scheduler", label: "Scheduler", icon: "scheduler" as const },
  { path: "/settings", label: "Settings", icon: "settings" as const },
];

function toRoute(pathname: string): string {
  let path = pathname;
  if (BASE && path.startsWith(BASE)) path = path.slice(BASE.length);
  if (!path.startsWith("/")) path = `/${path}`;
  return path === "/" ? "/" : path.replace(/\/+$/, "");
}

export function useRoute(): [string, (path: string) => void] {
  const [route, setRoute] = useState(() => toRoute(window.location.pathname));

  useEffect(() => {
    const onPop = () => setRoute(toRoute(window.location.pathname));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const navigate = (path: string) => {
    const target = `${BASE}${path === "/" ? "/" : path}`;
    window.history.pushState({}, "", target);
    setRoute(path);
    window.scrollTo({ top: 0 });
  };

  return [route, navigate];
}
