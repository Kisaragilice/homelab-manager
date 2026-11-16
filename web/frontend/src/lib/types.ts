export interface Health {
  status: string;
  version: string;
  time: string;
  app_uptime_seconds: number;
  state_file: boolean;
  frontend_built: boolean;
  auth_enabled: boolean;
  mode: string;
}

export interface SystemInfo {
  hostname: string;
  os: { name: string; id: string | null; version: string | null };
  kernel: { running: string; installed: string | null; reboot_required: boolean | null };
  cpu: { percent: number | null; cores: number | null; load: { "1m": number | null; "5m": number | null; "15m": number | null } };
  memory: {
    total: number | null;
    used: number | null;
    available: number | null;
    percent: number | null;
    swap_total: number | null;
    swap_used: number | null;
  };
  disk: { total: number | null; used: number | null; free: number | null; percent: number | null };
  uptime: { seconds: number | null; human: string | null; boot_time: string | null };
  collected_at: string;
}

export interface HistoryPoint {
  t: number;
  cpu: number;
  mem: number | null;
  mem_used: number;
  mem_total: number;
  samples: number;
}

export interface History {
  range: string;
  bucket_seconds: number;
  interval_seconds: number;
  retention_days: number;
  available: boolean;
  reason: string | null;
  points: HistoryPoint[];
}

export interface ArchUpdate {
  name: string;
  old?: string;
  new?: string;
}

export interface DockerUpdate {
  image: string;
  project?: string;
  tag?: string;
  containers?: string;
  local_digest?: string;
  remote_digest?: string;
}

export interface UpdatesInfo {
  arch: {
    checked_at: string | null;
    last_success_at: string | null;
    ok: boolean;
    status: string;
    official_count: number;
    aur_count: number;
    official: ArchUpdate[];
    aur: ArchUpdate[];
    errors: string[];
    error: string | null;
  };
  docker: {
    checked_at: string | null;
    last_success_at: string | null;
    ok: boolean;
    status: string;
    update_count: number;
    updates: DockerUpdate[];
    up_to_date: { image: string; project?: string; tag?: string }[];
    up_to_date_count: number;
    skipped: { image: string; reason?: string }[];
    skipped_count: number;
    errors: string[];
    error: string | null;
  };
  state_error: string | null;
}

export interface BackupItem {
  name: string;
  kind: "daily" | "weekly";
  size: number;
  size_human: string;
  created_at: string;
  hardlinked: boolean;
  over_retention: boolean;
  sha256: {
    status: "verified" | "mismatch" | "missing_sidecar" | "invalid_sidecar" | "error";
    expected?: string;
    actual?: string;
    error?: string;
  };
}

export interface BackupsInfo {
  latest: BackupItem | null;
  history: BackupItem[];
  counts: { daily: number; weekly: number; total: number; over_retention: number };
  retention: { daily: number; weekly: number; weekly_day: string; over_daily: number; over_weekly: number };
  verification: { verified: number; mismatch: number; missing: number; error: number };
  total_size: number;
  total_size_human: string;
  local_only: boolean;
  warning: string;
  root: string;
  last_run: {
    started_at: string | null;
    finished_at: string | null;
    ok: boolean | null;
    archive: string | null;
    size: number | null;
    size_human: string | null;
    duration_seconds: number | null;
    entries: number | null;
    error: string | null;
    warnings: string[];
    databases: Record<string, { ok: boolean; file?: string; bytes?: number }>;
  };
}

export interface DiskUsage {
  total: number | null;
  used: number | null;
  free: number | null;
  percent: number | null;
}

export interface StorageRoot {
  path: string;
  label: string;
  exists: boolean;
  writable: boolean;
  active: boolean;
  disk: DiskUsage;
}

export interface StorageInfo {
  root: string;
  root_config_value: string;
  inside_project: boolean;
  exists: boolean;
  writable: boolean;
  allowed: boolean;
  managed_by_allowlist: boolean;
  disk: DiskUsage;
  backup_bytes: number;
  backup_bytes_human: string;
  allowed_roots: StorageRoot[];
  upload_max_mb: number;
  note: string;
}

export interface RestoreComponent {
  key: string;
  label: string;
  count: number | null;
  targets: string[];
  note: string;
  databases?: Record<string, { ok: boolean; file: string | null }>;
}

