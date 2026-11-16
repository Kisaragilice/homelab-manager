# Phase 1 — Audit Server & Rencana Implementasi

Tanggal audit: 14 November 2026 (UTC 16:24–16:35 / WIB 23:24–23:35)
Auditor: OpenCode agent (read-only)
Lokasi laporan: `/home/server/homelab-manager/reports/phase1-audit.md`

> **Status perubahan:** Tidak ada paket yang di-upgrade/di-install, tidak ada image yang di-pull,
> tidak ada container yang di-restart/recreate/dihentikan, tidak ada file project yang diubah,
> tidak ada timer/service diaktifkan. Satu-satunya tulisan adalah file laporan ini di direktori
> maintenance yang memang disediakan (dan sudah ada, kosong).

---

## 1. Ringkasan eksekutif

| Area | Kondisi | Catatan penting |
|---|---|---|
| OS | Arch Linux rolling, kernel 7.2.15-arch1-1 | Kernel update tersedia (7.3.4) |
| Timezone | **UTC**, bukan `Asia/Jakarta` | Selisih klaim di brief; solusi tanpa ubah sistem tersedia |
| Pacman / yay | pacman 7.1.0, yay 13.1.0 | `checkupdates` **tidak terpasang** (pacman-contrib absen) |
| Docker | 29.9.3, Compose 5.7.1, overlayfs | User `server` ada di grup `docker` (tanpa sudo) |
| Project Compose | 7 project running, 9 file compose | Semua di `homelab/`, `gubay/`, `dockge/` |
| Container | 11 Up + 1 Exited (`elastic_cannon`) | Tidak ada yang akan disentuh |
| Update Arch resmi | **8 paket** | via sync DB sementara (bukan `pacman -Syu`) |
| Update AUR | **0 paket** | 3 paket asing: yay, yay-debug, opencode-beta |
| Update image Docker | **3 terdeteksi**, 2 tidak bisa diverifikasi, 3 up-to-date | Dicek via registry API (tanpa pull) |
| Disk | 119 GB, 16 GB terpakai, **102 GB bebas** | Satu-satunya disk; **tidak ada media eksternal** |
| Backup | Belum ada | Backup lokal saja = **tidak melindungi dari kegagalan disk** |
| Btrfs snapshot | Tidak ada (tanpa timeshift/snapper) | `@, @home, @pkg, @log` |
| Systemd | 3 timer sistem + 1 timer user (`dockge-sync`, 20 detik) | Linger user `server` sudah aktif |

**Tiga temuan yang butuh keputusan Anda lebih dulu:**

1. **Timezone server adalah UTC**, bukan `Asia/Jakarta`.
2. **Tidak ada media backup eksternal** (tidak ada disk kedua, USB, NFS, maupun SMB).
3. **`checkupdates` tidak tersedia** dan pemanggilan `pacman -Sy` sebagai user biasa gagal
   karena sandbox pacman 7 — namun sudah diuji ada workaround aman tanpa root (lihat §6).

---

## 2. Audit sistem

### 2.1 Host
```
Hostname      : arch
OS            : Arch Linux (rolling), x86_64
Kernel        : 7.2.15-arch1-1 (build 3 Nov 2026)
CPU           : Intel Core i3-4130 @ 3.40GHz (4 thread)
RAM           : 7.7 GiB total, ~1.8 GiB used, ~5.9 GiB available
Swap          : zram0 3.9 GiB
Uptime        : 1 hari 11 jam
Load average  : 0.16 / 0.19 / 0.09
Timezone      : UTC (RTC not in local TZ), NTP aktif
User          : server (uid 1000), grup: server, docker, wheel
Sudo          : butuh password (tidak ada NOPASSWD)
Shell         : fish
```

### 2.2 Paket & tooling
```
pacman        : 7.1.0 (libalpm 16.0.1)
yay           : 13.1.0
checkupdates  : TIDAK ADA
pacman-contrib: TIDAK terpasang
paru          : TIDAK terpasang
fakeroot      : 1.37.2 (terpasang)  <-- penting untuk checker non-root
python3       : 3.14.10
curl          : tersedia
sqlite3       : tersedia
jq            : TIDAK terpasang (tidak diperlukan jika pakai Python)
skopeo/crane  : TIDAK terpasang
diun          : TIDAK terpasang
restic/borg   : TIDAK terpasang (backup akan pakai tar+zstd, sudah tersedia)
```
Total paket terpasang: 259. Paket asing (AUR): `yay`, `yay-debug`, `opencode-beta`.

