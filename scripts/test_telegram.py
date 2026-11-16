#!/usr/bin/env python3
"""Uji koneksi Telegram tanpa menampilkan token.

Menampilkan: status konfigurasi, username bot (dari getMe), dan hasil kirim.
Token dan chat ID lengkap tidak pernah dicetak.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import common  # noqa: E402


def mask_chat(chat: str) -> str:
    if len(chat) <= 4:
        return "*" * len(chat)
    return chat[:2] + "*" * (len(chat) - 4) + chat[-2:]


def main() -> int:
    cfg = common.load_config()
    try:
        token, chat_id, _ = common.telegram_config(cfg)
    except common.TelegramError as exc:
        print(f"GAGAL: {exc}")
        print("Isi TELEGRAM_BOT_TOKEN dan TELEGRAM_CHAT_ID di config/telegram.env (mode 600).")
        return 1

    print(f"Chat ID : {mask_chat(chat_id)}")
    print(f"Token   : terisi ({len(token)} karakter, tidak ditampilkan)")

    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getMe", timeout=20) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as exc:
        print(f"GAGAL: getMe HTTP {exc.code} (token tidak valid?)")
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"GAGAL: tidak dapat menghubungi Telegram ({type(exc).__name__})")
        return 1

    if not data.get("ok"):
        print("GAGAL: respons getMe tidak valid")
        return 1
    bot = data.get("result", {})
    print(f"Bot     : @{bot.get('username', '?')} ({bot.get('first_name', '')})")

    is_ok = False
    try:
        common.send_telegram(
            cfg,
            "Homelab Manager — test notification\n\n"
            "Jika Anda menerima pesan ini, konfigurasi Telegram sudah benar.\n"
            "Sistem ini hanya mengirim notifikasi dan tidak melakukan update otomatis.",
        )
        is_ok = True
    except common.TelegramError as exc:
        print(f"GAGAL kirim pesan: {exc}")
        print("Pastikan bot sudah di-start / ditambahkan ke chat tersebut.")
        return 1

    if is_ok:
        print("OK: pesan uji berhasil dikirim.")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
