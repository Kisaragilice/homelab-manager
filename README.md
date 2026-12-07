# Homelab Maintenance Manager

Sistem pemantauan maintenance untuk server Arch Linux homelab. Tujuan utamanya
mengurangi login SSH rutin: server memeriksa update sistem & image Docker, lalu
mengirim notifikasi Telegram. Tersedia juga dashboard web untuk melihat status,
mengelola backup, dan mengatur jadwal timer (lihat §14).

> **Mode: notification-only.** Tidak ada paket yang di-upgrade, tidak ada image
> yang di-pull, tidak ada container yang di-restart/di-recreate, dan tidak ada
> reboot otomatis. Semua tindakan perbaikan dilakukan manual setelah Anda
> meninjau notifikasi.

- Lokasi: `/home/server/homelab-manager`
- Server: `Arch Homelab` (hostname `arch`)
- Timezone tampilan: `Asia/Jakarta` (sistem tetap UTC; jam dikonversi di script)
- Berjalan sebagai user `server` lewat **systemd user timer** (bukan root)

---

## 1. Struktur direktori

```text
/home/server/homelab-manager/
├── bin/
│   └── homelab-manager          # dispatcher command
├── config/
│   ├── manager.conf.example     # template konfigurasi (di-commit)
│   ├── manager.conf             # konfigurasi lokal (tidak di-commit, 600)
│   ├── telegram.env.example     # template kredensial Telegram (di-commit)
│   └── telegram.env             # token & chat ID Telegram (tidak di-commit, 600)
├── scripts/
│   ├── lib/common.py            # util: config, state, Telegram, dedupe, helper sistem
│   ├── check_arch.py            # checker update Arch official + AUR
│   ├── check_docker.py          # checker update image Docker (registry digest)
│   ├── backup.py                # backup compose/config/kode/database
│   ├── report.py                # status & laporan
│   └── test_telegram.py         # uji koneksi Telegram
├── state/
│   ├── state.json               # hasil pemeriksaan terakhir (600)
│   └── *.lock                   # flock agar proses tidak tumpang tindih
├── backups/
│   ├── daily/                   # arsip harian (700)
│   └── weekly/                  # salinan mingguan (hardlink)
├── logs/
│   └── manager.log              # log semua aktivitas
├── reports/
│   ├── phase1-audit.md          # laporan audit awal
│   └── ...                      # laporan manual tambahan
├── systemd/
│   ├── homelab-manager-arch.{service,timer}
│   ├── homelab-manager-docker.{service,timer}
│   ├── homelab-manager-backup.{service,timer}
│   ├── homelab-manager-report.{service,timer}
│   └── homelab-manager-web.service
└── web/
    ├── backend/                 # FastAPI + service backup/restore/scheduler
    ├── frontend/                # React + TypeScript (Vite)
    ├── config/web.env.example   # template konfigurasi dashboard
    └── README.md                # dokumentasi dashboard
```

File `.gitignore` di root mengecualikan secret (`config/*.env`,
`web/config/web.env`), konfigurasi lokal (`config/manager.conf`), arsip backup,
state, log, database metrik, virtualenv, dan `node_modules`. Commit file
`*.example`, bukan file konfigurasi aslinya.

Tidak ada file di dalam `/home/server/homelab`, `/home/server/gubay`, atau
`/home/server/dockge-stacks` yang diubah oleh sistem ini.

---

## 2. Fungsi setiap script

| File | Fungsi |
|---|---|
| `bin/homelab-manager` | Dispatcher command (`status`, `check`, `backup`, `report`, `test-telegram`, `timers`, `logs`). |
| `scripts/check_arch.py` | Menyalin DB pacman ke direktori sementara, sinkronisasi ke DB sementara itu saja, lalu membandingkan versi. AUR dicek lewat AUR RPC (bukan `yay`). Tidak menyentuh DB sistem dan tidak meng-upgrade. |
| `scripts/check_docker.py` | Memindai container + compose file, lalu membandingkan digest manifest registry dengan `RepoDigests` lokal. Tidak pull. Image hasil build lokal dilewati. |
| `scripts/backup.py` | Membuat arsip `.tar.zst` berisi compose file, `.env`, konfigurasi, kode project, dan dump database. Retensi otomatis. |
| `scripts/report.py` | Menyusun laporan kondisi server + hasil pemeriksaan terakhir. `--json` untuk mesin, `--notify` untuk Telegram. |
| `scripts/test_telegram.py` | `getMe` + kirim pesan uji; token/chat ID disamarkan. |
| `scripts/lib/common.py` | Konfigurasi, state, logging, dedupe notifikasi, Telegram, helper disk/RAM/Docker. |

