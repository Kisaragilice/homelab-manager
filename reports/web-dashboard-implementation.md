# Web Dashboard — Laporan Implementasi & Verifikasi

Tanggal: 15 November 2026 (WIB)
Lokasi: `/home/server/homelab-manager/web/`
Status: **implementasi selesai; unit systemd dibuat dan ditautkan, TIDAK di-enable, saat ini berhenti.**
Rencana: `reports/web-dashboard-plan.md`

---

## 1. Ringkasan

Dashboard web read-only di atas sistem maintenance yang sudah ada, tanpa Docker
dan tanpa mengubah script/config/state/timer/firewall/container.

| Komponen | Implementasi |
|---|---|
| Backend | Python 3.14 + FastAPI 0.163.1 + Pydantic 2.14.3 + Uvicorn 0.54.0, di `web/backend/.venv` |
| Frontend | React 19 + TypeScript 5.9 + Vite 8 + Tailwind CSS 4 + Recharts 3, build statis ke `web/frontend/dist` |
| Penyajian | FastAPI menyajikan `/api/*` dan SPA fallback dari `dist/` |
| Metrik | Sampler `/proc` (tanpa psutil) → SQLite `web/data/metrics.sqlite`, interval 30 s, retensi 7 hari |
| Aksi | Allowlist 3 perintah, `shell=False`, serialisasi job, cooldown, timeout |
| Service | `systemd/homelab-manager-web.service` (user unit `server`), `linked`, tidak di-enable |
| Konfigurasi | `web/config/web.env` (600) + `web.env.example` |

---

## 2. File yang dibuat

```text
web/
├── .gitignore
├── README.md
├── backend/
│   ├── requirements.txt
│   ├── .venv/                         # lokal, tidak global
│   └── app/
│       ├── __init__.py  __main__.py  main.py
│       ├── config.py  schemas.py
│       ├── api/
│       │   ├── health.py  system.py  docker.py  updates.py  backups.py
│       │   ├── logs.py  scheduler.py  settings.py  actions.py
│       │   └── __init__.py
│       └── services/
│           ├── commands.py  manager.py  metrics.py  system.py
│           ├── docker_api.py  updates.py  backups.py  logs_index.py
│           ├── scheduler_svc.py  settings_svc.py  runner.py
│           └── __init__.py
├── frontend/
│   ├── package.json  package-lock.json  tsconfig.json  vite.config.ts  index.html
│   ├── src/
│   │   ├── main.tsx  App.tsx  index.css
│   │   ├── lib/ (api, types, format, router, usePolling, useJob, toast)
│   │   ├── components/ (Layout, Icon, ui, ConfirmDialog, JobPanel, Toaster)
│   │   └── pages/ (Overview, Docker, Updates, Backups, Logs, Scheduler, Settings)
│   ├── node_modules/                  # lokal
│   └── dist/                          # hasil build
├── config/web.env  config/web.env.example
├── data/metrics.sqlite
└── logs/
```

Tambahan di luar `web/`:

- `systemd/homelab-manager-web.service` (baru)
- `~/.config/systemd/user/homelab-manager-web.service` → symlink ke unit di atas
- `reports/web-dashboard-implementation.md` (dokumen ini)

Tidak ada file maintenance lama yang diubah. `config/manager.conf`
(mtime 2026-11-14 16:43 UTC) dan `config/telegram.env` (2026-11-14 18:26 UTC)
tidak tersentuh.

---

## 3. Arsitektur

```text
Browser (LAN / Tailscale / reverse proxy)
   │  HTTP, path relatif /api
   ▼
FastAPI (uvicorn, 0.0.0.0:8090 default)
   ├── static frontend (dist/) + SPA fallback
   ├── baca: state/state.json, config/manager.conf (non-secret),
   │         logs/manager.log, backups/, /proc, /etc/os-release
   ├── docker CLI read-only: version, ps, inspect
   ├── systemctl --user show (4 unit allowlist)
   └── subprocess allowlist → bin/homelab-manager check|backup
```