### 2.3 Sync database pacman
```
core.db   : 11 Nov 2026 15:55 UTC
extra.db  : 12 Nov 2026 17:58 UTC
```
Database sync sudah 2–3 hari. `pacman -Qu` (tanpa root, memakai DB lama) melaporkan **0 update**
— ini **menyesatkan** karena DB-nya basi. Checker harus memakai DB sementara yang baru disinkronkan
(tanpa menyentuh DB sistem), seperti yang dilakukan `checkupdates`.

---

## 3. Audit Docker

### 3.1 Versi & akses
```
docker          : 29.9.3
docker compose  : 5.7.1
Docker root dir : /var/lib/docker
Storage driver  : overlayfs
Cgroup driver   : systemd
Socket          : /var/run/docker.sock  (root:docker 0660)
```
User `server` berada di grup `docker` → seluruh operasi Docker (termasuk `docker exec`) bisa
dijalankan **tanpa root**. Konsekuensinya: akun `server` setara root secara efektif; manager akan
dijalankan sebagai `server`, bukan root.

### 3.2 Project Compose (7 project, 9 file)
| Project | Config file | Container |
|---|---|---|
| cloudflared | /home/server/homelab/cloudflared/docker-compose.yml | cloudflared-homelab |
| cloudflared-gubay | /home/server/gubay/cloudflared-gubay/docker-compose.yml | cloudflared-tunnel |
| dockge | /home/server/dockge/docker-compose.yml | dockge-dockge-1 |
| lrcmis-laundry-project | /home/server/homelab/LRCMIS-Laundry-Project/docker-compose.yml | lrcmis-web, lrcmis-api, lrcmis-db |
| portofolio | /home/server/homelab/portofolio/docker-compose.yml | portofolio-web-1 |
| stokbarang | /home/server/gubay/stokbarang-revisi/docker-compose.yml | stokbarang-web-1, stokbarang-db-1, stokbarang-phpmyadmin-1 |
| tailscale | /home/server/homelab/tailscale/docker-compose.yml | tailscale |

Compose file yang ada tetapi project-nya **tidak berjalan**:
- `/home/server/homelab/crafty/docker-compose.yml` (image `registry.gitlab.com/crafty-controller/crafty-4:latest`)
- `/home/server/homelab/playitgg/docker-compose.yml` (image `ghcr.io/playit-cloud/playit-agent:1.0`)

Container di luar Compose:
- `elastic_cannon` — status **Exited (0)**, 2 minggu, image `faa8e0a1475f` (dangling). **Tidak disentuh.**
- `cloudflared-tunnel` memakai image **by ID** (`4955524aeaa3`, dangling) walau compose-nya menyebut tag `latest`.

Semua container berjalan `restart: unless-stopped`; `elastic_cannon` = `no`.

### 3.3 Volume & bind mount
Named volume (3):
```
lrcmis-laundry-project_lrcmis_pgdata  -> /var/lib/postgresql/data (lrcmis-db)   [aktif]
stokbarang_db_data                    -> /var/lib/mysql (stokbarang-db-1)      [aktif]
htdocs_db_data                        -> tidak dipakai container mana pun      [orphan, JANGAN dihapus]
```
Bind mount penting:
```
/home/server/dockge/data                     -> /app/data (dockge, rw)
/home/server                                  -> /home/server (dockge, rw)
/var/run/docker.sock                          -> /var/run/docker.sock (dockge, rw)
/home/server/homelab/tailscale/tailscale-state -> /var/lib/tailscale (rw, root-only)
/home/server/gubay/stokbarang-revisi          -> /var/www/html (ro)
/home/server/gubay/stokbarang-revisi/docker/initdb -> /docker-entrypoint-initdb.d (ro)
```
Disk Docker: 57 image, **16.78 GB**, reclaimable **7.37 GB**. **Tidak dilakukan prune apa pun.**

### 3.4 Image dan kemampuan cek update
Local build (tidak ada registry, harus **dilewati** checker):
`lrcmis-laundry-project-web`, `lrcmis-laundry-project-server`, `stokbarang-web`, `kisaragilice-portfolio`,
`htdocs-web`, `lrcmis-laundry-project-seed`, dan 40 image `<none>` dangling.

