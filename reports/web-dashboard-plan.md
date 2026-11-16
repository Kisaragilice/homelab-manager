# Web Dashboard — Laporan Audit & Rencana Implementasi (Phase 1)

Tanggal: 15 November 2026 (WIB)
Lokasi aplikasi rencana: `/home/server/homelab-manager/web/`
Status: **audit selesai, belum ada perubahan pada sistem maintenance atau project Docker.**

---

## 1. Ringkasan hasil audit

| Aspek | Temuan |
|---|---|
| Python | 3.14.10 (`/usr/bin/python3`) |
| pip system | **tidak ada** (`No module named pip`) — tapi `venv` tersedia dan mem-bootstrap pip 26.2.2 |
| FastAPI | belum terpasang; diuji di venv temp: `fastapi 0.163.1`, `uvicorn 0.54.0`, `pydantic 2.14.3` → **berjalan di Python 3.14** |
| Node.js | v26.13.1 (paket `nodejs 26.13.1-1`) |
| npm | 12.2.2; registry `https://registry.npmjs.org/` → HTTP 200 |
| Versi frontend terbaru | Vite 8.3.8, React 19.3.1, TypeScript 7.0.2, Tailwind 4.3.5, Recharts 3.10.1, `@vitejs/plugin-react` 6.3.0 |
| Disk | 102 GB bebas; perkiraan kebutuhan web (venv + node_modules + dist) < 500 MB |
| RAM | 6,2 GB available; service web idle ±80–120 MB |
| IP LAN | `enp2s0` → `192.168.100.67/24`, gateway `192.168.100.1` |
| IP lain | `tailscale0` → `100.97.2.2` (Tailscale aktif) |
| Port terpakai | 22, 4000, 5001, 5432, 5433, 7001, 7002, 9998, 9999, 33445, 53, 5355 |
| Port 8000/8080/8090 | **bebas** |
| Firewall | `nftables`, `iptables`, `ufw`, `firewalld` semuanya **inactive**; `nft`/`iptables` binary ada. Tidak akan diubah. |
| Reverse proxy | nginx/caddy **tidak terpasang** |
| Docker | 29.9.3, CLI read-only via grup `docker`; 11 running + 1 exited |
| Compose project | 7 running + 2 compose tersimpan (crafty, playitgg tidak berjalan) |
| Timer maintenance | **enabled + active** (arch, docker, backup, report). Brief menyebut nonaktif — kondisi aktual sudah aktif. Dashboard hanya menampilkan, tidak mengubah. |
| State | `state/state.json` skema: `arch`, `docker`, `backup`, `notifications`, `telegram_errors` |
| Log | `logs/manager.log` format `[YYYY-MM-DD HH:MM:SS WIB] pesan`; tanpa token/secret |
| Laporan | `homelab-manager report --json` sudah menyediakan data sistem terstruktur |
| Telegram | terkonfigurasi (token terisi); notifikasi sudah terkirim |
| Backup | 2 arsip harian + 2 hardlink mingguan, SHA256 sidecar tersedia |

### 1.1 Yang TIDAK akan diubah

- `bin/homelab-manager` dan seluruh `scripts/*` (checker, backup, report).
- `config/manager.conf`, `config/telegram.env`, `state/state.json` (hanya dibaca).
- `systemd/homelab-manager-{arch,docker,backup,report}.*`.
- Timer yang sudah aktif (tidak di-stop/disable/enable).
- `/home/server/homelab`, `/home/server/gubay`, `/home/server/dockge`, `/home/server/Tegar_p`.
- Docker daemon, Dockge, firewall, DNS, Cloudflare Tunnel, timezone.
- Tidak ada `pacman`, `docker pull`, restart/recreate container.

---

## 2. Arsitektur

```text
Browser (LAN / Tailscale / reverse proxy)
        │  HTTP (host/port dari env)
        ▼
FastAPI (uvicorn)  ──  menyajikan frontend statis (dist/) + REST /api/*
        │
        ├── baca state.json, manager.conf, manager.log, backups/
        ├── /proc (CPU, RAM, disk, uptime, kernel)
        ├── docker CLI (read-only: ps, inspect, compose ls, image inspect)
        ├── systemctl --user (read-only: timer/service status)
        └── subprocess allowlist → bin/homelab-manager check|backup
```

Prinsip:
- Backend satu-satunya yang menyentuh sistem; frontend hanya HTTP ke path relatif `/api`.
- Semua perintah yang dijalankan berasal dari **allowlist tetap** di backend.
- Tidak ada endpoint baca file bebas; log hanya dari `logs/manager.log`.
- Data secret tidak pernah dikirim (token/chat ID disamarkan, `.env` tidak dibaca).
- Frontend tidak memuat URL absolut/IP; base path API relatif → aman di belakang reverse proxy dan subpath.

