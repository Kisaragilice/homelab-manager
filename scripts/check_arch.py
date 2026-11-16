#!/usr/bin/env python3
"""Pemeriksa update Arch Linux (official + AUR) — notification-only.

Official:
    Meniru cara kerja `checkupdates` dari pacman-contrib: menyalin database
    lokal ke direktori sementara, menyinkronkan database ke direktori itu
    (bukan ke /var/lib/pacman), lalu membandingkan versi. Tidak ada operasi
    upgrade dan database sistem tidak disentuh.

AUR:
    `pacman -Qm` (read-only) lalu query AUR RPC v5. Tidak memanggil yay,
    sehingga tidak ada cache/DB yang berubah.

Exit code: 0 = pemeriksaan berhasil, 1 = gagal (untuk status systemd).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import common  # noqa: E402

AUR_RPC = "https://aur.archlinux.org/rpc/v5/info"
MAX_DETAIL = 25


def check_official(cfg) -> tuple[list[dict], list[str]]:
    errors: list[str] = []
    updates: list[dict] = []

    for tool in ("fakeroot", "pacman"):
        if shutil.which(tool) is None:
            raise RuntimeError(f"perintah '{tool}' tidak ditemukan")

    pacman_local = Path("/var/lib/pacman/local")
    if not pacman_local.is_dir():
        raise RuntimeError("database lokal pacman tidak ditemukan")

    timeout = cfg.getint("arch", "sync_timeout", fallback=300)
    tmp = common.temp_dir("hm-pacman-")
    try:
        shutil.copytree(pacman_local, Path(tmp) / "local", symlinks=True)
        sync = common.run(
            [
                "fakeroot", "pacman", "-Sy",
                "--dbpath", tmp,
                "--logfile", os.path.join(tmp, "pacman.log"),
                "--disable-sandbox",
                "--noconfirm",
            ],
            timeout=timeout,
        )
        if sync.returncode != 0:
            detail = (sync.stderr or sync.stdout).strip().splitlines()
            raise RuntimeError("sinkronisasi DB sementara gagal: " + (detail[-1] if detail else "tanpa pesan"))

        query = common.run(
            ["fakeroot", "pacman", "-Qu", "--dbpath", tmp, "--disable-sandbox"],
            timeout=120,
        )
        if query.returncode not in (0, 1):  # 1 = tidak ada update
            detail = (query.stderr or query.stdout).strip().splitlines()
            raise RuntimeError("pemeriksaan paket gagal: " + (detail[-1] if detail else "tanpa pesan"))

        for line in query.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            if line.startswith("[ignored]"):
                line = line[len("[ignored]"):].strip()
            parts = line.split()
            # format: nama versi_lama -> versi_baru
            if len(parts) >= 4 and parts[-2] == "->":
                updates.append({"name": parts[0], "old": parts[1], "new": parts[3]})
            elif len(parts) == 3 and parts[1] == "->":
                updates.append({"name": parts[0], "old": "?", "new": parts[2]})
        updates.sort(key=lambda u: u["name"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    return updates, errors


def check_aur(cfg) -> tuple[list[dict], list[str]]:
    errors: list[str] = []
    updates: list[dict] = []

    try:
        foreign = common.run(["pacman", "-Qm"], timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [], [f"tidak dapat menjalankan pacman -Qm: {exc}"]
    if foreign.returncode != 0:
        return [], ["pacman -Qm gagal"]

    installed = {}
    for line in foreign.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2:
            installed[parts[0]] = parts[1]
    if not installed:
        return [], []

    names = sorted(installed)
    remote: dict[str, str] = {}
    for i in range(0, len(names), 50):
        batch = names[i:i + 50]
        query = urllib.parse.urlencode([(("arg[]"), n) for n in batch])
        try:
            with urllib.request.urlopen(f"{AUR_RPC}?{query}", timeout=30) as resp:
                data = json.load(resp)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"AUR RPC gagal: {type(exc).__name__}")
            continue
        for row in data.get("results", []):
            remote[row.get("Name", "")] = row.get("Version", "")
        for name in batch:
            if name not in remote:
                errors.append(f"{name}: tidak ditemukan di AUR (mungkin dihapus)")

    for name, current in installed.items():
        new = remote.get(name)
        if not new:
            continue
        try:
            cmp = common.run(["vercmp", current, new], timeout=10)
            if cmp.returncode == 0 and cmp.stdout.strip().isdigit() and int(cmp.stdout.strip()) < 0:
                updates.append({"name": name, "old": current, "new": new})
        except (OSError, subprocess.TimeoutExpired):
            errors.append(f"{name}: vercmp gagal")
    updates.sort(key=lambda u: u["name"])
    return updates, errors


def format_message(cfg, official, aur, total) -> str:
    lines = ["Arch Linux Update Available", ""]
    lines.append(f"Official Packages: {len(official)} updates")
    lines.append(f"AUR Packages: {len(aur)} updates")
    lines.append("")
    lines.append(f"Total: {total} updates")
    lines.append("")

    if official:
        lines.append("Official:")
        for item in official[:MAX_DETAIL]:
            lines.append(f"- {item['name']} {item['old']} -> {item['new']}")
        if len(official) > MAX_DETAIL:
            lines.append(f"- ... dan {len(official) - MAX_DETAIL} paket lain")
        lines.append("")

    if aur:
        lines.append("AUR:")
        for item in aur[:MAX_DETAIL]:
            lines.append(f"- {item['name']} {item['old']} -> {item['new']}")
        if len(aur) > MAX_DETAIL:
            lines.append(f"- ... dan {len(aur) - MAX_DETAIL} paket lain")
        lines.append("")

    lines.append(f"Server: {cfg.get('general', 'server_name', fallback='Arch Homelab')}")
    lines.append(f"Checked: {common.fmt_wib(common.now(cfg), cfg)}")
    lines.append("")
    lines.append("No packages have been updated.")
    lines.append("Manual approval is required.")
    return "\n".join(lines)


def main() -> int:
    cfg = common.load_config()
    if not cfg.getboolean("arch", "enabled", fallback=True):
        print("arch checker dinonaktifkan di config")
        return 0

    try:
        with common.FileLock(cfg, "arch-check"):
            state = common.load_state(cfg)
            official, official_errors = [], []
            aur, aur_errors = [], []
            fatal = None
            try:
                official, official_errors = check_official(cfg)
            except Exception as exc:  # noqa: BLE001
                fatal = f"{type(exc).__name__}: {exc}"

            if fatal is None and cfg.getboolean("arch", "aur_enabled", fallback=True):
                aur, aur_errors = check_aur(cfg)

            errors = official_errors + aur_errors
            ok = fatal is None
            total = len(official) + len(aur)
            entry = state.setdefault("arch", {})
            entry.update(
                {
                    "checked_at": common.iso(common.now(cfg)),
                    "ok": ok,
                    "official_count": len(official),
                    "aur_count": len(aur),
                    "official": official,
                    "aur": aur,
                    "errors": errors,
                    "error": fatal,
                }
            )
            entry["last_success_at"] = common.iso(common.now(cfg)) if ok else entry.get("last_success_at")

            if fatal:
                common.log(cfg, f"arch check GAGAL: {fatal}")
                text = (
                    "Homelab Maintenance Alert — Check Failed\n\n"
                    "Component: Arch Linux update check\n"
                    f"Reason: {fatal}\n"
                    f"Server: {cfg.get('general', 'server_name', fallback='Arch Homelab')}\n"
                    f"Checked: {common.fmt_wib(common.now(cfg), cfg)}\n\n"
                    "No packages have been updated."
                )
                fp = common.fingerprint(["arch-fail", fatal])
                common.notify_or_log(
                    cfg, state, "arch-failure", text, fp,
                    repeat_hours=max(1, cfg.getint("notify", "failure_repeat_minutes", fallback=60) // 60),
                )
            elif total:
                common.log(cfg, f"arch check: {len(official)} official, {len(aur)} AUR update")
                text = format_message(cfg, official, aur, total)
                fp = common.fingerprint([[u["name"], u["new"]] for u in official + aur])
                common.notify_or_log(cfg, state, "arch-updates", text, fp)
            else:
                common.log(cfg, "arch check: tidak ada update")
                if cfg.getboolean("notify", "notify_no_updates", fallback=False):
                    text = (
                        "Arch Linux Update Status\n\n"
                        "Official Packages: 0 updates\nAUR Packages: 0 updates\n\n"
                        f"Server: {cfg.get('general', 'server_name', fallback='Arch Homelab')}\n"
                        f"Checked: {common.fmt_wib(common.now(cfg), cfg)}\n\n"
                        "System is up to date."
                    )
                    common.notify_or_log(
                        cfg, state, "arch-status", text,
                        common.fingerprint(["arch-ok", common.now(cfg).date().isoformat()]),
                    )

            if errors:
                common.log(cfg, "arch check catatan: " + "; ".join(errors[:5]))

            common.save_state(cfg, state)

            print(f"Official updates : {len(official)}")
            for item in official:
                print(f"  - {item['name']} {item['old']} -> {item['new']}")
            print(f"AUR updates      : {len(aur)}")
            for item in aur:
                print(f"  - {item['name']} {item['old']} -> {item['new']}")
            if fatal:
                print(f"ERROR: {fatal}", file=sys.stderr)
            for err in errors:
                print(f"WARN: {err}", file=sys.stderr)
            return 0 if ok else 1
    except RuntimeError as exc:
        common.log(cfg, f"arch check tidak dijalankan: {exc}")
        print(f"arch check tidak dijalankan: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
