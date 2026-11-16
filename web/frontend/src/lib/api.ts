import type {
  BackupsInfo,
  Health,
  History,
  Job,
  LogsInfo,
  RestorePreview,
  RestoreReport,
  SchedulePreview,
  SchedulerInfo,
  SettingsInfo,
  StorageInfo,
  SystemInfo,
  UpdatesInfo,
} from "./types";

const ROOT = import.meta.env.BASE_URL.replace(/\/+$/, "");
export const API_BASE = `${ROOT}/api`;

const TOKEN_KEY = "hm.web.token";

export function getToken(): string {
  try {
    return sessionStorage.getItem(TOKEN_KEY) ?? "";
  } catch {
    return "";
  }
}

export function setToken(token: string): void {
  try {
    if (token) sessionStorage.setItem(TOKEN_KEY, token);
    else sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage may be unavailable */
  }
}

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { ...init, headers, cache: "no-store" });
  } catch {
    throw new ApiError(0, "Tidak dapat menghubungi server dashboard.");
  }

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const payload = await response.json();
      if (payload && typeof payload.detail === "string") detail = payload.detail;
      else if (payload && Array.isArray(payload.detail)) detail = payload.detail[0]?.msg ?? detail;
    } catch {
      /* keep default */
    }
    if (response.status === 401) {
      detail = "Akses ditolak — isi token akses di halaman Settings.";
    }
    throw new ApiError(response.status, detail);
  }

  return (await response.json()) as T;
}

function post<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, { method: "POST", body: JSON.stringify(body) });
}

export const api = {
  health: () => request<Health>("/health"),
  system: () => request<SystemInfo>("/system"),
  history: (range: "1h" | "6h" | "24h") => request<History>(`/system/history?range=${range}`),
  updates: () => request<UpdatesInfo>("/updates"),
  backups: () => request<BackupsInfo>("/backups"),
  storage: () => request<StorageInfo>("/backups/storage"),
  setStorage: (root: string, subdir: string | null, confirm: boolean) =>
    post<{ root: string; config_value: string; previous: string; reload_note: string }>("/backups/storage", {
      root,
      subdir,
      confirm,
    }),
  setRetention: (keep_daily: number, keep_weekly: number, weekly_day: string | null, confirm: boolean) =>
    post<{ retention: BackupsInfo["retention"]; prune_note: string }>("/backups/retention", {
      keep_daily,
      keep_weekly,
      weekly_day,
      confirm,
    }),
  deleteBackup: (kind: string, name: string, confirm_name: string, confirm_size: number) =>
    post<{ deleted: string; kind: string; size: number; size_human: string }>("/backups/delete", {
      kind,
      name,
      confirm_name,
      confirm_size,
      confirm: true,
    }),
  downloadTicket: (kind: string, name: string) =>
    post<{ ticket: string; url: string; expires_in: number }>(
      `/backups/${encodeURIComponent(kind)}/${encodeURIComponent(name)}/download-ticket`,
      {},
    ),
  uploadBackup: (file: File, confirmOverwrite: boolean, onProgress?: (percent: number) => void) =>
    new Promise<{
      name: string;
      size: number;
      size_human: string;
      sha256: string;
      archive: { entries: number; files: number; created_at: string | null; hostname: string | null };
    }>((resolve, reject) => {
      const query = new URLSearchParams({ filename: file.name, confirm_overwrite: String(confirmOverwrite) });
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_BASE}/backups/upload?${query.toString()}`);
      const token = getToken();
      if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
      xhr.setRequestHeader("Content-Type", "application/octet-stream");
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && onProgress) onProgress(Math.round((event.loaded / event.total) * 100));
      };
      xhr.onerror = () => reject(new ApiError(0, "Tidak dapat menghubungi server dashboard."));
      xhr.onload = () => {
        let payload: unknown = null;
        try {
          payload = JSON.parse(xhr.responseText);
        } catch {
          /* not JSON */
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(payload as {
            name: string;
            size: number;
            size_human: string;
            sha256: string;
            archive: { entries: number; files: number; created_at: string | null; hostname: string | null };
          });
          return;
        }
        let detail = `HTTP ${xhr.status}`;
        if (payload && typeof (payload as { detail?: unknown }).detail === "string") {
          detail = (payload as { detail: string }).detail;
        }
        reject(new ApiError(xhr.status, detail));
      };
      xhr.send(file);
    }),
  restorePreview: (kind: string, name: string) => post<RestorePreview>("/backups/restore/preview", { kind, name }),
  startRestore: (token: string, restore_databases: boolean, acknowledge_overwrite: boolean) =>
    post<{ job: Job }>("/backups/restore", {
      token,
      confirm: true,
      restore_databases,
      acknowledge_overwrite,
    }),
  restoreReport: (jobId: string) => request<RestoreReport>(`/backups/restore/${jobId}/report`),
  logs: (params: { category?: string; level?: string; q?: string; limit?: number; offset?: number }) => {
    const search = new URLSearchParams();
    if (params.category) search.set("category", params.category);
    if (params.level) search.set("level", params.level);
    if (params.q) search.set("q", params.q);
    if (params.limit != null) search.set("limit", String(params.limit));
    if (params.offset != null) search.set("offset", String(params.offset));
    return request<LogsInfo>(`/logs?${search.toString()}`);
  },
  scheduler: () => request<SchedulerInfo>("/scheduler"),
  previewSchedule: (key: string, frequency: string, time: string, weekday: string | null) =>
    post<SchedulePreview>(`/scheduler/${key}/preview`, { frequency, time, weekday }),
  saveSchedule: (key: string, frequency: string, time: string, weekday: string | null) =>
    post<{ calendar: string; previous: string | null; proposed: SchedulePreview["proposed"]; restarted: boolean }>(
      `/scheduler/${key}/schedule`,
      { frequency, time, weekday, confirm: true },
    ),
  toggleTimer: (key: string, enabled: boolean) =>
    post<{ enabled: boolean; active: boolean; enabled_state: string; schedule: string | null }>(
      `/scheduler/${key}/toggle`,
      { enabled, confirm: true },
    ),
  settings: () => request<SettingsInfo>("/settings"),
  job: (id: string) => request<Job>(`/actions/${id}`),
  startAction: (kind: "check-arch" | "check-docker" | "check-all" | "backup", confirm = false) =>
    request<{ job: Job }>(`/actions/${kind}`, {
      method: "POST",
      body: JSON.stringify({ confirm }),
    }),
};
