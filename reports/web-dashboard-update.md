# Web Dashboard — Backup Management & Scheduler Update

Tanggal: 16 November 2026
Lokasi: `/home/server/homelab-manager/web`
Status: implementasi selesai, teruji terisolasi, **service web belum di-enable**

## 1. Ringkasan

Dashboard yang sebelumnya hanya monitoring/read-only diperluas tanpa membangun
ulang aplikasi dan tanpa membuat mesin backup kedua:

- Monitoring Docker dihapus dari dashboard. Pemeriksaan update Docker dan bagian
  **Updates → Docker** tetap ada; manajemen container tetap di Dockge.
- Halaman **Backups** kini mendukung pemilihan storage aktif, retensi, unduh,
  unggah, hapus, dan restore dengan backup pengaman.
- Halaman **Scheduler** kini dapat mengubah jadwal empat timer Homelab Manager
  dan meng-enable/disable timer tersebut.

Prinsip yang dipertahankan: desain minimalis, struktur aplikasi yang ada,
integrasi dengan dispatcher `bin/homelab-manager`, dan tidak menyentuh project
aktif, volume Docker, konfigurasi Dockge, firewall, Cloudflare Tunnel, timezone,
atau timer milik aplikasi lain.

## 2. Perubahan utama

### 2.1 Penghapusan fitur Docker di dashboard

- Menghapus halaman/menu Docker, route, API client, tipe, dan komponen terkait.
- Menghapus `api/docker.py` dan `services/docker_api.py`.
- Field Docker dihapus dari `/api/system`, `/api/health`, Overview, dan badge
  Layout.
- Tidak mengubah checker Docker, unit `homelab-manager-docker.timer`, maupun
  Dockge. Konfigurasi Docker tidak diubah.

### 2.2 Manajemen backup

- **Storage aktif**
  - Menampilkan storage aktif, kapasitas total/terpakai/bebas, dan jumlah arsip.
  - Storage dibatasi allow-list `HM_WEB_BACKUP_ROOTS` (default
    `/home/server/homelab-manager/backups`) plus subdirektori bernama sederhana.
  - Path absolut, `..`, dan symlink keluar allow-list ditolak.
  - Perubahan disimpan ke `config/manager.conf` `[backup] backup_root` dengan
    komentar dan mode file dipertahankan.
- **Retensi**
  - `keep_daily`, `keep_weekly`, dan `weekly_day` dapat diubah.
  - Dashboard hanya menandai arsip yang melebihi retensi; tidak menghapus
    otomatis. UI memperingatkan bahwa mesin backup yang ada tetap memangkas pada
    backup berikutnya.
- **Unduh**
  - Tiket sekali pakai berumur 120 detik, respons streaming `FileResponse`.
  - Tiket tidak dapat dipakai ulang; endpoint unduh dikecualikan dari bearer
    auth tetapi tetap divalidasi tiket dan allow-list storage.
- **Unggah**
  - Body biner `application/octet-stream` (tanpa `python-multipart`).
  - Hanya `backup-*.tar.zst`; validasi ukuran (`HM_WEB_UPLOAD_MAX_MB`, default
    512 MB), integritas zstd/tar, path traversal, symlink/device, dan batas
    dekompresi.
  - Disimpan ke `<storage-aktif>/daily`, sidecar SHA256 dibuat, nama yang sudah
    ada hanya ditimpa dengan konfirmasi eksplisit.
  - File sementara `.upload-*.part` selalu dibersihkan, termasuk saat validasi
    nama/arsip gagal.
- **Hapus**
  - Konfirmasi nama **dan** ukuran; sidecar `.sha256` ikut dihapus.
  - Aksi dicatat di audit log aplikasi.

### 2.3 Restore

- **Pratinjau** membaca manifest: komponen compose, env, Dockge, sources,
  Crafty, database, jumlah entri, dan jumlah tujuan yang sudah ada. Isi
  `.env`/secret tidak ditampilkan.
- **Validasi** memeriksa integritas zstd/tar, struktur arsip, path absolut,
  `..`, symlink, device, dan tujuan di luar `/home/server`.
