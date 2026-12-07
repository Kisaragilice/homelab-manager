# Homelab Manager — Web Dashboard

Dashboard web untuk sistem maintenance Arch Linux homelab di
`/home/server/homelab-manager`. Backend FastAPI menyajikan REST API dan hasil
build frontend React dari satu proses, tanpa Docker. Selain monitoring, dashboard
menyediakan pengelolaan backup (storage, retensi, unggah/unduh, hapus, restore)
dan editor jadwal systemd timer maintenance.

> **Status:** aplikasi terpasang dan teruji; unit
> `homelab-manager-web.service` sudah di-enable dan berjalan di latar belakang
> (otomatis aktif setelah reboot lewat `Linger=yes`).

---

## 1. Prinsip

- Dashboard **tidak** meng-upgrade paket, tidak mem-pull image, dan tidak
  me-restart container. Manajemen Docker tetap di Dockge.
- Aksi maintenance memakai perintah yang sudah ada dengan argumen tetap dan
  `shell=False`:
  - `bin/homelab-manager check arch`
  - `bin/homelab-manager check docker`
  - `bin/homelab-manager backup`
- Backup memakai mesin backup yang sudah ada. Dashboard hanya membaca arsip,
  menulis konfigurasi storage/retensi, menghapus arsip yang dipilih eksplisit,
  menerima unggahan tervalidasi, dan menjalankan restore dengan backup pengaman
  lebih dulu.
- Scheduler hanya mengubah timer milik Homelab Manager melalui drop-in
  `50-dashboard.conf`. Timer `dockge-sync-stacks` dan timer lain tidak pernah
  disentuh.
- Retensi hanya **menandai** arsip yang melebihi batas. Dashboard tidak menghapus
  otomatis; mesin backup yang sudah ada tetap memangkas pada backup berikutnya.
- Satu-satunya file log yang dibaca adalah `logs/manager.log`.
- Token Telegram, password, dan isi environment file tidak pernah dibaca untuk
  API maupun dikirim ke browser.
- Operasi file dibatasi ke direktori yang dikelola dan daftar storage yang
  diizinkan; frontend tidak pernah mengirim path bebas.
- Frontend memakai path relatif (`/api/...`) sehingga tidak terikat IP/domain
  dan aman di belakang reverse proxy, termasuk sub-path.

---

## 2. Struktur direktori

```text
web/
├── backend/
│   ├── .venv/                 # virtualenv lokal (tidak global)
│   ├── app/
│   │   ├── main.py            # FastAPI + static frontend
│   │   ├── __main__.py        # `python -m app`
│   │   ├── config.py          # environment + path
│   │   ├── schemas.py
│   │   ├── api/               # health, system, updates, backups, logs,
│   │   │                      # scheduler, settings, actions
│   │   └── services/          # checker, backup, transfer, restore, scheduler
│   └── requirements.txt
├── frontend/
│   ├── src/                   # React + TypeScript + Tailwind + Recharts
│   ├── dist/                  # hasil build (disajikan backend)
│   └── package.json
├── config/
│   ├── web.env                # konfigurasi deployment (600, tidak di-commit)
│   └── web.env.example
├── data/metrics.sqlite        # riwayat CPU/RAM (dibuat runtime)
├── data/restore/<job>/        # staging + report restore (dibuat runtime)
├── logs/                      # direktori runtime (disiapkan aplikasi)
└── README.md
```

`web/` sengaja **tidak** berisi `docker-compose.yml` agar tidak terdeteksi oleh
`dockge-sync-stacks`.

---

## 3. Prasyarat

| Komponen | Versi terpasang | Catatan |
|---|---|---|
| Python | 3.14.10 | `python3 -m venv` tersedia; pip sistem tidak ada |
| Node.js | 26.13.1 | hanya untuk build frontend |
| npm | 12.2.2 | dependency di `frontend/node_modules` |