Tidak ada script yang memanggil `pacman -Syu`, `docker pull`, `docker compose up`,
`systemctl reboot`, atau menghapus data.

---

## 3. Konfigurasi

Salin template lebih dulu (file hasil salinan tidak akan masuk git):

```bash
cd /home/server/homelab-manager
cp config/manager.conf.example config/manager.conf
cp config/telegram.env.example config/telegram.env
chmod 600 config/manager.conf config/telegram.env
```

Sesuaikan path/nama container di `manager.conf` dengan server Anda sebelum
menjalankan timer atau backup.

### 3.1 Telegram

1. Buat bot lewat [@BotFather](https://t.me/BotFather), salin token.
2. Dapatkan chat ID (mis. kirim pesan ke bot lalu buka
   `https://api.telegram.org/bot<TOKEN>/getUpdates`).
3. Isi file privat (jangan lewat chat/terminal publik):

```bash
nano /home/server/homelab-manager/config/telegram.env
```

```ini
TELEGRAM_BOT_TOKEN=123456:ABC...
TELEGRAM_CHAT_ID=123456789
TELEGRAM_SILENT=false
```

4. Pastikan permission:

```bash
chmod 600 /home/server/homelab-manager/config/telegram.env
```

5. Uji:

```bash
homelab-manager test-telegram
```

Token tidak pernah dicetak, tidak masuk log, dan tidak dikirim ke mana pun
selain `api.telegram.org`.

### 3.2 `config/manager.conf`

Bagian penting:

| Key | Arti |
|---|---|
| `general.timezone` | Timezone tampilan (default `Asia/Jakarta`). |
| `arch.aur_enabled` | Aktif/nonaktif pemeriksaan AUR. |
| `arch.sync_timeout` | Batas waktu sinkronisasi DB sementara (detik). |
| `docker.skip_images` | Substring image yang tidak perlu dicek (dipisah koma). |
| `docker.compose_roots` | Direktori yang dipindai untuk compose file. |
| `notify.notify_no_updates` | Kirim pesan walau tidak ada update (default `false`). |
| `notify.repeat_hours` | Kirim ulang update yang sama tiap N jam (`0` = sekali saja). |
| `notify.failure_repeat_minutes` | Jeda notifikasi kegagalan identik. |
| `backup.keep_daily` / `keep_weekly` | Retensi arsip. |
| `backup.min_free_gb` | Backup dibatalkan bila ruang bebas kurang. |
| `backup.include_*` | Cakupan backup (lihat §7). |

Konfigurasi non-secret, tetapi tetap dimode 600 karena memuat path dan nama
container lokal. File aslinya tidak di-commit; gunakan
`config/manager.conf.example` sebagai acuan.

---

## 4. Command

```bash
homelab-manager status            # ringkasan + hasil pemeriksaan terakhir (tanpa network)
homelab-manager check             # periksa Arch + Docker, kirim notifikasi bila perlu
homelab-manager check arch        # hanya Arch (official + AUR)
homelab-manager check docker      # hanya image Docker
homelab-manager backup            # backup manual (database + config + compose + kode)
homelab-manager backup --dry-run  # lihat rencana backup tanpa menulis
homelab-manager report            # laporan lengkap (bisa dibaca via SSH)
homelab-manager report --json     # keluaran JSON
homelab-manager report --notify   # kirim laporan ke Telegram
homelab-manager test-telegram     # uji koneksi Telegram
homelab-manager timers            # status systemd timer
homelab-manager logs 100          # 100 baris log terakhir
```

`homelab-manager` tersedia lewat symlink
`/home/server/.local/bin/homelab-manager`; `~/.local/bin` ditambahkan ke `PATH`
di `~/.config/fish/config.fish`. Tanpa fish, panggil path lengkap:
`/home/server/homelab-manager/bin/homelab-manager`.

Exit code: `0` sukses, `1` pemeriksaan/backup gagal (dipakai systemd), `2` command salah.

---

## 5. Membaca laporan

`report` menampilkan:

- **SERVER** — waktu, uptime, load, RAM, disk, kernel (dan tanda reboot manual
  bila kernel terpasang berbeda dengan yang berjalan), status Docker.
- **ARCH LINUX** — waktu pemeriksaan terakhir, jumlah update resmi & AUR,
  daftar paket (maks. 8 di laporan), status OK/GAGAL.
- **DOCKER IMAGE** — waktu pemeriksaan, jumlah image yang punya versi lebih
  baru beserta project-nya, jumlah image yang tidak bisa diverifikasi.
- **BACKUP** — waktu, status, nama arsip, ukuran, error.
- **TINDAKAN YANG DISARANKAN** — ringkasan hal yang perlu ditinjau manual.

`status` adalah versi ringkas (tanpa bagian tindakan, tanpa network).

Contoh setelah update tersedia:

```text
Arch Linux:
15 package updates available.

Docker:
2 images have newer versions available.

Backup:
Last backup completed successfully.
```

---

## 6. Log

```bash
homelab-manager logs          # 50 baris terakhir
homelab-manager logs 200
tail -f /home/server/homelab-manager/logs/manager.log
journalctl --user -u homelab-manager-arch.service --since today
```

Log **tidak** memuat token, password, atau isi `.env`. Kegagalan Telegram dicatat
sebagai pesan error tanpa token.

---

## 7. Backup

### 7.1 Cakupan

Disertakan:
- 9 Docker Compose file (`dockge`, `homelab/*`, `gubay/*`).
- `.env` dan `.env.example` project (disimpan sebagai bagian arsip, arsip mode 600).
- `dockge/data/dockge.db` (backup SQLite online, konsisten) + `sync-stacks.sh`.
- Sumber project (tanpa `node_modules`, `.git` default off, `dist/build`, cache, log).
- `crafty/docker/config` (default on).
- Dump **PostgreSQL** (`pg_dump -Fc`) dan **MariaDB** (`mariadb-dump
  --single-transaction`) — tanpa menghentikan container.
- `MANIFEST.json`: daftar compose, symlink stack, digest image, commit/warning.
- Sidecar `.sha256` untuk verifikasi arsip.

Tidak disertakan (default): image Docker, `node_modules`, cache, log,
`htdocs_db_data` (volume orphan), `tailscale-state` (root-only), dan
`crafty/servers` (data game server, bisa diaktifkan di config).

### 7.2 Requesting changes

Ubah `[backup]` di `config/manager.conf`, lalu uji dengan `backup --dry-run`
sebelum `backup` sungguhan.

### 7.3 Retensi & verifikasi

- `keep_daily` (default 7) dan `keep_weekly` (default 4, hardlink pada hari
  `weekly_day`).
- Setiap backup diverifikasi dengan `zstd -t` dan `tar -tf`.
- SHA256 dicatat di file `.sha256`:

```bash
cd /home/server/homelab-manager/backups/daily
sha256sum -c backup-YYYYMMDD-HHMMSS.tar.zst.sha256
zstd -t backup-YYYYMMDD-HHMMSS.tar.zst
tar --use-compress-program=zstd -tf backup-YYYYMMDD-HHMMSS.tar.zst | head
```

### 7.4 Keterbatasan penting

Saat ini **tidak ada media eksternal**. Backup berada di `/dev/sda2`, disk yang
sama dengan sistem dan data. Ini **bukan** perlindungan terhadap kerusakan disk,
firmware, atau korupsi filesystem. Setiap notifikasi dan laporan backup
menyebutkan hal ini. Untuk perlindungan nyata, sediakan disk/USB eksternal atau
remote (rclone/borg), lalu backup lokal disalin dan diverifikasi.

### 7.5 Recovery

```bash
# 1. Lihat isi arsip
tar --use-compress-program=zstd -tf backup-....tar.zst | head -50

# 2. Ekstrak ke direktori sementara (jangan langsung menimpa project)
mkdir -p /tmp/restore && tar --use-compress-program=zstd -xf \
  /home/server/homelab-manager/backups/daily/backup-....tar.zst -C /tmp/restore

# 3. Pulihkan file config/compose (bandingkan dulu dengan kondisi sekarang)
ls /tmp/restore/home/server/homelab/...
```

Database:

```bash
# PostgreSQL (custom format)
docker exec -i lrcmis-db pg_restore -U lrcmis -d lrcmis --clean --if-exists \
  < /tmp/restore/home/server/homelab-manager/backups/.../databases/postgres-lrcmis.dump
# atau dari file dump di dalam arsip yang diekstrak:
docker exec -i lrcmis-db pg_restore -U lrcmis -d lrcmis < postgres-lrcmis.dump

# MariaDB
docker exec -i stokbarang-db-1 sh -c 'MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -uroot' \
  < mariadb-all.sql
```

Catatan:
- Restore database **menimpa data**; lakukan hanya setelah backup manual terbaru
  dan sebaiknya saat layanan terkait dihentikan **dengan persetujuan**.
- Restore container/project tidak otomatis; compose file hasil ekstrak harus
  diperiksa manual sebelum dipakai.
- Backup berisi secret: ekstrak hanya dengan `umask 077`, lalu hapus direktori
  sementara setelah selesai.

---

## 8. systemd timer

Unit ada di `systemd/`, dijalankan sebagai **user** (`systemctl --user`), bukan root.
Aktifkan linger agar timer dan dashboard tetap berjalan setelah logout/reboot:

```bash
loginctl enable-linger "$USER"
loginctl show-user "$USER" -p Linger   # harus Linger=yes
```

Jadwal (Asia/Jakarta, eksplisit di `OnCalendar`):

| Timer | Jadwal |
|---|---|
| `homelab-manager-arch.timer` | setiap hari 06:00 WIB |
| `homelab-manager-docker.timer` | setiap hari 06:30 WIB |
| `homelab-manager-backup.timer` | setiap hari 02:30 WIB |
| `homelab-manager-report.timer` | setiap Senin 07:00 WIB |

Semua `Persistent=true` (mengejar jadwal yang terlewat setelah server mati) dan
memakai `RandomizedDelaySec` agar tidak menumpuk.

### Instalasi (sekali)

> Unit di repo memakai path `/home/server/homelab-manager`. Sesuaikan path di
> file unit dan perintah di bawah bila lokasi repo Anda berbeda.

```bash
mkdir -p ~/.config/systemd/user
ln -sf /home/server/homelab-manager/systemd/homelab-manager-*.service ~/.config/systemd/user/
ln -sf /home/server/homelab-manager/systemd/homelab-manager-*.timer   ~/.config/systemd/user/
systemctl --user daemon-reload
```

### Uji manual sebelum diaktifkan

```bash
systemctl --user start homelab-manager-arch.service
systemctl --user start homelab-manager-docker.service
systemctl --user start homelab-manager-backup.service
systemctl --user start homelab-manager-report.service
systemctl --user status homelab-manager-arch.service
journalctl --user -u homelab-manager-arch.service -n 50 --no-pager
```

### Mengaktifkan / menonaktifkan semua proses

Aktifkan dashboard dan seluruh timer maintenance:

```bash
systemctl --user enable --now homelab-manager-web.service
systemctl --user enable --now \
  homelab-manager-arch.timer \
  homelab-manager-docker.timer \
  homelab-manager-backup.timer \
  homelab-manager-report.timer

# cek
systemctl --user status homelab-manager-web.service
homelab-manager timers
systemctl --user list-timers 'homelab-manager-*'
```

Matikan **sementara** (kembali jalan setelah reboot karena masih enabled):

```bash
systemctl --user stop homelab-manager-web.service
systemctl --user stop \
  homelab-manager-arch.timer \
  homelab-manager-docker.timer \
  homelab-manager-backup.timer \
  homelab-manager-report.timer
```

Matikan **permanen** (tidak jalan lagi setelah reboot):

```bash
# dashboard web
systemctl --user disable --now homelab-manager-web.service

# 4 timer maintenance
systemctl --user disable --now \
  homelab-manager-arch.timer \
  homelab-manager-docker.timer \
  homelab-manager-backup.timer \
  homelab-manager-report.timer

# hentikan service yang mungkin sedang berjalan
systemctl --user stop \
  homelab-manager-arch.service \
  homelab-manager-docker.service \
  homelab-manager-backup.service \
  homelab-manager-report.service
```

Cek tidak ada proses yang tersisa:

```bash
systemctl --user is-active homelab-manager-web.service
systemctl --user list-timers --all | grep homelab-manager
pgrep -af 'homelab-manager|python -m app'
```

Jika `pgrep` tidak menampilkan apa pun, tidak ada proses projek yang berjalan.

> **Jangan matikan `dockge-sync-stacks.timer`.** Timer tersebut bukan bagian
> Homelab Manager dan mengelola sinkronisasi stack Dockge.

Menjalankan `systemctl --user start homelab-manager-arch.service` **tidak**
melakukan update paket; ia hanya memeriksa dan mengirim notifikasi.

---

## 9. Maintenance manual setelah menerima notifikasi

Sistem ini tidak pernah mengubah versi paket/container. Setelah notifikasi:

### 9.1 Update Arch Linux

```bash
# 1. Baca berita sebelum update besar
#    https://archlinux.org/news/
sudo pacman -Syu                 # manual, hanya saat Anda siap
# AUR (opsional, hanya paket yang Anda percaya)
yay -Sua
# 2. Jika kernel ter-update, reboot manual saat layanan boleh berhenti
sudo reboot
```

### 9.2 Update image Docker

```bash
# 1. Backup dulu
homelab-manager backup

# 2. Periksa changelog image (mis. postgres 17 minor, phpmyadmin)
# 3. Untuk satu project tertentu, dari direktorinya:
cd /home/server/gubay/stokbarang-revisi
docker compose pull
docker compose up -d              # recreate container project itu saja
docker compose ps
```

Jangan menjalankan `docker compose pull/up` untuk semua project sekaligus tanpa
meninjau perubahan. Container dengan image `latest` (cloudflared, tailscale,
crafty) paling berisiko berubah perilaku.

### 9.3 Database

- PostgreSQL 17: upgrade major (17 → 18) **tidak** didukung `docker compose pull`
  biasa; perlu `pg_upgrade`/dump-restore dan perencanaan khusus.
- MariaDB 11.4: tetap di jalur 11.4.x; jangan lompat ke 12.x tanpa migrasi.
- Notifikasi hanya menunjukkan tag, bukan jaminan kompatibilitas.

### 9.4 Setelah maintenance

```bash
homelab-manager check      # perbarui state & notifikasi
homelab-manager status
```

---

## 10. Cara kerja pemeriksaan (dan batasannya)

### 10.1 Arch official

Meniru `checkupdates` dari `pacman-contrib`:

1. Salin `/var/lib/pacman/local` ke direktori sementara di `/tmp/opencode/`.
2. `fakeroot pacman -Sy --dbpath <temp> --disable-sandbox` — hanya DB sementara
   yang disinkronkan; `/var/lib/pacman` tidak berubah.
3. `pacman -Qu --dbpath <temp>` untuk daftar update.
4. Direktori sementara dihapus.

`--disable-sandbox` diperlukan karena sandbox Landlock pacman 7 menolak operasi
non-root; aman karena operasi hanya menyentuh direktori sementara. Tidak ada
`pacman -Syu`/`-S` di mana pun.

Batasan: membutuhkan `fakeroot` (terpasang). Bila mirror tidak dapat dihubungi,
pemeriksaan dilaporkan **gagal** (bukan "tidak ada update").

### 10.2 AUR

`pacman -Qm` (read-only) lalu query `https://aur.archlinux.org/rpc/v5/info`.
Tidak memanggil `yay`, sehingga tidak ada cache/DB yay yang ditulis.

Batasan:
- Paket `-git`/VCS dibandingkan lewat `pkgver` terdaftar, bukan commit upstream.
- Paket yang tidak ada di AUR (mis. build lokal seperti `yay-debug`) dilaporkan
  sebagai catatan, bukan update.
- `yay -Qua` tetap tersedia sebagai pembanding manual.

### 10.3 Docker image

1. Ambil daftar container (`docker ps -a`) dan seluruh compose file di
   `docker.compose_roots`.
2. Lewati image yang dirujuk lewat ID, image build lokal (terdeteksi dari
   `build:` di compose), dan image yang dikecualikan di config.
3. Untuk image registry: ambil token anonim registry, lalu `GET` manifest
   (header saja) untuk membaca `Docker-Content-Digest`.
4. Bandingkan dengan digest image lokal. Bila berbeda → ada versi baru.

Tidak ada layer yang diunduh dan tidak ada image yang di-pull.

Batasan:
- Registry privat → dilaporkan "tidak dapat diverifikasi (401)".
- Docker Hub anonim dibatasi 100 request/jam; 4 image/hari sangat aman. Bila
  kena rate limit, muncul sebagai kegagalan pemeriksaan, bukan "tidak ada update".
- Image `latest` hanya menandakan digest berubah; belum tentu kompatibel.
- Image by-ID (mis. `cloudflared-tunnel`, `elastic_cannon`) tidak bisa dicek.

### 10.4 Dedupe notifikasi

- Update sama tidak dikirim ulang sebelum `notify.repeat_hours` (default 24 jam).
- `notify.no_updates=false` → tidak ada pesan saat semua bersih.
- Kegagalan yang identik diulang paling cepat tiap `failure_repeat_minutes`.
- Backup selalu mengirim hasil (berhasil/gagal).

---

## 11. Keamanan & permission

- Semua script berjalan sebagai `server`, tanpa root.
- User `server` ada di grup `docker` → akses Docker setara root secara efektif.
  Ini konsekuensi setup yang sudah ada, bukan ditambahkan oleh manager.
- `config/telegram.env` mode `600`; arsip backup mode `600`; direktori
  `backups/`, `state/`, `logs/`, `scripts/` mode `700`.
- Token hanya dibaca oleh proses Python; tidak muncul di argumen `curl`, `ps`,
  log, laporan, atau pesan Telegram.
- Unit systemd user memakai `NoNewPrivileges`, `ProtectSystem=strict`,
  `ProtectHome=read-only`, dan `ReadWritePaths` hanya ke direktori manager.
- Backup memuat `.env` (secret). Jaga arsip; bila menyalin ke media eksternal,
  pertimbangkan enkripsi.

---

## 12. Troubleshooting

| Gejala | Periksa |
|---|---|
| `test-telegram` gagal | `config/telegram.env` terisi, bot sudah di-start, chat ID benar. |
| Notifikasi tidak masuk | `homelab-manager logs`, lalu `state.json` bagian `telegram_errors`. |
| Arch check gagal | Koneksi mirror, `fakeroot` terpasang, lihat `journalctl --user -u homelab-manager-arch.service`. |
| Docker check gagal semua | Docker daemon, akses socket, rate limit registry. |
| Backup gagal | Ruang disk (`df -h`), container DB berjalan, log. |
| Timer tidak jalan | `loginctl show-user server -p Linger` harus `yes`; `homelab-manager timers`. |
| Jam terasa salah | Sistem UTC; laporan/Telegram sudah dikonversi ke WIB. |

Log lengkap: `/home/server/homelab-manager/logs/manager.log`.

---

## 13. Riwayat & status implementasi

| Phase | Status |
|---|---|
| 1 — Audit | selesai (`reports/phase1-audit.md`) |
| 2 — Core manager | selesai |
| 3 — Telegram | script selesai & diuji (galat ditangani tanpa membocorkan token); **menunggu token dari pemilik server** |
| 4 — Update checker | selesai; diuji manual & lewat systemd (8 update resmi, 0 AUR, 3 image Docker) |
| 5 — Backup | selesai & diverifikasi (arsip 1,5 MB, dump PG/MariaDB valid, SHA256 OK); cakupan default |
| 6 — systemd | unit terpasang (`~/.config/systemd/user`) dan **timer enabled + active** |
| 7 — Verifikasi akhir | backup/checker berjalan; **token Telegram belum diisi** sehingga notifikasi belum terkirim |
| 8 — Dashboard web | selesai; backup management + editor scheduler; service `enabled` + `active` (lihat §14) |

Aktifkan timer bila belum aktif:

```bash
systemctl --user enable --now homelab-manager-arch.timer
systemctl --user enable --now homelab-manager-docker.timer
systemctl --user enable --now homelab-manager-backup.timer
systemctl --user enable --now homelab-manager-report.timer
homelab-manager timers
```

Verifikasi akhir akan memastikan: tidak ada paket/image berubah, container utuh,
Telegram berfungsi, backup dapat dibuat & diverifikasi, dan jadwal timer benar.

---

## 14. Dashboard web

Dashboard FastAPI + React ada di `web/` dan menyajikan monitoring, hasil checker,
riwayat backup, manajemen backup (storage/retensi/unggah/unduh/hapus/restore),
serta editor jadwal empat timer Homelab Manager.

Instalasi singkat:

```bash
cd /home/server/homelab-manager/web/backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

cd ../frontend
npm install
npm run build

cd ../config
cp web.env.example web.env
chmod 600 web.env
```

Aktifkan sebagai service user (berjalan di latar belakang dan otomatis setelah
reboot):

```bash
systemctl --user daemon-reload
systemctl --user enable --now homelab-manager-web.service
systemctl --user status homelab-manager-web.service
```

Default: `http://<ip-server>:8090`. Isi `HM_WEB_AUTH_TOKEN` bila dashboard
diekspos ke internet. Dokumentasi lengkap, konfigurasi, API, dan batasan ada di
[`web/README.md`](web/README.md).