- **Backup pengaman** dijalankan lebih dulu melalui perintah yang sudah ada
  (`bin/homelab-manager backup`), bukan mesin backup baru. Jika gagal, restore
  dibatalkan.
- **Staging** ke `web/data/restore/<job>/`, lalu aplikasi file atomik per file.
- **Database** hanya dipulihkan bila dicentang terpisah; kegagalan dilaporkan.
- **Report** hasil per komponen disimpan dan dapat dibaca ulang; kegagalan tidak
  dilaporkan sebagai sukses.
- Job restore memakai registry/lock `runner.py` yang sama, sehingga tidak ada
  runner kedua dan tidak berjalan bersamaan dengan aksi maintenance lain.

### 2.4 Scheduler

- Empat timer: `arch`, `docker`, `backup`, `report`.
- Jadwal harian/mingguan (dengan pilihan hari) dan jam `HH:MM`, divalidasi.
- UI menampilkan pratinjau `OnCalendar` dan ringkasan jadwal baru sebelum
  konfirmasi.
- Perubahan ditulis sebagai drop-in
  `~/.config/systemd/user/<unit>.d/50-dashboard.conf` yang mereset
  `OnCalendar=` lalu mengisi nilai baru. Unit dasar tidak diubah.
- Setelah menulis: `systemctl --user daemon-reload`, lalu restart timer bila
  aktif.
- Enable/disable per timer.
- Key selain empat timer Homelab Manager ditolak; `dockge-sync-stacks` dan timer
  lain tidak pernah disentuh.

### 2.5 Konfigurasi, keamanan, dan dokumentasi

- Variabel baru di `web/config/web.env.example`:
  `HM_WEB_BACKUP_ROOTS`, `HM_WEB_UPLOAD_MAX_MB`, `HM_WEB_RESTORE_ROOT_PREFIX`.
- `systemd/homelab-manager-web.service` memperbarui `ReadWritePaths` untuk
  drop-in scheduler dan tujuan restore.
- `web/README.md` diperbarui: prinsip, struktur, env, systemd, API, manajemen
  backup, scheduler, keamanan, dan troubleshooting.
- Tidak ada shell command bebas atau path filesystem arbitrer dari frontend;
  operasi dibatasi direktori yang dikelola.

File utama yang berubah:

- `web/backend/app/config.py`
- `web/backend/app/schemas.py`
- `web/backend/app/api/backups.py`, `scheduler.py`, `system.py`, `health.py`
- `web/backend/app/services/backups.py`, `transfer.py`, `restore.py`, `audit.py`,
  `runner.py`, `scheduler_svc.py`
- `web/frontend/src/pages/BackupsPage.tsx`, `SchedulerPage.tsx`, `OverviewPage.tsx`
- `web/frontend/src/lib/api.ts`, `types.ts`, `useJob.ts`, Layout/route terkait
- `web/config/web.env.example`, `web/README.md`
- `systemd/homelab-manager-web.service`

## 3. Pengujian

### 3.1 Suite terisolasi

`/tmp/opencode/test_dashboard_backup_scheduler.py` — **14/14 lulus**:

- snapshot backup + penanda over-retention
- inspeksi arsip valid
- penolakan arsip rusak, path traversal, symlink
- penulisan storage dan retensi ke `manager.conf`
- hapus arsip terisolasi
- unggah valid + sidecar SHA256
- tiket unduh sekali pakai
- restore apply terisolasi (prefix uji)
- penolakan tujuan keluar `/home/server`
- validasi jadwal, penulisan drop-in, dan guard `dockge-sync-stacks`

Tidak ada restore atau penghapusan data live yang dijalankan. Semua operasi
destruktif diuji di `/tmp/opencode`.

### 3.2 Build dan tipe frontend

- `npm run build` berhasil (`index-6qkDqPyd.js`).
- `npx tsc --noEmit` lulus.

### 3.3 Pemeriksaan live read-only

- `snapshot()` membaca 6 arsip live; semuanya terverifikasi.
- `inspect_archive` pada arsip live berhasil.
- `restore.preview` pada arsip live berhasil: compose 9, env 11, Dockge 3,
  sources, Crafty, database 2; 23 tujuan sudah ada; tidak ada secret yang bocor.