Tidak ada dependency yang dipasang secara global (`pacman -S` tidak dipakai).

Dependency backend (venv): FastAPI 0.163.1, Uvicorn 0.54.0, Pydantic 2.14.3.
Dependency frontend: React 19, TypeScript 5.9, Vite 8, Tailwind CSS 4, Recharts 3.

---

## 4. Setup pertama

```bash
cd /home/server/homelab-manager/web/backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

cd /home/server/homelab-manager/web/frontend
npm install
npm run build          # menghasilkan web/frontend/dist
```

Konfigurasi deployment:

```bash
cd /home/server/homelab-manager/web/config
cp web.env.example web.env
chmod 600 web.env
$EDITOR web.env        # sesuaikan host/port bila perlu
```

---

## 5. Menjalankan backend (manual)

```bash
cd /home/server/homelab-manager/web/backend
.venv/bin/python -m app
```

Atau dengan override sementara tanpa mengubah file:

```bash
HM_WEB_HOST=127.0.0.1 HM_WEB_PORT=8090 .venv/bin/python -m app
```

Keluaran log tampil di terminal. Tekan `Ctrl+C` untuk berhenti.

Cek cepat:

```bash
curl -s http://127.0.0.1:8090/api/health
```

Buka `http://127.0.0.1:8090/`. Jika `dist/` belum ada, backend mengembalikan
HTTP 503 dengan pesan untuk menjalankan build frontend.

### Mode development frontend (opsional)

```bash
# terminal 1 — backend pada 8090
cd web/backend && .venv/bin/python -m app
# terminal 2 — Vite dev server pada 5173, proxy /api ke backend
cd web/frontend && npm run dev
```

Proxy dev memakai `VITE_DEV_API` (default `http://127.0.0.1:8090`) dan hanya
berlaku pada dev server; build produksi tetap memakai path relatif.

---

## 6. Mengatur host dan port

Semua pengaturan ada di `web/config/web.env` (dibaca juga oleh systemd
`EnvironmentFile=`). Variabel yang tersedia:

| Variabel | Default | Fungsi |
|---|---|---|
| `HM_WEB_HOST` | `0.0.0.0` | bind address (`127.0.0.1` untuk local-only) |
| `HM_WEB_PORT` | `8090` | port HTTP |
| `HM_WEB_WORKERS` | `1` | jumlah worker uvicorn |
| `HM_WEB_LOG_LEVEL` | `info` | level log uvicorn |
| `HM_WEB_FRONTEND_DIST` | `web/frontend/dist` | lokasi build frontend |
| `HM_WEB_POLL_MS` | `10000` | saran interval polling UI (ms) |
| `HM_WEB_METRICS_INTERVAL` | `30` | interval sampling CPU/RAM (detik) |
| `HM_WEB_METRICS_RETENTION_DAYS` | `7` | retensi riwayat metrik |
| `HM_WEB_TIMEOUT_CHECK` | `900` | timeout aksi check (detik) |
| `HM_WEB_TIMEOUT_BACKUP` | `3600` | timeout aksi backup (detik) |
| `HM_WEB_ACTION_COOLDOWN` | `60` | jeda minimal antar aksi sejenis (detik) |
| `HM_WEB_AUTH_TOKEN` | kosong | bearer token; **wajib untuk akses internet** |
| `HM_WEB_FORWARDED_ALLOW_IPS` | `127.0.0.1` | alamat proxy yang dipercaya untuk `X-Forwarded-*` |
| `HM_WEB_ROOT_PATH` | kosong | sub-path, misal `/dashboard` |
| `HM_WEB_BACKUP_ROOTS` | `backups/` manager | daftar direktori storage backup yang boleh dipakai (dipisah `:`) |
| `HM_WEB_UPLOAD_MAX_MB` | `512` | batas ukuran unggahan arsip backup |
| `HM_WEB_RESTORE_ROOT_PREFIX` | kosong | **khusus uji**; prefix pengalihan tujuan restore |