---

## 3. Struktur direktori

```text
/home/server/homelab-manager/web/
├── backend/
│   ├── .venv/                     # virtualenv lokal (tidak global)
│   ├── app/
│   │   ├── __init__.py
│   │   ├── __main__.py            # entry: baca env, jalankan uvicorn
│   │   ├── main.py                # FastAPI app, static mount, SPA fallback
│   │   ├── config.py              # env + paths (tanpa secret)
│   │   ├── schemas.py             # model Pydantic
│   │   ├── api/
│   │   │   ├── health.py
│   │   │   ├── system.py
│   │   │   ├── docker.py
│   │   │   ├── updates.py
│   │   │   ├── backups.py
│   │   │   ├── logs.py
│   │   │   ├── scheduler.py
│   │   │   ├── settings.py
│   │   │   └── actions.py
│   │   └── services/
│   │       ├── manager.py         # baca config/state/report JSON
│   │       ├── metrics.py         # sampler /proc → SQLite
│   │       ├── docker_api.py      # CLI read-only
│   │       ├── logs_index.py      # parse manager.log
│   │       ├── scheduler.py       # systemctl --user
│   │       ├── backups.py         # daftar arsip + verifikasi SHA256
│   │       └── runner.py          # eksekusi allowlist + job registry
│   └── requirements.txt
├── frontend/
│   ├── src/{components,pages,lib}/
│   ├── public/
│   ├── index.html
│   ├── package.json
│   └── dist/                      # hasil build, disajikan backend
├── config/
│   └── web.env.example            # template konfigurasi deployment
├── data/                          # metrics.sqlite (dibuat saat runtime, 700)
├── logs/                          # log web (dibuat saat runtime, 700)
└── README.md
```

`web/` **tidak** berisi `docker-compose.yml` agar tidak terdeteksi Dockge
(`sync-stacks.sh` memindai `~` dan hanya mencari compose file).

---

## 4. Backend API

Semua respons JSON, timestamp ISO-8601 dengan zona `Asia/Jakarta` + epoch untuk grafik.

| Method | Path | Isi |
|---|---|---|
| GET | `/api/health` | status app, versi, waktu server, docker reachable, uptime app |
| GET | `/api/system` | hostname, OS, kernel (running/terpasang, reboot required), CPU %, RAM used/total, disk used/free, uptime, load, docker daemon, jumlah container running/stopped/exited |
| GET | `/api/system/history?range=1h\|6h\|24h` | seri CPU % dan RAM % (bucket otomatis) |
| GET | `/api/docker` | project → container: name, image, status, health, uptime, ports (hanya published), compose project. Tanpa env/mount/volume. |
| GET | `/api/updates` | state Arch (jumlah, daftar, AUR, last check, status, error) + state Docker (updates, up-to-date, skipped/unverified, errors, last check) |
| GET | `/api/backups` | daftar arsip daily/weekly: nama, waktu, ukuran, jenis, SHA256 status (verified/missing/mismatch), retensi, peringatan disk lokal |
| GET | `/api/logs` | query: `category` (arch/docker/backup/report/telegram/system), `level` (info/warn/error), `q`, `limit` (≤500), `offset`; hanya `logs/manager.log` |
| GET | `/api/scheduler` | 4 timer: active, enabled, last/next trigger, OnCalendar, service, hasil terakhir |
| GET | `/api/settings` | timezone, retensi backup, interval polling & sampling, jadwal timer, status Telegram (configured true/false + chat disamarkan), versi app, mode read-only |
| POST | `/api/actions/check-arch` | jalankan `homelab-manager check arch` → job |
| POST | `/api/actions/check-docker` | jalankan `homelab-manager check docker` → job |
| POST | `/api/actions/check-all` | jalankan keduanya berurutan dalam satu job |
| POST | `/api/actions/backup` | body `{ "confirm": true }`; tanpa confirm → 400 |
| GET | `/api/actions/{job_id}` | status job, exit code, output bertahap (max 200 baris terakhir), mulai/selesai |
| GET | `/api/actions` | daftar job terakhir (in-memory, max 20) |

### 4.1 Eksekusi perintah (allowlist)

```python
ALLOWED = {
  "check-arch":   ["/home/server/homelab-manager/bin/homelab-manager", "check", "arch"],
  "check-docker": ["/home/server/homelab-manager/bin/homelab-manager", "check", "docker"],
  "backup":       ["/home/server/homelab-manager/bin/homelab-manager", "backup"],
}
```
- `check-all` = dua job berurutan, bukan shell.
- `shell=False`, argumen tetap, tidak ada input pengguna yang masuk ke argv.
- Timeout per job (check 15 mnt, backup 60 mnt), output dibatasi.
- **Anti tumpang tindih**: lock per jenis aksi + lock global (backup vs check boleh paralel, dua backup tidak). `backup.py` sendiri sudah memakai `flock`.
- Rate limit sederhana: maksimal 1 job sejenis per 60 detik.
- Env subprocess: `PATH`, `HOME`, `TZ` tetap; tidak meneruskan env web ke child kecuali perlu.