- SHA256 arsip terbaru `backup-20261116-023902.tar.zst` cocok dengan sidecar.
- `homelab-manager status` menunjukkan backup OK dan hasil checker Arch/Docker
  tetap utuh.
- Lima timer user tetap ada; `dockge-sync-stacks` tidak berubah.

### 3.4 Smoke test API (port uji 8099)

Semua endpoint berikut merespons 200: `/api/system`, `/api/updates`,
`/api/backups`, `/api/backups/storage`, `/api/scheduler`, `/api/settings`,
`/api/logs`.

- Unduh via tiket menghasilkan byte identik dengan file asli; tiket yang dipakai
  ulang menghasilkan 404.
- Unggah arsip rusak dan nama traversal menghasilkan 400 **tanpa residu**
  `.upload-*.part`.
- Restore preview 200 tanpa kebocoran secret.
- Scheduler preview valid 200; jam tidak valid 400; key `dockge-sync-stacks`
  400.

## 4. Risiko dan batasan

1. **Restore nyata belum dijalankan** sesuai instruksi. Yang diuji adalah apply
   terisolasi dengan prefix uji; perilaku pada file live dapat dipengaruhi
   permission, service yang sedang menulis file, atau container database.
2. **Penghapusan arsip live belum dijalankan.** Logika hapus diuji pada data
   terisolasi; arsip live hanya dibaca.
3. **Retensi tidak sepenuhnya dikendalikan dashboard.** Mesin backup yang ada
   tetap memangkas arsip berlebih pada backup berikutnya. Dashboard hanya
   menandai; ini adalah perilaku yang disengaja dan diperingatkan di UI.
4. **Restore database bergantung pada container database yang berjalan** dan
   tool `pg_restore`/`mariadb` di dalamnya. Jika container mati atau tool tidak
   tersedia, restore database gagal dan dilaporkan gagal.
5. **Tujuan restore dibatasi `/home/server`.** Path di luar itu ditolak; ini
   membatasi tetapi juga melindungi sistem.
6. **Storage baru memerlukan dua perubahan**: `HM_WEB_BACKUP_ROOTS` dan
   `ReadWritePaths=` unit systemd. Tanpa itu operasi tulis gagal.
7. **Drop-in scheduler berurutan `50-`.** Drop-in lain dengan nomor lebih besar
   dapat menimpa `OnCalendar=`. Dashboard hanya mengelola empat timer yang
   dikenal dan tidak menghapus drop-in lain.
8. **Endpoint unduh dikecualikan dari bearer auth** agar tautan streaming
   bekerja. Perlindungannya adalah tiket acak sekali pakai berumur pendek,
   validasi allow-list, dan file harus berada di storage aktif. Jangan
   membagikan URL tiket.
9. **Verifikasi responsif hanya statis** karena tidak ada browser headless di
   server. Layout memakai grid/flex-wrap dan `break-all`, tetapi pengecekan
   visual manual pada layar kecil tetap disarankan.
10. **Service web belum di-enable.** Timer maintenance tetap berjalan
    independen dari dashboard.

## 5. Catatan operasional

- Untuk mengaktifkan dashboard (setelah persetujuan):
  ```bash
  systemctl --user daemon-reload
  systemctl --user enable --now homelab-manager-web.service
  ```
- Untuk menambah storage backup di disk lain:
  1. tambahkan path ke `HM_WEB_BACKUP_ROOTS`;
  2. tambahkan path yang sama ke `ReadWritePaths=` pada unit;
  3. `systemctl --user daemon-reload`;
  4. restart service web.
- Periksa hasil restore di halaman Backups dan
  `web/data/restore/<job>/report.json`. Backup pengaman tercatat di report dan
  audit log.

## 6. Kesimpulan

Fitur Docker di dashboard sudah dihapus tanpa mengganggu checker/Updates/Dockge.
Manajemen backup dan editor scheduler sudah terintegrasi dengan mekanisme yang
ada, dibatasi allow-list dan validasi ketat, serta diuji terisolasi. Data live
tidak diubah. Dashboard siap diaktifkan setelah persetujuan, dengan catatan
restore/penghapusan produksi sebaiknya diuji pada satu arsip non-kritis terlebih
dahulu.
