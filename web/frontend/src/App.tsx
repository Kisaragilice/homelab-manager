import { api } from "./lib/api";
import { usePolling } from "./lib/usePolling";
import { useRoute } from "./lib/router";
import { Layout } from "./components/Layout";
import { Toaster } from "./components/Toaster";
import { OverviewPage } from "./pages/OverviewPage";
import { UpdatesPage } from "./pages/UpdatesPage";
import { BackupsPage } from "./pages/BackupsPage";
import { LogsPage } from "./pages/LogsPage";
import { SchedulerPage } from "./pages/SchedulerPage";
import { SettingsPage } from "./pages/SettingsPage";
import type { Health, SettingsInfo } from "./lib/types";

export default function App() {
  const [route, navigate] = useRoute();
  const health = usePolling<Health>("health", api.health, 15000);
  const settings = usePolling<SettingsInfo>("settings", api.settings, 60000);

  const timezone = settings.data?.timezone ?? "Asia/Jakarta";
  const pollMs = settings.data?.web.poll_ms ?? 10000;
  const online = health.data?.status === "ok" && !health.error;

  let page;
  switch (route) {
    case "/updates":
      page = <UpdatesPage />;
      break;
    case "/backups":
      page = <BackupsPage />;
      break;
    case "/logs":
      page = <LogsPage />;
      break;
    case "/scheduler":
      page = <SchedulerPage />;
      break;
    case "/settings":
      page = <SettingsPage />;
      break;
    case "/":
      page = <OverviewPage pollMs={Math.max(pollMs, 5000)} />;
      break;
    default:
      page = (
        <div className="card card-pad text-center">
          <p className="text-sm text-zinc-400">Halaman tidak ditemukan.</p>
          <button type="button" className="btn mt-4" onClick={() => navigate("/")}>
            Kembali ke Overview
          </button>
        </div>
      );
  }

  return (
    <>
      <Layout
        route={route}
        navigate={navigate}
        health={health.data}
        online={online}
        updatedAt={health.updatedAt}
        timezone={timezone}
      >
        {page}
      </Layout>
      <Toaster />
    </>
  );
}