### 4.2 Sumber data

| Data | Sumber | Catatan |
|---|---|---|
| CPU/RAM/disk/uptime | `/proc/stat`, `/proc/meminfo`, `statvfs`, `/proc/uptime` | tanpa `psutil` |
| Kernel/OS | `uname`, `/etc/os-release`, `pacman -Q linux` | read-only |
| Docker | `docker ps -a --format json`, `docker inspect`, `docker compose ls` | read-only |
| Update | `state/state.json` | hasil checker yang sudah ada |
| Backup | isi `backups/`, `.sha256`, state | verifikasi `sha256sum -c` di-cache per mtime |
| Log | `logs/manager.log` | parser level/kategori dari teks |
| Scheduler | `systemctl --user show <unit> -p ...` | 4 unit allowlist |

### 4.3 Riwayat CPU/RAM

- Sampler background (default **30 detik**, dapat diubah `HM_WEB_METRICS_INTERVAL`).
- CPU dihitung dari delta `/proc/stat` antar sampel (bukan rata-rata load).
- Disimpan di `web/data/metrics.sqlite` (stdlib `sqlite3`), retensi **7 hari** (pruning harian).
- API mengagregasi sesuai rentang: 1 jam (30 s), 6 jam (2 mnt), 24 jam (5 mnt).
- Tanpa data historis (baru start) → API mengembalikan `available: false` + alasan; UI menampilkan empty state, bukan angka palsu.

---

## 5. Frontend

- **Vite 8 + React 19 + TypeScript 7 + Tailwind 4 + Recharts 3**.
- Build statis ke `frontend/dist`, disajikan backend di `/` (SPA fallback).
- Dark theme default (neutral zinc/stone), border 1px halus, radius kecil, tanpa glassmorphism berlebihan.
- Layout: sidebar kiri di ≥1024 px; top bar + bottom nav (Overview, Docker, Updates, Backups) di mobile; halaman lain lewat menu "More".
- Halaman: Overview, Docker, Updates, Backups, Logs, Scheduler, Settings.
- State: loading skeleton, empty state, error banner dengan tombol Retry, indikator "Last updated HH:MM:SS WIB", badge online/offline (dari `/api/health`, polling 15 s).
- Polling: Overview 10 s, Docker 30 s, Updates 60 s, Backups 60 s, Scheduler 60 s; saat ada job aktif → 3 s. Semua nilai dapat dikonfigurasi backend (`/api/settings`) dan dihormati frontend.
- Konfirmasi modal untuk Run Backup (menyebut keterbatasan disk lokal) dan untuk Check All.
- Tombol aksi menampilkan progress log job (streaming via polling), lalu toast hasil + refresh data terkait.
- Tidak ada tombol delete/restart/stop/pull/prune.

---

## 6. Deployment & konfigurasi

File `web/config/web.env` (mode 600, tidak di-commit):

```ini
HM_WEB_HOST=0.0.0.0
HM_WEB_PORT=8090
HM_WEB_WORKERS=1
HM_WEB_METRICS_INTERVAL=30
HM_WEB_LOG_LEVEL=info
HM_WEB_FRONTEND_DIST=/home/server/homelab-manager/web/frontend/dist
# Opsional untuk akses online: aktifkan token akses
HM_WEB_AUTH_TOKEN=
# Header X-Forwarded-* hanya dipercaya dari alamat berikut
HM_WEB_FORWARDED_ALLOW_IPS=127.0.0.1
# Batas polling yang disarankan ke frontend (ms)
HM_WEB_POLL_MS=10000
```

- `web.env.example` disediakan sebagai template.
- Akses LAN: `http://192.168.100.67:8090`.
- Reverse proxy: uvicorn `proxy_headers=True` dengan `forwarded_allow_ips` terbatas; aplikasi memakai path relatif sehingga aman di subdomain maupun subpath (`/dashboard` didukung lewat `HM_WEB_ROOT_PATH`).
- Opsional `HM_WEB_AUTH_TOKEN`: bila diisi, semua POST aksi dan endpoint data memerlukan header `Authorization: Bearer` (frontend menyimpan token di `sessionStorage`, halaman Settings menyediakan input). Default kosong agar LAN mudah; **wajib diisi bila diekspos ke internet**.
- Dokumentasi contoh nginx/Caddy (tanpa memasang/mengubah konfigurasi sistem).

---

## 7. systemd web service (dibuat, TIDAK di-enable)

`systemd/homelab-manager-web.service`:

