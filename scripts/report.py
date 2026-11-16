#!/usr/bin/env python3
"""Laporan maintenance untuk dibaca via SSH atau dikirim ke Telegram.

`--short` dipakai oleh `homelab-manager status` (ringkas, tetap membaca state).
`--notify` mengirim ringkasan ke Telegram (opsional, untuk timer mingguan).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import common  # noqa: E402

MAX_TELEGRAM = 3800


def running_kernel() -> str:
    try:
        return os.uname().release
    except AttributeError:  # pragma: no cover
        return "?"


def installed_kernel() -> str | None:
    try:
        proc = common.run(["pacman", "-Q", "linux"], timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    parts = proc.stdout.split()
    return parts[1] if len(parts) > 1 else None


def docker_summary() -> dict:
    rows = common.docker_containers()
    states: dict[str, int] = {}
    for row in rows:
        state = (row.get("State") or "unknown").lower()
        states[state] = states.get(state, 0) + 1
    return {
        "total": len(rows),
        "running": states.get("running", 0),
        "exited": states.get("exited", 0),
        "restarting": states.get("restarting", 0),
        "other": {k: v for k, v in states.items() if k not in {"running", "exited", "restarting"}},
    }


def docker_reachable() -> bool:
    try:
        proc = common.run(["docker", "version", "--format", "{{.Server.Version}}"], timeout=15)
        return proc.returncode == 0 and bool(proc.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        return False


def last_check_lines(cfg, state) -> list[str]:
    lines = []
    arch = state.get("arch") or {}
    docker = state.get("docker") or {}
    backup = state.get("backup") or {}

    if arch:
        checked = common.parse_iso(arch.get("checked_at"))
        status = "OK" if arch.get("ok") else "GAGAL"
        if not arch.get("ok") and arch.get("error"):
            status += f" ({arch['error'][:80]})"
        lines.append(f"- Terakhir diperiksa : {common.fmt_wib(checked, cfg)} [{status}]")
        lines.append(f"- Update resmi       : {arch.get('official_count', 0)}")
        lines.append(f"- Update AUR         : {arch.get('aur_count', 0)}")
        for item in (arch.get("official") or [])[:8]:
            lines.append(f"    * {item['name']} {item['old']} -> {item['new']}")
        for item in (arch.get("aur") or [])[:5]:
            lines.append(f"    * {item['name']} {item['old']} -> {item['new']}")
        if arch.get("errors"):
            lines.append(f"    catatan: {arch['errors'][0][:100]}")
    else:
        lines.append("- Belum pernah diperiksa (jalankan: homelab-manager check)")

    lines.append("")
    lines.append("DOCKER IMAGE")
    if docker:
        checked = common.parse_iso(docker.get("checked_at"))
        lines.append(f"- Terakhir diperiksa : {common.fmt_wib(checked, cfg)} [{'OK' if docker.get('ok') else 'GAGAL'}]")
        lines.append(f"- Image update       : {docker.get('update_count', 0)}")
        for item in (docker.get("updates") or [])[:8]:
            lines.append(f"    * [{item['project']}] {item['image']}")
        if docker.get("errors"):
            lines.append(f"    catatan: {len(docker['errors'])} image tidak dapat diverifikasi")
    else:
        lines.append("- Belum pernah diperiksa")

    lines.append("")
    lines.append("BACKUP")
    if backup:
        at = common.parse_iso(backup.get("finished_at") or backup.get("started_at"))
        lines.append(f"- Terakhir            : {common.fmt_wib(at, cfg)} [{'OK' if backup.get('ok') else 'GAGAL'}]")
        if backup.get("archive"):
            lines.append(f"- Arsip               : {Path(backup['archive']).name}")
        if backup.get("size"):
            lines.append(f"- Ukuran              : {common.human_size(backup['size'])}")
        if backup.get("error"):
            lines.append(f"- Error               : {backup['error'][:120]}")
        if not backup.get("ok", True):
            pass
        lines.append("- Catatan             : hanya di disk lokal (bukan proteksi kegagalan disk)")
    else:
        lines.append("- Belum pernah dijalankan")
    return lines


def build_report(cfg, state, short: bool = False) -> str:
    now = common.now(cfg)
    name = cfg.get("general", "server_name", fallback="Arch Homelab")
    lines = [f"Homelab Maintenance {'Status' if short else 'Report'} — {name}", ""]

    lines.append("SERVER")
    lines.append(f"- Waktu    : {common.fmt_wib(now, cfg)}")
    lines.append(f"- Uptime   : {common.uptime_text()}")
    try:
        lines.append(f"- Load     : {os.getloadavg()[0]:.2f} / {os.getloadavg()[1]:.2f} / {os.getloadavg()[2]:.2f}")
    except OSError:
        pass
    lines.append(f"- RAM      : {common.memory_text()}")
    lines.append(f"- Disk /   : {common.disk_text('/')}")
    if shutil.disk_usage("/").free < 10 * 1024**3:
        lines.append("- PERINGATAN: ruang disk tersisa < 10 GB")

    rk = running_kernel()
    ik = installed_kernel()
    normalized = rk.replace("-", ".", 1)  # 7.2.15-arch1-1 -> 7.2.15.arch1-1
    if ik and not normalized.startswith(ik):
        lines.append(f"- Kernel   : berjalan {rk}, terpasang linux {ik} (reboot manual diperlukan)")
    else:
        lines.append(f"- Kernel   : {rk}")

    docker = docker_summary() if docker_reachable() else None
    if docker:
        lines.append(
            f"- Docker   : {docker['running']} running, {docker['exited']} exited, "
            f"{docker['total']} total container"
        )
    else:
        lines.append("- Docker   : daemon tidak dapat dihubungi")

    lines.append("")
    lines.append("ARCH LINUX")
    lines.extend(last_check_lines(cfg, state))

    if short:
        return "\n".join(lines[:40])

    lines.append("")
    lines.append("TINDAKAN YANG DISARANKAN")
    arch = state.get("arch") or {}
    dstate = state.get("docker") or {}
    backup = state.get("backup") or {}
    actions = []
    if (arch.get("official_count") or 0) + (arch.get("aur_count") or 0) > 0:
        actions.append(f"{arch.get('official_count', 0)} paket resmi + {arch.get('aur_count', 0)} AUR menunggu review manual")
    if dstate.get("update_count"):
        actions.append(f"{dstate['update_count']} image Docker punya versi lebih baru")
    if arch and not arch.get("ok"):
        actions.append("pemeriksaan update Arch gagal — periksa log")
    if dstate and not dstate.get("ok"):
        actions.append("pemeriksaan update Docker gagal — periksa log")
    if backup and not backup.get("ok", True):
        actions.append("backup terakhir gagal — periksa log")
    if not backup:
        actions.append("backup belum pernah dijalankan")
    if not actions:
        actions.append("tidak ada tindakan mendesak")
    for item in actions:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("Tidak ada paket/image yang diubah otomatis oleh sistem ini.")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    cfg = common.load_config()
    state = common.load_state(cfg)
    short = "--short" in argv
    as_json = "--json" in argv
    notify = "--notify" in argv

    if as_json:
        data = {
            "generated_at": common.iso(common.now(cfg)),
            "server_name": cfg.get("general", "server_name", fallback="Arch Homelab"),
            "uptime": common.uptime_text(),
            "memory": common.memory_text(),
            "disk": common.disk_text("/"),
            "kernel_running": running_kernel(),
            "kernel_installed": installed_kernel(),
            "docker": docker_summary() if docker_reachable() else None,
            "arch": state.get("arch"),
            "docker_image": state.get("docker"),
            "backup": state.get("backup"),
        }
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0

    text = build_report(cfg, state, short=short)
    print(text)

    if notify:
        payload = text if len(text) <= MAX_TELEGRAM else text[:MAX_TELEGRAM] + "\n… (dipotong)"
        fp = common.fingerprint(["report", common.now(cfg).date().isoformat()])
        common.notify_or_log(cfg, state, "report", payload, fp, repeat_hours=0)
        common.save_state(cfg, state)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
