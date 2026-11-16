# Phase 2–6 — Laporan Implementasi & Verifikasi

Tanggal: 15 November 2026 (00:15–00:20 WIB)
Status: sistem terpasang, checker & backup berfungsi, **timer belum diaktifkan**.

## 1. Yang dibuat

Lihat `README.md` §1. Ringkas:

- `bin/homelab-manager` (dispatcher), `scripts/*.py`, `scripts/lib/common.py`
- `config/manager.conf` (600), `config/telegram.env` (600, belum diisi)
- `state/state.json` (600), `logs/manager.log` (600)
- `backups/daily` + `backups/weekly` (700)
- 8 unit systemd user (service + timer) di `systemd/`
- Symlink `~/.local/bin/homelab-manager` + `PATH` di `~/.config/fish/config.fish`
- `README.md`

## 2. Hasil uji

| Uji | Perintah | Hasil |
|---|---|---|
| Arch check | `homelab-manager check arch` | 8 update resmi, 0 AUR, 2,7 s |
| Docker check | `homelab-manager check docker` | 8 image: 3 update, 5 up-to-date, 6 dilewati, 10 s |
| Status | `homelab-manager status` | data benar, jam WIB |
| Backup dry-run | `homelab-manager backup --dry-run` | rencana benar, tanpa menulis |
| Backup nyata | `systemctl --user start homelab-manager-backup.service` | arsip 1,5 MB, 50 entri, 27 s, PG+MariaDB OK |
| Verifikasi arsip | `sha256sum -c`, `zstd -t`, `tar -tf` | OK |
| Validasi dump PG | `pg_restore --list` | 214 TOC entries |
| Validasi dump MariaDB | cek header + `CREATE TABLE` | 204 tabel |
| Isolasi secret | cek isi `sources.tar` | 0 file `.env`, 0 `node_modules` |
| systemd | `systemctl --user start ...` (4 service) | semua `Result=success`, `ExecMainStatus=0` |
| systemd verify | `systemd-analyze verify --user` | lolos |

Hardening unit yang terbukti tidak mengganggu fungsi:
`NoNewPrivileges=yes`, `PrivateTmp=yes`, `ProtectSystem=strict`,
`ProtectHome=read-only`, `ReadWritePaths=/home/server/homelab-manager`.

## 3. Bukti tidak ada perubahan pada layanan

- `pacman.log`: tidak ada transaksi baru sejak 13 Nov (sebelum implementasi).
- Container: 11 running (uptime tetap, tidak ada restart) + 1 exited (`elastic_cannon`).
- `docker images`: jumlah tidak berubah; tidak ada pull.
- Tidak ada file di `/home/server/homelab`, `/home/server/gubay`,
  `/home/server/dockge`, `/home/server/dockge-stacks` yang berubah
  (`find -newermt '2026-11-14 16:20'` kosong).
- `Tegar_p` tetap kosong.
- Timer manager: `linked` tetapi **inactive**; hanya `dockge-sync-stacks.timer` yang aktif.

## 4. Keputusan yang sudah diterapkan

- Backup lokal sementara + peringatan di setiap notifikasi/laporan.
- Sistem tetap UTC; tampilan WIB.
- Checker Arch meniru `checkupdates` (fakeroot + DB sementara), tanpa install paket.
- Checker Docker memakai registry digest sendiri, tanpa Diun/container baru.
- Cakupan backup default: compose, env, kode (tanpa `node_modules`), dockge DB,
  crafty config, dump PostgreSQL & MariaDB. Tanpa crafty servers, `.git`,
  `htdocs_db_data`, dan `tailscale-state`.
- Command `homelab-manager` via `~/.local/bin` + `PATH` fish.

## 5. Sisa pekerjaan (Phase 3 & 7)

1. Isi `config/telegram.env` (token + chat ID) lalu `homelab-manager test-telegram`.
2. Kirim ulang notifikasi yang tertunda: `homelab-manager check`.
3. Setelah notifikasi terbukti masuk, aktifkan timer:

```bash
systemctl --user enable --now homelab-manager-arch.timer
systemctl --user enable --now homelab-manager-docker.timer
systemctl --user enable --now homelab-manager-backup.timer
systemctl --user enable --now homelab-manager-report.timer
homelab-manager timers
```

4. Verifikasi jadwal (`NEXT` harus 06:00/06:30/02:30 WIB dan Senin 07:00 WIB).
5. Backup tersimpan hanya di disk lokal; rencanakan media eksternal untuk
   perlindungan nyata.