`HM_WEB_BACKUP_ROOTS` adalah allow-list. Storage yang dipilih harus berada di
dalam salah satu root tersebut, dan subdirektori hanya boleh berupa nama
sederhana (tanpa `..`, path absolut, atau karakter aneh). Untuk disk lain,
tambahkan path-nya di sini **dan** di `ReadWritePaths=` unit systemd. Pilihan
storage disimpan ke `config/manager.conf` pada `[backup] backup_root` tanpa
menghapus komentar atau mengubah permission file.

Tidak ada alamat IP yang di-hardcode di frontend maupun backend.

---

## 7. Mengakses dari LAN

1. Pastikan `HM_WEB_HOST=0.0.0.0` dan port (default `8090`) bebas.
2. Jalankan backend (manual atau lewat service).
3. Dari perangkat lain: `http://192.168.100.67:8090`
   (atau IP LAN/Tailscale server saat ini; cek dengan `ip -brief addr`).

Dashboard tidak mengubah firewall. Jika nanti firewall diaktifkan, izinkan port
tersebut secara manual di sisi Anda.

---

## 8. Menempatkan di belakang reverse proxy

Persyaratan:

- Proxy meneruskan ke `http://127.0.0.1:8090`.
- Set `HM_WEB_FORWARDED_ALLOW_IPS` ke alamat proxy (default `127.0.0.1`).
- Untuk akses internet, isi `HM_WEB_AUTH_TOKEN` (kuat, acak) lalu masukkan token
  tersebut di halaman **Settings → Token akses dashboard** pada browser.
- Dashboard tidak mengonfigurasi DNS, firewall, Cloudflare Tunnel, atau sertifikat.

Contoh **nginx** (subdomain, tanpa mengubah konfigurasi sistem apa pun):

```nginx
server {
    listen 80;
    server_name dashboard.example.com;

    location / {
        proxy_pass http://127.0.0.1:8090;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Contoh **Caddy**:

```caddy
dashboard.example.com {
    reverse_proxy 127.0.0.1:8090
}
```

### Sub-path

Jika dashboard dilayani di `https://example.com/dashboard/`:

1. Build frontend dengan base path:
   ```bash
   cd web/frontend
   VITE_BASE_PATH=/dashboard/ npm run build
   ```
2. Set `HM_WEB_ROOT_PATH=/dashboard` di `web.env`.
3. Di proxy, teruskan path tanpa prefix ke backend (mis. nginx
   `location /dashboard/ { proxy_pass http://127.0.0.1:8090/; }`).

Build default (`VITE_BASE_PATH` kosong) hanya cocok untuk root domain.

---

## 9. Systemd user service

Unit: `/home/server/homelab-manager/systemd/homelab-manager-web.service`
Tautan: `~/.config/systemd/user/homelab-manager-web.service`

Unit ini berjalan sebagai user `server` lewat `user@1000.service` (user unit
tidak memakai `User=`), dengan `NoNewPrivileges`, `PrivateTmp`,
`ProtectSystem=strict`, `ProtectHome=read-only`, dan `ReadWritePaths` terbatas
pada direktori manager.

`ReadWritePaths` saat ini mencakup direktori manager, direktori drop-in systemd
user (`~/.config/systemd/user`), serta direktori project yang menjadi tujuan
restore. Jika storage backup baru berada di luar daftar tersebut, tambahkan
path-nya ke unit **dan** ke `HM_WEB_BACKUP_ROOTS`, lalu jalankan
`systemctl --user daemon-reload`. Tanpa itu, unggah/hapus/restore akan gagal
dengan error permission meskipun konfigurasi dashboard benar.

**Kondisi saat ini:** `UnitFileState=enabled`, berjalan sebagai
`homelab-manager-web.service`, dan `Linger=yes` untuk user `server` sehingga
service otomatis aktif lagi setelah reboot.