Image registry (bisa dicek digest-nya tanpa pull) — hasil uji 14 Nov 2026:
| Image | Status |
|---|---|
| cloudflare/cloudflared:latest | up-to-date |
| tailscale/tailscale:latest | **UPDATE tersedia** |
| postgres:17-alpine | **UPDATE tersedia** |
| mariadb:11.4 | up-to-date |
| phpmyadmin:5 | **UPDATE tersedia** |
| louislam/dockge:1 | up-to-date |
| registry.gitlab.com/crafty-controller/crafty-4:latest | **tidak bisa diverifikasi (401)** |
| ghcr.io/playit-cloud/playit-agent:1.0 | **tidak bisa diverifikasi (401)** |
| image by-ID (cloudflared-tunnel, elastic_cannon) | dilewati, tidak ada tag/registry |

Catatan: Docker Hub anonim dibatasi **100 request/jam** (saat audit tersisa 91). Dengan 4 image
Docker Hub per hari, sangat aman.

---

## 4. Audit penyimpanan & backup

### 4.1 Disk, subvolume, snapshot
```
/dev/sda  119.2G  (satu-satunya disk, SATA, model EYOTA-128GB)
├─ sda1    1G  vfat  /boot
└─ sda2  118.2G btrfs /
   ├─ @       -> /
   ├─ @home   -> /home
   ├─ @pkg    -> /var/cache/pacman/pkg
   └─ @log    -> /var/log
zram0 3.9G swap
```
- Btrfs: compress=zstd:3, ssd, discard=async.
- Data terpakai 15.58 GiB, bebas 101.76 GiB (metadata ratio 2.00).
- **Tidak ada snapshot** (`/.snapshots` tidak ada; timeshift/snapper tidak terpasang).
- `btrfs subvolume list` butuh root; daftar subvolume di atas berasal dari `findmnt`/fstab.

### 4.2 Media eksternal — TIDAK ADA
```
/mnt        kosong
/media      tidak ada
/run/media  tidak ada
USB         tidak terdeteksi (lsusb kosong)
Remote FS   tidak ada (nfs/cifs/sshfs: kosong)
```
**Kesimpulan: semua backup saat ini hanya bisa berada di `/dev/sda2`, disk yang sama dengan
sistem dan data.** Ini **bukan** perlindungan terhadap kerusakan disk, firmware, atau filesystem.
Sistem akan tetap menyebutkan keterbatasan ini di setiap laporan/notifikasi backup.

### 4.3 Ukuran data yang relevan
| Item | Ukuran |
|---|---|
| PostgreSQL `lrcmis` (9.9 MB) + pg_dump 17.11 tersedia di container | kecil |
| MariaDB stokbarang (5.8 MB, v11.4.13) | kecil |
| `/home/server/homelab` | 859 MB (520 MB = `node_modules`, harus dikecualikan) |
| `crafty/docker/config` | 34 MB (root-owned) |
| `crafty/docker/servers` | 238 MB (world data) |
| `crafty/docker/logs` | 48 MB (log, dikecualikan) |
| `LRCMIS-Laundry-Project` (tanpa node_modules) | ~19 MB |
| `stokbarang-revisi` | 648 KB |
| `/home/server/.cache` | 920 MB (dikecualikan) |
| `/var/cache/pacman/pkg` | 2.1 GB (dikecualikan, bukan data) |
| `/var/log` + journal | 60 MB (dikecualikan) |

### 4.4 File sensitif (hanya nama & permission, isi TIDAK dibaca/ditampilkan)
```
600  /home/server/homelab/LRCMIS-Laundry-Project/.env
600  /home/server/homelab/LRCMIS-Laundry-Project/server/.env
600  /home/server/homelab/tailscale/.env
644  /home/server/gubay/stokbarang-revisi/.env        <-- permission longgar (temuan)
644  /home/server/homelab/portofolio/.env             <-- permission longgar (temuan)
644  /home/server/homelab/crafty/dockercompose (tidak ada .env)
644  /home/server/dockge/data/dockge.db               <-- berisi konfigurasi stack (root-owned)
drwx------ /home/server/homelab/tailscale/tailscale-state  <-- root-only, tidak terbaca user
```
Tidak ada satu pun isi file yang dibaca ke terminal/laporan ini.

---

## 5. Audit systemd & operasi yang sudah ada

```
Timer sistem : shadow.timer, systemd-tmpfiles-clean.timer, archlinux-keyring-wkd-sync.timer
Timer user   : dockge-sync-stacks.timer  (OnBootSec=15s, OnUnitActiveSec=20s)
Linger user server : yes  -> service user tetap jalan tanpa login
Failed unit  : systemd-networkd-wait-online.service (gagal; tidak terkait Docker,
               Docker tetap jalan — NetworkManager yang dipakai)
```
`dockge-sync-stacks.service` berjalan tiap 20 detik dengan `flock -n` dan
`sync-stacks.sh --quiet`. Script itu memindai `~` dan membuat symlink di `dockge-stacks/`.
Manager baru **tidak boleh** membuat `docker-compose.yml` di `~` (agar tidak terdeteksi sebagai
stack baru oleh Dockge). Direktori `homelab-manager/` tidak akan berisi compose file.