```ini
[Unit]
Description=Homelab Manager Web Dashboard
After=network-online.target docker.service
Wants=network-online.target

[Service]
Type=simple
User=server
Group=server
WorkingDirectory=/home/server/homelab-manager/web
EnvironmentFile=/home/server/homelab-manager/web/config/web.env
ExecStart=/home/server/homelab-manager/web/backend/.venv/bin/python -m app
Restart=on-failure
RestartSec=5
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=/home/server/homelab-manager
StateDirectory=  # tidak dipakai; data di web/data
```

- Berjalan sebagai `server`, tanpa root.
- `ReadWritePaths` hanya manager root (state/log/backup + data web).
- Unit disimpan di `systemd/`, symlink ke `~/.config/systemd/user/`, `daemon-reload`, **tanpa enable/start permanen** sampai disetujui.
- Untuk uji: dijalankan manual di foreground (`python -m app`) atau `systemctl --user start` sekali, lalu dihentikan.

---

## 8. Keamanan

- Tidak ada endpoint membaca file arbitrer; path di-resolve dan dibatasi ke direktori manager.
- Log hanya `logs/manager.log`; tidak menerima path.
- Secret: `telegram.env` tidak dibaca untuk API; status Telegram hanya boolean + chat disamarkan (2+2 karakter).
- Tidak mengembalikan env container, mount, atau isi `.env` project.
- Port mapping yang ditampilkan hanya published port (bukan internal/volume).
- Allowlist command; `shell=False`; validasi body Pydantic.
- CORS: tidak diaktifkan (frontend same-origin). Bila nanti dipisah, origin harus dikonfigurasi eksplisit.
- Rate limit aksi + job lock; ukuran respons log dibatasi.
- Header keamanan dasar: `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`, CSP untuk aset lokal.

---

## 9. Rencana pengujian (Phase 6)

| Uji | Cara |
|---|---|
| API health/system | `curl`, bandingkan dengan `homelab-manager status`/`/proc` |
| Riwayat CPU/RAM | tunggu 2 sampel, cek endpoint 1h |
| Docker listing | bandingkan dengan `docker ps -a`; pastikan tidak ada env/mount bocor |
| Updates | bandingkan dengan `state.json`; status 401/gagal tampil jelas |
| Backups | daftar + SHA256 verified; nomor/jumlah sama dengan `ls` |
| Scheduler | bandingkan `systemctl --user list-timers` |
| Logs | filter/pagination; tidak bisa path traversal (`../../etc/passwd` → 422/tidak ditemukan) |
| Aksi check | POST → job → output; state berubah; tidak ada paket/image berubah |
| Aksi backup | butuh `confirm`; uji double-submit → 409 |
| Secret redaction | grep respons untuk token/chat ID/password |
| Mobile | viewport 375/768/1440; layout tidak overflow |
| Config | ubah `HM_WEB_HOST/PORT` → bind berubah; `HM_WEB_ROOT_PATH` di belakang proxy |
| Systemd | unit lolos `systemd-analyze verify`; start manual sukses; tidak enable |

Verifikasi akhir juga mencatat: tidak ada container restart, tidak ada image pull, tidak ada paket berubah, tidak ada timer diubah, tidak ada firewall/tunnel diubah.

---

## 10. Risiko & mitigasi

| Risiko | Mitigasi |
|---|---|
| Dashboard memicu backup berulang | konfirmasi UI + rate limit 1/menit + lock + retensi 7/4 |
| Aksi panjang menggantung | timeout per job (check 15 mnt, backup 60 mnt) + status job |
| Dua proses backup bersamaan | lock web + `flock` internal `backup.py` |
| Dashboard terekspos tanpa auth | default LAN; `HM_WEB_AUTH_TOKEN` opsional dan didokumentasikan wajib untuk internet |
| Data historis membengkak | SQLite + retensi 7 hari + interval 30 s (≈ 20 rb baris/hari) |
| Web service mengganggu maintenance | hanya subprocess allowlist; tidak menulis ke script/config |
| Port bentrok | 8090 dicek bebas; dapat diubah via env |
| Node/Python global tercemar | venv lokal + `node_modules` lokal; tidak ada instalasi global |

---

## 11. Keputusan yang perlu disetujui

1. Port default **8090** dengan bind **0.0.0.0** (dapat diubah via env).
2. Dependency Python dipasang di `web/backend/.venv` (lokal, bukan global); dependency frontend di `web/frontend/node_modules` (lokal). Tidak ada `pacman -S`.
3. Riwayat CPU/RAM disimpan di SQLite (`web/data/metrics.sqlite`, retensi 7 hari, sampling 30 s).
4. Token akses opsional: default **kosong** (LAN), dapat diisi untuk akses online.
5. Service `homelab-manager-web.service` dibuat tetapi **tidak di-enable/start permanen** sampai disetujui.