- Frontend tidak memuat URL absolut; `API_BASE` diturunkan dari
  `import.meta.env.BASE_URL`, sehingga mendukung root maupun sub-path.
- Backend tidak menyimpan state bisnis sendiri selain riwayat metrik dan job
  in-memory.
- Tiket akses opsional `HM_WEB_AUTH_TOKEN` (Bearer) melindungi semua endpoint
  kecuali `/api/health`; UI tetap dapat dimuat untuk mengisi token.

---

## 4. Endpoint

| Method | Path | Diuji |
|---|---|---|
| GET | `/api/health` | 200 |
| GET | `/api/system` | 200 |
| GET | `/api/system/history?range=1h\|6h\|24h` | 200, 422 untuk range lain |
| GET | `/api/docker` | 200 |
| GET | `/api/updates` | 200 |
| GET | `/api/backups` | 200 |
| GET | `/api/logs` | 200; 422 untuk `limit`/`category` tidak valid |
| GET | `/api/scheduler` | 200 |
| GET | `/api/settings` | 200 |
| POST | `/api/actions/check-arch` | 202 → success |
| POST | `/api/actions/check-docker` | 202 |
| POST | `/api/actions/check-all` | 202 → success 13,1 s |
| POST | `/api/actions/backup` | 400 tanpa confirm; 202 + confirm → success |
| GET | `/api/actions`, `/api/actions/{id}` | 200 |

### Allowlist & pengamanan eksekusi

```python
"check-arch":   ["…/bin/homelab-manager", "check", "arch"]
"check-docker": ["…/bin/homelab-manager", "check", "docker"]
"backup":       ["…/bin/homelab-manager", "backup"]
# check-all = dua langkah berurutan dalam satu job
```

- `subprocess.Popen(argv, shell=False)`, env minimal (`PATH`, `HOME`, `USER`,
  `XDG_RUNTIME_DIR`, locale), `cwd` tetap, `start_new_session=True`.
- Tidak ada input request yang masuk ke argv, path, atau nama executable.
- Hanya satu job maintenance pada satu waktu (409), cooldown 60 s per jenis
  (429), timeout 15 menit (check) / 60 menit (backup), output dibatasi 400 baris.
- Backup memerlukan body `{"confirm": true}`; tanpa itu → 400.
- Tidak ada kode restart/stop/remove/pull/prune di seluruh backend.

---

## 5. Keamanan & redaksi

| Kontrol | Implementasi |
|---|---|
| File log | hanya `logs/manager.log`; parameter `q`/`category` tidak menerima path |
| Traversal | `/..%2f..%2fetc%2fpasswd` → SPA fallback, bukan file sistem |
| Secret | `telegram.env` tidak dibaca; status hanya cek keberadaan/ukuran file |
| Container | tanpa env, mount, volume; hanya published port |
| State | hanya field yang dibutuhkan; digest diperpendek di UI |
| Header | CSP (`default-src 'self'`), `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy` |
| CORS | tidak diaktifkan (same-origin) |
| Auth | Bearer token opsional; 401 tanpa/with wrong token, 200 dengan token benar |

Pemindaian respons `/api/settings|backups|updates|scheduler` tidak menemukan
token/chat ID. Satu-satunya kemunculan string `TELEGRAM_BOT_TOKEN` adalah teks
error historis di `state.json` ("… belum diisi"), bukan nilai rahasia.

Pemindaian bundle frontend tidak menemukan URL backend/IP hardcoded (hanya
tautan dokumentasi library di dalam dependency).

---

## 6. Halaman & UX

- **Overview**: hostname, OS, kernel berjalan/terpasang + status reboot, CPU,
  RAM, disk, uptime, load, Docker daemon + jumlah running/stopped/exited,
  grafik CPU/RAM dengan rentang 1 h / 6 h / 24 h.