Aktifkan permanen dengan:

```bash
systemctl --user daemon-reload
systemctl --user enable --now homelab-manager-web.service
systemctl --user status homelab-manager-web.service
```

Matikan / nonaktifkan kembali:

```bash
systemctl --user disable --now homelab-manager-web.service
```

Mulai/stop sementara tanpa enable:

```bash
systemctl --user start homelab-manager-web.service
systemctl --user stop homelab-manager-web.service
```

Karena `Linger=yes` sudah aktif untuk user `server`, service yang di-enable akan
otomatis berjalan setelah reboot tanpa perlu login.

---

## 10. Melihat log

```bash
# log service (systemd)
journalctl --user -u homelab-manager-web.service -f

# 100 baris terakhir
journalctl --user -u homelab-manager-web.service -n 100 --no-pager

# log maintenance (ditampilkan juga di halaman Logs)
tail -f /home/server/homelab-manager/logs/manager.log
```

Aplikasi tidak menulis file log sendiri; saat dijalankan manual, log tampil di
terminal, dan saat lewat systemd masuk ke journal.

---

## 11. Menghentikan dashboard

- Manual: `Ctrl+C` di terminal.
- Service sementara: `systemctl --user stop homelab-manager-web.service`.
- Service permanen (tidak aktif setelah reboot):
  `systemctl --user disable --now homelab-manager-web.service`.
- Pastikan port bebas: `ss -tlnp | grep 8090`.