export interface RestorePreview {
  token: string;
  kind: string;
  name: string;
  size: number;
  size_human: string;
  verified: string;
  archive: {
    entries: number;
    files: number;
    compressed_human: string;
    uncompressed_human: string;
    created_at: string | null;
    hostname: string | null;
    top_level: string[];
  };
  manifest: {
    created_at: string | null;
    hostname: string | null;
    kernel: string | null;
    compose_files: string[];
    databases: Record<string, { ok: boolean; file: string | null; bytes?: number; error?: string }>;
    warnings: string[];
    options: Record<string, boolean>;
  } | null;
  components: RestoreComponent[];
  existing_targets: string[];
  existing_count: number;
  overwrite_risk: boolean;
  requires_overwrite_ack: boolean;
  databases_available: boolean;
  root_prefix: string;
  warnings: string[];
  expires_in: number;
}

export interface RestoreReport {
  ok: boolean;
  kind: string;
  name: string;
  finished_at: string;
  error?: string;
  safety_backup?: string | null;
  applied_files: number;
  applied: string[];
  databases: Record<string, { ok: boolean; error?: string; lines?: number }>;
  root_prefix: string;
  note?: string;
}

export interface LogEntry {
  timestamp: string;
  time: string;
  tz: string;
  level: "info" | "warn" | "error";
  category: "arch" | "docker" | "backup" | "report" | "telegram" | "system";
  message: string;
}

export interface LogsInfo {
  items: LogEntry[];
  total: number;
  offset: number;
  limit: number;
  returned: number;
  counts: Record<string, number>;
  level_counts: Record<string, number>;
  source: string;
  error: string | null;
  available: boolean;
}

export interface TimerInfo {
  key: string;
  unit: string;
  service: string;
  label: string;
  description: string;
  active: boolean;
  active_state: string;
  enabled: boolean;
  enabled_state: string;
  persistent: boolean;
  schedule: string | null;
  parsed: { frequency: "daily" | "weekly" | null; time: string | null; weekday: string | null };
  last_trigger: number | null;
  last_trigger_iso: string | null;
  next_trigger: number | null;
  next_trigger_iso: string | null;
  next_trigger_in: number | null;
  service_state: string;
  last_result: string | null;
  last_exit_status: string | null;
  last_run_iso: string | null;
  editable: boolean;
  has_override: boolean;
  override_path: string;
}

export interface SchedulerInfo {
  timers: TimerInfo[];
  now: number;
  available: boolean;
  editable: boolean;
  allowed_units: string[];
  timezone: string;
  settings: { poll_ms: number };
}

export interface SchedulePreview {
  key: string;
  unit: string;
  label: string;
  current: string | null;
  current_parsed: { frequency: "daily" | "weekly" | null; time: string | null; weekday: string | null };
  proposed: {
    frequency: "daily" | "weekly";
    time: string;
    weekday: string | null;
    calendar: string;
    timezone: string;
    summary: string;
    note: string;
  };
  dropin: string;
  confirmation: string;
}

export interface SettingsInfo {
  read_only: boolean;
  server_name: string;
  timezone: string;
  checks: {
    arch_enabled: boolean;
    aur_enabled: boolean;
    sync_timeout_seconds: number;
    docker_enabled: boolean;
    docker_timeout_seconds: number;
  };
  backup: {
    keep_daily: number;
    keep_weekly: number;
    weekly_day: string;
    min_free_gb: number;
    local_only: boolean;
  };
  notify: { notify_no_updates: boolean; repeat_hours: number; failure_repeat_minutes: number };
  telegram: {
    configured: boolean;
    env_file_present: boolean;
    delivery_works: boolean;
    delivered_events: number;
    last_delivery: string | null;
    recent_errors: number;
    last_error: { at?: string; key?: string; error?: string } | null;
  };
  web: {
    bind_host: string;
    port: number;
    root_path: string;
    poll_ms: number;
    metrics_interval_seconds: number;
    metrics_retention_days: number;
    auth_enabled: boolean;
    version: string;
  };
}

export interface Job {
  id: string;
  kind: string;
  label: string;
  status: "queued" | "running" | "success" | "failed" | "timeout";
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  exit_code: number | null;
  error: string | null;
  command: string;
  output: string[];
  truncated: boolean;
  duration_seconds: number | null;
}
