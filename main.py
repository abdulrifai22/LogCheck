"""Titik masuk LogCheck: jalankan server lokal lalu buka jendela aplikasi (Edge app mode)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from logcheck import server
from logcheck.config import app_data_dir

EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def open_window(url: str) -> None:
    edge = next((p for p in EDGE_PATHS if Path(p).exists()), None) or shutil.which("msedge")
    if edge:
        profile = app_data_dir() / "window"
        subprocess.Popen([edge, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1440,920",
                          "--no-first-run", "--disable-features=Translate"])
    else:
        webbrowser.open(url)


def main() -> None:
    httpd = server.start()
    port = httpd.server_address[1]
    url = f"http://127.0.0.1:{port}/?t={server.TOKEN}"
    print(f"LogCheck berjalan di {url}")
    if "--no-window" not in sys.argv:
        open_window(url)
    # Tutup otomatis bila jendela aplikasi sudah ditutup (tidak ada ping 150 detik; tab di background bisa dibatasi browser)
    try:
        while True:
            time.sleep(5)
            idle = time.time() - server.STATE["last_ping"]
            if server.STATE["pinged"] and idle > 150:
                break
            if not server.STATE["pinged"] and idle > 180:
                break
    except KeyboardInterrupt:
        pass
    httpd.shutdown()
    os._exit(0)


if __name__ == "__main__":
    main()