- **Docker**: dikelompokkan per Compose project; nama, image, state, health,
  uptime, published port. Tanpa tombol aksi.
- **Updates**: Arch official + AUR, Docker update/up-to-date/tidak terverifikasi
  beserta alasan; tombol Check Arch / Check Docker / Check All (konfirmasi),
  progress job dan output.
- **Backups**: arsip terbaru, riwayat, jenis, ukuran, SHA256, hardlink, retensi,
  peringatan disk lokal; Run Backup dengan konfirmasi + checkbox pemahaman,
  progress, tanpa tombol hapus.
- **Logs**: filter kategori/level, pencarian, refresh, pagination, jumlah baris.
- **Scheduler**: 4 timer (active, enabled, jadwal, last/next, countdown, hasil
  service), read-only.
- **Settings**: konfigurasi aman, status Telegram (tanpa token), info web,
  input token akses (sessionStorage), catatan deployment.
- Dark theme default, border halus, sidebar desktop, drawer + bottom nav mobile,
  loading skeleton, empty/error state, indikator terakhir diperbarui, badge
  online/offline, toast, dialog konfirmasi.

---

## 7. Hasil pengujian (Phase 6)

### 7.1 API & data aktual

| Uji | Hasil |
|---|---|
| Semua endpoint GET | 200 |
| `/api/system` | host `arch`, Arch Linux, kernel `7.3.4-arch1-1` (sama dengan terpasang), Docker 29.9.3 |
| Docker | 11 running, 1 exited, 12 total, 6 healthy, 0 unhealthy |
| `/api/updates` | Arch 0 official / 0 AUR; Docker 3 update, 5 up-to-date, 6 tidak terverifikasi (sesuai `state.json`) |
| `/api/backups` | 3 daily + 3 weekly; 6/6 SHA256 verified |
| `/api/scheduler` | 4 timer `active` + `enabled`, jadwal & next trigger terbaca |
| `/api/logs` | 36 baris; pagination offset 0/3 benar; pencarian `GAGAL` → 10 baris |
| `/api/system/history` | tersedia, bucket 30 s, sampel CPU/RAM nyata |
| `/api/settings` | timezone, retensi, status Telegram, konfigurasi web |
| Halaman `/`, `/docker`, `/scheduler`, aset CSS/JS | 200 (SPA fallback berfungsi) |

### 7.2 Aksi & pengamanan

| Uji | Hasil |
|---|---|
| Backup tanpa `confirm` | **400** |
| Dua aksi bersamaan | **409** (`another action is still running`) |
| Check Arch | 202 → **success**, exit 0, 2,7 s |
| Check All | 202 → **success**, 13,1 s; Arch 0 update, Docker 3 update |
| Backup dengan confirm | 202 → **success**, 32,0 s; arsip baru `backup-20261115-172827.tar.zst`, 50 entri, database postgres+mariadb OK |
| Backup setelah aksi | 3 daily + 3 weekly, **6/6 verified**, mismatch 0 |
| Docker sebelum/sesudah backup | daftar image & container **tidak berubah** |
| Parameter logs invalid | 422 (`limit=99999`, `category=../../etc`) |
| Aksi tidak dikenal | 405 (route POST tidak ada) |
| `/api/nope` | 404 |
| Traversal path | 200 SPA index, bukan isi file |

### 7.3 Autentikasi (instance uji terpisah, port 8091)

| Uji | Hasil |
|---|---|
| `/api/health` tanpa token | 200 (by design) |
| `/api/system` tanpa token | **401** |
| `/api/system` token salah | **401** |
| `/api/system` token benar | 200 |
| POST aksi tanpa token | **401** |
| UI statis tanpa token | 200 (agar token bisa diisi) |
| `/api/settings` dengan token | `auth_enabled: true` |

### 7.4 Deployment & systemd