Tidak ada cron (crontab tidak terpasang). `/home/server/.local/bin` belum ada; `PATH` standar
Arch **tidak** menyertakan `~/.local/bin`.

---

## 6. Uji kelayakan per fitur (hasil nyata, bukan asumsi)

### 6.1 Arch official update checker
- `checkupdates` tidak terpasang (paket `pacman-contrib`). Memasangnya butuh `sudo pacman -S`
  → **butuh persetujuan**.
- Uji tiruan `checkupdates` **berhasil**: salin DB lokal ke direktori temp, lalu
  `fakeroot pacman -Sy --dbpath <temp> --disable-sandbox`. Hasil: **8 update**:
  ```
  dbus 1.16.2-2 -> 1.16.4-1
  flex 2.6.4-6 -> 2.6.10-1
  libp11-kit 0.26.5-1 -> 0.26.6-1
  linux 7.2.15.arch1-1 -> 7.3.4.arch1-1
  llvm-libs 23.1.4-1 -> 23.1.5-1
  mobile-broadband-provider-info 20251101-1 -> 20261111-1
  openssh 10.6p1-3 -> 10.6p2-1
  p11-kit 0.26.5-1 -> 0.26.6-1
  ```
- Tanpa `--disable-sandbox` gagal ("Landlock ruleset could not be applied") — ini keterbatasan
  pacman 7 saat dijalankan non-root. `--disable-sandbox` aman di sini karena hanya menulis ke
  DB sementara di `/tmp`, bukan DB sistem.
- **Tidak ada** `pacman -Syu/-Sy` terhadap DB sistem, tidak ada paket berubah. Direktori temp dihapus.
- Kesimpulan: bisa menerapkan mode **tanpa root dan tanpa install paket**, dengan meniru logika
  `checkupdates`. Direkomendasikan ini.

### 6.2 AUR update checker
- `yay -Qua` diuji: hanya melakukan HTTP ke `aur.archlinux.org/rpc` (read-only), hasil **0 update**
  (opencode-beta 2.3.0-1, yay 13.1.0-1 sama dengan versi AUR).
- yay dapat menulis cache (`~/.cache/yay/vcs.json`), tapi tidak menyentuh paket/DB. Untuk
  menghindari efek samping sekecil apa pun, checker akan memakai **AUR RPC langsung via Python**
  (`pacman -Qm` → query `https://aur.archlinux.org/rpc/v5/info`), bukan memanggil yay.
  `yay -Qua` disediakan sebagai fallback manual.
- Keterbatasan yang didokumentasikan: paket `-git`/VCS tidak dibandingkan dengan commit upstream
  (hanya versi pkgver terdaftar), dan paket AUR tanpa `pkgver` valid akan dilaporkan "tidak dapat
  diverifikasi".

### 6.3 Docker image checker (evaluasi Diun vs script sendiri)
| Aspek | Diun (container) | Script registry-digest (usulan) |
|---|---|---|
| Container baru | ya (dan mount docker.sock) | tidak |
| Perubahan pada system | perlu container + volume + compose baru | tidak ada |
| Pull image | tidak (jika `watch` saja) | tidak |
| Akses socket | perlu (read-only) | tidak perlu |
| Menangani image lokal | perlu filter | otomatis dilewati (tanpa RepoDigests) |
| Kompleksitas | rendah | sedang (token Docker Hub/GHCR/GitLab) |
| Rate limit | sama (registry) | sama, dicek 1×/hari |

Uji script: 6/8 image berhasil diverifikasi tanpa pull; 2 registry menjawab 401
(GitLab crafty, GHCR playit) → akan dilaporkan sebagai **"tidak dapat diverifikasi"**, bukan
update palsu. Image build lokal & image by-ID dilewati, dengan penjelasan di laporan.

**Rekomendasi: script sendiri.** Diun tetap didokumentasikan sebagai alternatif bila Anda ingin
solusi pihak ketiga (butuh persetujuan karena menambah container dan akses socket).