Menghentikan dashboard tidak memengaruhi timer maintenance, container, atau
backup. Untuk mematikan dashboard **dan** seluruh timer Homelab Manager, lihat
[README root §8](../README.md#8-systemd-timer).

---

## 12. Manajemen backup

Halaman **Backups** memakai arsip dan konfigurasi mesin backup yang sudah ada;
tidak ada mesin backup kedua.

### 12.1 Storage aktif

- Menampilkan storage aktif, total/terpakai/bebas, jumlah arsip, dan daftar
  storage yang diizinkan.
- Mengganti storage hanya menerima root dari `HM_WEB_BACKUP_ROOTS` atau
  subdirektori bernama sederhana di dalamnya. Path absolut, `..`, dan symlink
  keluar allow-list ditolak.
- Perubahan ditulis ke `config/manager.conf` `[backup] backup_root` dengan
  komentar dan mode file dipertahankan. Timer/backup berikutnya memakai lokasi
  baru; arsip lama tidak dipindahkan.

### 12.2 Retensi

- `keep_daily`, `keep_weekly`, dan `weekly_day` dapat diubah dari dashboard.
- Arsip di atas batas hanya **ditandai** "over-retention" di UI. Dashboard tidak
  menghapus otomatis.
- Mesin backup yang ada tetap memangkas arsip berlebih pada backup berikutnya.
  UI menampilkan peringatan ini sebelum menyimpan.

### 12.3 Unduh, unggah, dan hapus

- Unduh memakai tiket sekali pakai berumur pendek dan respons streaming; URL
  tiket tidak dapat dipakai ulang.
- Unggah hanya menerima `backup-*.tar.zst`, dengan validasi ukuran, integritas
  zstd, struktur tar, path traversal, symlink/device, dan batas dekompresi.
  Setelah valid, arsip disimpan di `<storage-aktif>/daily` dan sidecar SHA256
  dibuat. Nama yang sudah ada hanya ditimpa bila dikonfirmasi eksplisit.
- Hapus memerlukan konfirmasi nama **dan** ukuran arsip. Sidecar `.sha256` ikut
  dihapus. Setiap aksi dicatat di audit log aplikasi.

### 12.4 Restore

1. **Pratinjau** membaca manifest dan menampilkan komponen (compose, env,
   Dockge, sources, Crafty, database), jumlah file, serta berapa tujuan yang
   sudah ada. Isi `.env`/secret tidak ditampilkan.
2. **Validasi** memeriksa integritas zstd/tar, struktur arsip, path absolut,
   `..`, symlink, device, dan tujuan di luar `/home/server`.
3. **Backup pengaman** dijalankan lebih dulu memakai
   `bin/homelab-manager backup`. Jika gagal, restore dibatalkan.
4. **Ekstraksi** dilakukan bertahap ke `web/data/restore/<job>/`, lalu file
   diterapkan satu per satu secara atomik ke tujuan.
5. **Database** hanya dipulihkan bila opsi database dicentang terpisah.
6. **Hasil** ditampilkan per komponen; kegagalan dilaporkan sebagai gagal, bukan
   sukses palsu. Report tersimpan di direktori job.

Restore menimpa file tujuan. Baca peringatan di UI dan pastikan backup pengaman
berhasil sebelum melanjutkan.

---

## 13. Scheduler

Halaman **Scheduler** menampilkan empat timer milik Homelab Manager:

| Key | Unit |
|---|---|
| `arch` | `homelab-manager-arch.timer` |
| `docker` | `homelab-manager-docker.timer` |
| `backup` | `homelab-manager-backup.timer` |
| `report` | `homelab-manager-report.timer` |

- Jadwal dapat diubah ke harian atau mingguan (dengan pilihan hari) dan jam
  `HH:MM`. Timezone mengikuti timezone sistem maintenance dan **tidak** diubah
  dashboard.
- Sebelum menyimpan, UI menampilkan pratinjau `OnCalendar` dan ringkasan jadwal
  baru untuk dikonfirmasi.
- Perubahan ditulis sebagai drop-in
  `~/.config/systemd/user/<unit>.d/50-dashboard.conf` yang mereset
  `OnCalendar=` lalu mengisi nilai baru. Unit dasar tidak diubah.
- Setelah menulis, dashboard menjalankan `systemctl --user daemon-reload` dan
  me-restart timer bila sedang aktif.
- Setiap timer dapat di-enable/disable dari UI.
- Hanya empat key di atas yang diterima. `dockge-sync-stacks` dan timer lain
  tidak pernah disentuh.

---

## 14. API

| Method | Path | Keterangan |
|---|---|---|
| GET | `/api/health` | status app, versi, build frontend |
| GET | `/api/system` | host, OS, kernel, CPU, RAM, disk, uptime |
| GET | `/api/system/history?range=1h\|6h\|24h` | riwayat CPU/RAM |
| GET | `/api/updates` | hasil checker Arch & Docker dari `state.json` |
| GET | `/api/backups` | arsip + verifikasi SHA256 + retensi + penanda over-retention |
| GET | `/api/backups/storage` | storage aktif, kapasitas, daftar allow-list |
| POST | `/api/backups/storage` | body `root`, `subdir`, `confirm` |
| POST | `/api/backups/retention` | body `keep_daily`, `keep_weekly`, `weekly_day`, `confirm` |
| POST | `/api/backups/delete` | body `kind`, `name`, `confirm_name`, `confirm_size`, `confirm` |
| POST | `/api/backups/{kind}/{name}/download-ticket` | tiket unduh sekali pakai (120 detik) |
| GET | `/api/backups/download?ticket=...` | streaming arsip; dikecualikan dari bearer auth |
| POST | `/api/backups/upload?filename=...&confirm_overwrite=...` | body biner `application/octet-stream` |
| POST | `/api/backups/restore/preview` | body `kind`, `name`; manifest + risiko overwrite |
| POST | `/api/backups/restore` | body `token`, `confirm`, `restore_databases`, `acknowledge_overwrite` |
| GET | `/api/backups/restore/{job_id}/report` | report hasil restore |
| GET | `/api/logs` | `category`, `level`, `q`, `limit` (≤500), `offset` |
| GET | `/api/scheduler` | status 4 systemd user timer + jadwal terurai |
| POST | `/api/scheduler/{key}/preview` | body `frequency`, `time`, `weekday`; validasi + pratinjau |
| POST | `/api/scheduler/{key}/schedule` | body `frequency`, `time`, `weekday`, `confirm` |
| POST | `/api/scheduler/{key}/toggle` | body `enabled`, `confirm` |
| GET | `/api/settings` | konfigurasi aman (tanpa secret) |
| POST | `/api/actions/check-arch` | jalankan check Arch |
| POST | `/api/actions/check-docker` | jalankan check Docker |
| POST | `/api/actions/check-all` | check Arch lalu Docker |
| POST | `/api/actions/backup` | body `{"confirm": true}` wajib |
| GET | `/api/actions` | daftar job terakhir (in-memory) |
| GET | `/api/actions/{id}` | status + output job |

Aksi maintenance dibatasi: satu job pada satu waktu (409 bila masih berjalan),
cooldown 60 detik per jenis, dan timeout sesuai konfigurasi. Job restore memakai
registry dan lock yang sama, sehingga tidak berjalan bersamaan dengan aksi
maintenance lain serta tidak membuat runner kedua.

---

## 15. Keamanan & batasan

- Tidak ada endpoint membaca file arbitrer; path di-resolve dan dibatasi ke
  direktori yang dikelola.
- Log hanya dari `logs/manager.log`.
- Environment container, volume, dan mount tidak pernah dikirim.
- Hanya published port yang ditampilkan.
- Restore hanya menerima tujuan di bawah `/home/server`; entri arsip absolut,
  `..`, symlink, device, atau struktur tak dikenal ditolak.
- Isi `.env`/secret tidak pernah ditampilkan di UI, API, maupun report.
- Tidak ada CORS; frontend same-origin.
- Header keamanan: CSP, `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`.
- Tanpa `HM_WEB_AUTH_TOKEN`, API terbuka bagi siapa pun yang bisa menjangkau
  port tersebut. Ini cocok untuk LAN tepercaya, **tidak** untuk internet.
  Endpoint unduh memakai tiket sekali pakai agar tautan stream tetap bekerja
  tanpa membocorkan bearer token.
- Dashboard tidak menyentuh firewall, Cloudflare Tunnel, Dockge config, volume
  Docker, timezone sistem, atau timer milik aplikasi lain.
- Dashboard tidak meng-upgrade paket dan tidak mem-pull image.

---

## 16. Troubleshooting

| Gejala | Penyebab / solusi |
|---|---|
| Halaman 503 "Frontend build not found" | Jalankan `npm run build` di `web/frontend` |
| `ModuleNotFoundError: fastapi` | Gunakan `.venv/bin/python`, bukan `python3` global |
| Port sudah dipakai | Ubah `HM_WEB_PORT` atau hentikan proses lain |
| Halaman Scheduler kosong | `systemctl --user` tidak dapat dihubungi; jalankan sebagai user `server` dengan `XDG_RUNTIME_DIR` aktif |
| API 401 | `HM_WEB_AUTH_TOKEN` aktif; isi token di halaman Settings |
| Aksi 409 | Masih ada job berjalan; tunggu hingga selesai |
| Aksi 429 | Cooldown 60 detik belum lewat |
| Unggah/hapus/restore gagal permission | Tambahkan path ke `ReadWritePaths=` unit, `daemon-reload`, lalu restart service |
| Storage baru tidak muncul | Pastikan path ada di `HM_WEB_BACKUP_ROOTS` dan dapat ditulis user `server` |
| Restore berhenti di backup pengaman | Perbaiki penyebab gagal backup; restore sengaja tidak dilanjutkan |
| Jadwal tidak berubah | Cek `systemctl --user cat <unit>.d/50-dashboard.conf` dan status timer |
| Unduh 404 | Tiket sudah dipakai/kedaluwarsa; muat ulang daftar dan minta tiket baru |
