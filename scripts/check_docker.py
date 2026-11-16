#!/usr/bin/env python3
"""Pemeriksa update image Docker — notification-only.

Prinsip:
  * Tidak melakukan `docker pull`, tidak recreate/restart container.
  * Membandingkan digest manifest di registry dengan RepoDigests image lokal.
  * Image hasil build lokal (tanpa RepoDigests) dan image yang dirujuk lewat ID
    otomatis dilewati agar tidak menimbulkan notifikasi palsu.
  * Hanya registry publik (anonim). Registry privat dilaporkan sebagai
    "tidak dapat diverifikasi", bukan "update tersedia".

Exit code: 0 = pemeriksaan berhasil, 1 = gagal.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import common  # noqa: E402

ACCEPT = ", ".join(
    [
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.docker.distribution.manifest.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
    ]
)

DOCKER_HUB = "registry-1.docker.io"


def parse_image(ref: str) -> tuple[str, str, str] | None:
    """Kembalikan (registry_host, repository, tag)."""
    if "@" in ref:
        ref = ref.split("@", 1)[0]
    tag = "latest"
    name = ref
    last = ref.rsplit("/", 1)[-1]
    if ":" in last:
        name, _, tag = ref.rpartition(":")
    parts = name.split("/")
    if len(parts) > 1 and ("." in parts[0] or ":" in parts[0] or parts[0] == "localhost"):
        host = parts[0]
        repo = "/".join(parts[1:])
    else:
        host = DOCKER_HUB
        repo = name if len(parts) > 1 else f"library/{name}"
    return host, repo, tag


def fetch_token(host: str, repo: str) -> str | None:
    if host == DOCKER_HUB:
        url = f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{repo}:pull"
    elif host == "ghcr.io":
        url = f"https://ghcr.io/token?scope=repository:{repo}:pull"
    elif host == "registry.gitlab.com":
        url = f"https://gitlab.com/jwt/auth?service=container_registry&scope=repository:{repo}:pull"
    else:
        return None
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:
            data = json.load(resp)
        return data.get("token") or data.get("access_token")
    except Exception:  # noqa: BLE001
        return None


def registry_digest(host: str, repo: str, tag: str, timeout: int) -> tuple[str | None, str | None]:
    """Kembalikan (digest, error). Tidak mengunduh layer apa pun."""
    token = fetch_token(host, repo)
    url = f"https://{host}/v2/{repo}/manifests/{urllib.parse.quote(tag, safe='')}"
    req = urllib.request.Request(url, method="GET")
    req.add_header("Accept", ACCEPT)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            digest = resp.headers.get("Docker-Content-Digest")
            resp.read(1)  # cukup untuk menutup koneksi, bukan mengunduh image
            if not digest:
                return None, "registry tidak mengirim Docker-Content-Digest"
            return digest.strip(), None
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            return None, "butuh autentikasi registry (privat / anonim ditolak)"
        if exc.code == 404:
            return None, f"tag '{tag}' tidak ditemukan di registry"
        if exc.code == 429:
            return None, "rate limit registry tercapai"
        return None, f"registry HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001
        return None, f"tidak dapat menghubungi registry ({type(exc).__name__})"


def compose_scan(cfg) -> tuple[dict[str, str], set[str]]:
    """Pindai compose file: (image -> project, set image hasil build lokal)."""
    roots = cfg.get(
        "docker", "compose_roots",
        fallback="/home/server/homelab,/home/server/gubay,/home/server/dockge",
    )
    images: dict[str, str] = {}
    built: set[str] = set()
    seen: set[Path] = set()
    for root in [r.strip() for r in roots.split(",") if r.strip()]:
        base = Path(root)
        if not base.is_dir():
            continue
        candidates = sorted(base.glob("*/docker-compose.yml")) + sorted(base.glob("*/compose.y*ml"))
        for path in candidates:
            real = path.resolve()
            if real in seen:
                continue
            seen.add(real)
            try:
                proc = common.run(
                    ["docker", "compose", "-f", str(path), "config", "--format", "json"], timeout=30
                )
            except (OSError, subprocess.TimeoutExpired):
                continue
            if proc.returncode != 0:
                continue
            try:
                data = json.loads(proc.stdout)
            except json.JSONDecodeError:
                continue
            project = data.get("name") or path.parent.name
            for service, spec in (data.get("services") or {}).items():
                image = (spec or {}).get("image")
                is_build = bool((spec or {}).get("build"))
                if not image and is_build:
                    image = f"{project}-{service}"
                if image:
                    images.setdefault(image, project)
                    if is_build:
                        built.add(image)
    return images, built


def main() -> int:
    cfg = common.load_config()
    if not cfg.getboolean("docker", "enabled", fallback=True):
        print("docker checker dinonaktifkan di config")
        return 0
    if shutil.which("docker") is None:
        print("docker tidak ditemukan", file=sys.stderr)
        return 1

    timeout = cfg.getint("docker", "timeout", fallback=25)
    skip_terms = [s.strip() for s in cfg.get("docker", "skip_images", fallback="").split(",") if s.strip()]

    try:
        with common.FileLock(cfg, "docker-check"):
            state = common.load_state(cfg)
            containers = common.docker_containers()
            compose_only, built_images = compose_scan(cfg)

            usage: dict[str, dict] = {}
            for row in containers:
                image = (row.get("Image") or "").strip()
                if not image:
                    continue
                usage.setdefault(image, {"containers": [], "project": row.get("project") or "standalone"})
                usage[image]["containers"].append(row.get("Names", "?"))
                if not usage[image].get("project"):
                    usage[image]["project"] = row.get("project") or "standalone"

            for image, project in compose_only.items():
                usage.setdefault(image, {"containers": [], "project": project})

            updates, up_to_date, skipped, errors = [], [], [], []
            checked = 0

            for image in sorted(usage):
                info = usage[image]
                project = info.get("project") or "tidak diketahui"
                container_names = ",".join(sorted(info.get("containers") or [])) or "-"

                if any(term in image for term in skip_terms):
                    skipped.append({"image": image, "reason": "dikecualikan lewat config"})
                    continue
                if common.is_image_id(image):
                    skipped.append({"image": image, "reason": "dirujuk lewat image ID (tidak ada tag/registry)"})
                    continue

                digests = common.docker_image_digests(image)
                if not digests:
                    skipped.append({"image": image, "reason": "image build lokal / tidak punya RepoDigests"})
                    continue
                if image in built_images:
                    skipped.append({"image": image, "reason": "image hasil build lokal (compose build), tidak dicek ke registry"})
                    continue

                parsed = parse_image(image)
                if not parsed:
                    skipped.append({"image": image, "reason": "referensi image tidak valid"})
                    continue
                host, repo, tag = parsed

                local_set = {d.split("@", 1)[1] for d in digests if "@" in d}
                remote, err = registry_digest(host, repo, tag, timeout)
                checked += 1
                if err:
                    errors.append({"image": image, "project": project, "error": err})
                    skipped.append({"image": image, "reason": err})
                    continue
                if remote in local_set:
                    up_to_date.append({"image": image, "project": project, "tag": tag})
                else:
                    updates.append(
                        {
                            "image": image,
                            "project": project,
                            "tag": tag,
                            "containers": container_names,
                            "local_digest": sorted(local_set)[0] if local_set else None,
                            "remote_digest": remote,
                        }
                    )

            ok = checked > 0 and len(errors) < checked
            entry = state.setdefault("docker", {})
            entry.update(
                {
                    "checked_at": common.iso(common.now(cfg)),
                    "ok": ok,
                    "update_count": len(updates),
                    "updates": updates,
                    "up_to_date": up_to_date,
                    "skipped": skipped,
                    "errors": errors,
                    "error": None if ok else "semua pemeriksaan registry gagal",
                }
            )
            if ok:
                entry["last_success_at"] = common.iso(common.now(cfg))

            if updates:
                common.log(cfg, f"docker check: {len(updates)} image punya versi lebih baru")
                lines = ["Docker Image Update Available", ""]
                for item in updates:
                    lines.append(f"Project   : {item['project']}")
                    lines.append(f"Image     : {item['image']}")
                    lines.append(f"Container : {item['containers']}")
                    lines.append("Status    : newer image available in registry")
                    lines.append("")
                lines.append(f"Server: {cfg.get('general', 'server_name', fallback='Arch Homelab')}")
                lines.append(f"Checked: {common.fmt_wib(common.now(cfg), cfg)}")
                lines.append("")
                lines.append("No images have been pulled.")
                lines.append("No containers have been restarted.")
                lines.append("Manual approval is required.")
                text = "\n".join(lines)
                fp = common.fingerprint([[u["image"], u["remote_digest"]] for u in updates])
                common.notify_or_log(cfg, state, "docker-updates", text, fp)
            elif not ok:
                reason = "semua pemeriksaan registry gagal" if checked else "tidak ada image yang bisa diperiksa"
                common.log(cfg, f"docker check GAGAL: {reason}")
                detail = "; ".join(f"{e['image']}: {e['error']}" for e in errors[:5]) or reason
                text = (
                    "Homelab Maintenance Alert — Check Failed\n\n"
                    "Component: Docker image update check\n"
                    f"Reason: {reason}\n"
                    f"Detail: {detail}\n"
                    f"Server: {cfg.get('general', 'server_name', fallback='Arch Homelab')}\n"
                    f"Checked: {common.fmt_wib(common.now(cfg), cfg)}\n\n"
                    "No images have been pulled."
                )
                fp = common.fingerprint(["docker-fail", reason, detail])
                common.notify_or_log(
                    cfg, state, "docker-failure", text, fp,
                    repeat_hours=max(1, cfg.getint("notify", "failure_repeat_minutes", fallback=60) // 60),
                )
            else:
                common.log(cfg, "docker check: semua image yang bisa diverifikasi sudah terbaru")

            common.save_state(cfg, state)

            print(f"Image diperiksa   : {checked}")
            print(f"Update tersedia   : {len(updates)}")
            for item in updates:
                print(f"  - [{item['project']}] {item['image']} ({item['containers']})")
            print(f"Up-to-date        : {len(up_to_date)}")
            print(f"Dilewati          : {len(skipped)}")
            for item in skipped:
                print(f"  - {item['image']}: {item['reason']}")
            if errors:
                print("Peringatan:", file=sys.stderr)
                for err in errors:
                    print(f"  - {err['image']}: {err['error']}", file=sys.stderr)
            return 0 if ok else 1
    except RuntimeError as exc:
        common.log(cfg, f"docker check tidak dijalankan: {exc}")
        print(f"docker check tidak dijalankan: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