### 6.4 Telegram
`https://api.telegram.org` terjangkau (respons 401 tanpa token = normal). Token/chat ID belum ada;
akan disimpan di `config/telegram.env` (mode 600, owner server) dan dibaca oleh Python, bukan
argumen `curl` (agar token tidak muncul di `ps`/log).

### 6.5 Kebutuhan permission per fitur
| Fitur | Root? | Alasan |
|---|---|---|
| Arch official check | tidak (fakeroot + temp DB) | DB sementara di /tmp |
| AUR check | tidak | HTTP read-only |
| Docker check | tidak | grup docker + registry API |
| Telegram | tidak | HTTP |
| Backup DB | tidak | `docker exec pg_dump` / `mariadb-dump` |
| Backup file project | tidak | owner `server` |
| Backup `crafty/docker` | tidak | world-readable (root-owned) |
| Backup `tailscale-state` | **ya** (root-only 700) | keputusan Anda: skip atau minta root |
| Btrfs snapshot | **ya** | tidak diusulkan |
| systemd timer | tidak | user unit + linger sudah aktif |

---

## 7. Risiko & batasan yang harus disepakati

1. **Backup hanya di disk yang sama** — kegagalan `/dev/sda` menghilangkan data **dan** backup.
2. **Timezone UTC** — jam di notifikasi akan UTC kecuali diubah, atau script mengonversi ke WIB.
3. **Dua image tidak bisa diverifikasi** tanpa kredensial registry (crafty GitLab, playit GHCR).
4. **Image `latest`** tidak memberi jaminan kompatibilitas; update hanya diberitahukan, tidak dipasang.
5. **`tailscale-state` root-only** — tanpa root, state Tailscale tidak ikut ter-backup (bisa re-auth).
6. **Docker group = root-equivalent** — kompromi akun `server` berdampak besar. Manager tidak
   menambah permukaan serangan (tanpa port terbuka, tanpa setuid).
7. **`.env` stokbarang & portofolio mode 644** — berisi kredensial dan dapat dibaca user lain.
   Tidak diubah tanpa persetujuan; akan disertakan di backup dengan permission 600.
8. **Update kernel** akan muncul di notifikasi; reboot **tidak** dilakukan otomatis dan tidak
   dijadwalkan oleh manager.
9. **Docker Hub rate limit 100/jam** — cukup untuk 1×/hari, tetapi bila gagal akan dilaporkan
   sebagai kegagalan pemeriksaan, bukan "tidak ada update".

---

## 8. Rencana implementasi (menunggu persetujuan)

### 8.1 Struktur yang diusulkan
```
/home/server/homelab-manager/
├── bin/homelab-manager          # dispatcher (bash tipis)
├── config/
│   ├── manager.conf             # non-secret: interval, retention, notifikasi
│   └── telegram.env             # token & chat id, mode 600
├── scripts/
│   ├── lib/common.py            # config loader, notifier, timezone, state
│   ├── check_arch.py            # official (fakeroot temp DB) + AUR RPC
│   ├── check_docker.py          # registry digest check
│   ├── backup.py                # compose/env/db/config backup + retention
│   ├── report.py                # status & laporan
│   └── test_telegram.py
├── state/                       # hasil pemeriksaan terakhir (JSON)
├── backups/
│   ├── daily/  weekly/          # arsip .tar.zst + dump DB
├── logs/
├── reports/
└── systemd/                     # unit user, di-link ke ~/.config/systemd/user
```
`state/` ditambahkan di luar daftar awal agar hasil pemeriksaan terakhir bisa dibaca
`homelab-manager status` tanpa mengulang pemeriksaan. Bila Anda ingin persis 6 direktori,
state akan disimpan di `logs/state/`.

### 8.2 Command
```
homelab-manager status          # ringkas, tanpa network
homelab-manager check           # arch + docker check, kirim notifikasi bila perlu
homelab-manager check arch      # hanya Arch
homelab-manager check docker    # hanya Docker
homelab-manager backup          # backup manual (menunggu persetujuan strategi)
homelab-manager report          # laporan lengkap (juga opsional dikirim Telegram)
homelab-manager test-telegram   # uji koneksi, token tidak ditampilkan
homelab-manager timers          # status timer
```
Tidak ada subcommand yang melakukan upgrade/pull/restart.

Pemasangan command: symlink `bin/homelab-manager` → `/home/server/.local/bin/homelab-manager`
beserta penambahan `~/.local/bin` ke `PATH` fish. **Butuh persetujuan** karena mengubah konfigurasi shell.
Alternatif tanpa mengubah shell: alias/abbr fish, atau panggil path absolut.