| Uji | Hasil |
|---|---|
| `systemd-analyze verify` | OK (exit 0) |
| Akses LAN `192.168.100.67:8090` | 200 |
| Akses Tailscale `100.97.2.2:8090` | 200 |
| Start service sementara | active; scheduler `available: true`, 4 timer active |
| Aksi check di bawah hardening | success (state/log dapat ditulis) |
| Metrics DB di bawah hardening | dibuat di `web/data/metrics.sqlite` |
| Status akhir | **inactive**, `UnitFileState=linked`, tanpa symlink `default.target.wants` |
| Konfigurasi host/port | diuji lewat `HM_WEB_HOST`/`HM_WEB_PORT` (8090, 8091) |

### 7.5 Verifikasi akhir (tidak ada perubahan yang dilarang)

| Item | Status |
|---|---|
| Container di-restart/dihentikan | tidak (set container sama sebelum/sesudah uji) |
| Image di-pull | tidak (daftar image identik) |
| Paket di-upgrade | tidak (`pacman.log` terakhir 2026-11-14 21:03 UTC, sebelum sesi ini) |
| Volume diubah | tidak |
| Project `/home/server/{homelab,gubay,dockge,Tegar_p}` diubah | tidak (hanya dibaca) |
| Timer maintenance diaktifkan/diubah | tidak (tetap enabled + active seperti sebelumnya) |
| Firewall/DNS/tunnel diubah | tidak |
| Script/config maintenance diubah | tidak |
| Service web di-enable | **tidak** |

Catatan transparansi: pengujian menjalankan checker Arch/Docker yang sudah ada
(memperbarui `state.json`, `logs/manager.log`, dan mengirim notifikasi Telegram
sesuai perilaku normal) serta **satu backup manual** yang menambah arsip daily
dan weekly. Tidak ada arsip lama yang dihapus (retensi 7/4 belum terlampaui).

---

## 8. Catatan kondisi aktual

- Server sempat reboot sebelum implementasi selesai; kernel berjalan kini
  `7.3.4-arch1-1` dan sudah sama dengan paket terpasang, sehingga dashboard
  menampilkan `reboot_required: false`.
- Timer maintenance **sudah aktif** sejak 15 Nov 01:28 WIB (berbeda dari asumsi
  brief). Dashboard hanya menampilkan; tidak mengubah apa pun.
- Status Telegram: file env ada dan pengiriman pernah berhasil. Riwayat error
  lama (sebelum kredensial diisi) tetap ditampilkan sebagai riwayat, dengan
  penjelasan di UI.

---

## 9. Keterbatasan yang diketahui

1. **Uji visual viewport** (375/768/1440 px) tidak dilakukan dengan browser
   headless karena tidak ada Chromium/Firefox di server. Layout memakai
   breakpoint Tailwind (`sm`/`lg`), sidebar desktop, drawer + bottom nav mobile;
   verifikasi visual manual tetap disarankan.
2. Registry job bersifat in-memory dan single-process (`HM_WEB_WORKERS=1`);
   restart service menghapus riwayat job (bukan data maintenance).
3. Token akses adalah satu bearer token bersama, tanpa akun per pengguna.
4. Total ukuran backup menjumlahkan arsip weekly yang merupakan hardlink,
   sehingga angka "ukuran total" lebih besar dari pemakaian disk sebenarnya
   (ditandai di UI).
5. Deteksi "reboot required" membandingkan nama paket `linux` dengan
   `uname -r`; kernel kustom/varian lain dapat menghasilkan status berbeda.
6. Jika `HM_WEB_AUTH_TOKEN` kosong, API terbuka bagi siapa pun yang dapat
   menjangkau port — cocok untuk LAN tepercaya, tidak untuk internet.

---

## 10. Cara menjalankan

```bash
cd /home/server/homelab-manager/web/backend
.venv/bin/python -m app
# lalu buka http://<ip-lan>:8090
```

Service (setelah disetujui):

```bash
systemctl --user enable --now homelab-manager-web.service
```

Panduan lengkap: `web/README.md`.