### 8.3 Notifikasi (dedupe)
- Ada update → kirim. Bila update sama dengan pemeriksaan sebelumnya → kirim ulang maksimal
  1×/24 jam (bisa diubah).
- Tidak ada update → **tidak** kirim (opsional ringkasan mingguan, default mati).
- Gagal → selalu kirim, dedupe 1 jam.
- Backup → selalu kirim (berhasil/gagal) atau hanya gagal (bisa dikonfigurasi).

### 8.4 Backup (usulan, menunggu keputusan penyimpanan)
Isi arsip:
- 9 compose file + symlink map `dockge-stacks` (dicatat sebagai daftar, tidak diubah).
- `.env` sensitif (disimpan di arsip mode 600) + `.env.example`.
- `dockge/data/dockge.db` (backup SQLite konsisten via `sqlite3 .backup`).
- `crafty/docker/config` (+ opsional `servers/`), tanpa `logs/`.
- `pg_dump -Fc` lrcmis dan `mariadb-dump --single-transaction` stokbarang (tanpa stop container).
- Kode project tanpa `node_modules`, tanpa `dist/build`, tanpa `.cache`.
- Manifest JSON (daftar isi, ukuran, SHA256, versi image, commit git) untuk verifikasi.
Tidak termasuk: image Docker, `node_modules`, cache, `/var/log`, `pacman` cache,
`htdocs_db_data` (kecuali Anda minta), `tailscale-state` (kecuali dengan root).
Retensi: `keep_daily=7`, `keep_weekly=4` (konfigurabel), cek ruang bebas minimum (mis. 10 GB)
sebelum mulai, `flock` agar tidak tumpang tindih.

### 8.5 Jadwal (Asia/Jakarta, ditulis eksplisit di `OnCalendar`)
| Unit | Jadwal | Root |
|---|---|---|
| arch-check.timer | harian 06:00 WIB | tidak |
| docker-check.timer | harian 06:15 WIB | tidak |
| backup.timer | harian 02:30 WIB (atau mingguan) | tidak |
| report.timer | Senin 07:00 WIB (opsional) | tidak |
Semua: `Persistent=true`, `RandomizedDelaySec`, `flock`, `Nice`/`IOSchedulingClass` untuk backup.
systemd 262 mendukung timezone pada `OnCalendar`, jadi jam WIB tetap benar walau sistem UTC.

### 8.6 Urutan eksekusi setelah persetujuan
1. Phase 2: buat struktur + `bin/homelab-manager` + config (tanpa timer).
2. Phase 3: Telegram + `test-telegram` (token diisi Anda, bukan oleh saya di chat).
3. Phase 4: checker Arch & Docker; jalankan manual; verifikasi tidak ada perubahan paket/image.
4. Phase 5: backup setelah strategi penyimpanan disetujui; verifikasi restore ke direktori uji.
5. Phase 6: unit systemd; `systemctl --user start` manual dulu, lalu enable.
6. Phase 7: verifikasi akhir + README.

---

## 9. Yang saya butuhkan dari Anda

1. **Penyimpanan backup**: apakah akan memasang disk/USB eksternal, memakai remote (butuh kredensial),
   atau menyetujui backup lokal sementara dengan peringatan?
2. **Timezone**: biarkan sistem UTC dan tampilkan WIB di notifikasi (rekomendasi, tanpa sudo),
   atau ubah sistem ke `Asia/Jakarta` (butuh sudo)?
3. **Checker Arch**: pakai logika `checkupdates` sendiri dengan fakeroot (rekomendasi, tanpa install),
   atau izinkan `sudo pacman -S pacman-contrib`?
4. **Checker Docker**: script registry-digest (rekomendasi, tanpa container baru), atau Diun?
5. **Registry privat**: beri token read-only untuk GitLab/GHCR, atau biarkan dilaporkan
   "tidak dapat diverifikasi"?
6. **Cakupan backup**: sertakan `crafty/servers` (238 MB) dan `crafty/config` (34 MB)?
   Sertakan `.git`? Sertakan volume orphan `htdocs_db_data`?
7. **Command**: boleh menambah symlink di `~/.local/bin` + entri `PATH` fish?
8. **`tailscale-state`**: lewati (re-auth bila perlu) atau backup dengan root?
9. **Timer**: aktifkan setelah uji manual (default), dan apakah laporan mingguan dikirim ke Telegram?

Setelah keputusan di atas, saya lanjut ke Phase 2 tanpa menyentuh project Docker yang ada.
