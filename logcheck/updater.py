"""Update otomatis dari GitHub Releases.

Alur: cek rilis terbaru -> download zip (dengan progress) -> ekstrak ke folder staging ->
user klik "Restart" -> skrip kecil menunggu aplikasi tertutup, menyalin file baru, lalu
membuka aplikasi lagi. Pengaturan user di %APPDATA% tidak tersentuh.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import GITHUB_REPO, __version__
from .config import app_data_dir

API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
UA = {"User-Agent": "LogCheck-updater", "Accept": "application/vnd.github+json"}


def parse_version(v: str) -> tuple[int, ...]:
    v = v.strip().lstrip("vV")
    out = []
    for part in v.split("."):
        num = "".join(ch for ch in part if ch.isdigit())
        out.append(int(num) if num else 0)
    return tuple(out + [0] * (3 - len(out)))


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def install_dir() -> Path:
    return Path(sys.executable).resolve().parent if is_frozen() else Path(__file__).resolve().parents[1]


class Updater:
    def __init__(self):
        self.state = {"status": "idle", "current": __version__, "latest": None, "notes": "",
                      "progress": 0, "error": "", "asset": None}
        self._lock = threading.Lock()
        self.staging = app_data_dir() / "update"

    def _set(self, **kw):
        with self._lock:
            self.state.update(kw)

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self.state)

    def check(self) -> dict:
        self._set(status="checking", error="")
        try:
            req = urllib.request.Request(API_URL, headers=UA)
            with urllib.request.urlopen(req, timeout=15) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                self._set(status="uptodate", latest=None, error="")
            else:
                self._set(status="error", error=f"Gagal cek update (HTTP {e.code})")
            return self.snapshot()
        except Exception as e:
            self._set(status="error", error=f"Gagal cek update: tidak ada koneksi ke GitHub ({e.__class__.__name__})")
            return self.snapshot()
        tag = data.get("tag_name", "")
        asset = next((a for a in data.get("assets", []) if a.get("name", "").lower().endswith(".zip")), None)
        newer = parse_version(tag) > parse_version(__version__)
        self._set(latest=tag.lstrip("vV"), notes=data.get("body") or "",
                  asset={"url": asset["browser_download_url"], "size": asset.get("size", 0), "name": asset["name"]} if asset else None,
                  status="available" if (newer and asset) else "uptodate")
        return self.snapshot()

    def start_download(self) -> dict:
        st = self.snapshot()
        if st["status"] not in ("available", "error") or not st["asset"]:
            return st
        threading.Thread(target=self._download, daemon=True).start()
        self._set(status="downloading", progress=0)
        return self.snapshot()

    def _download(self):
        asset = self.snapshot()["asset"]
        try:
            shutil.rmtree(self.staging, ignore_errors=True)
            self.staging.mkdir(parents=True, exist_ok=True)
            zpath = self.staging / asset["name"]
            req = urllib.request.Request(asset["url"], headers={"User-Agent": UA["User-Agent"]})
            with urllib.request.urlopen(req, timeout=60) as r, open(zpath, "wb") as out:
                total = int(r.headers.get("Content-Length") or asset.get("size") or 0)
                done = 0
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if total:
                        self._set(progress=min(99, int(done * 100 / total)))
            self._set(status="extracting")
            target = self.staging / "new"
            with zipfile.ZipFile(zpath) as z:
                z.extractall(target)
            # zip bisa berisi folder LogCheck/ di dalamnya
            entries = [p for p in target.iterdir()]
            if len(entries) == 1 and entries[0].is_dir():
                target = entries[0]
            if not (target / "LogCheck.exe").exists():
                raise RuntimeError("File LogCheck.exe tidak ada di paket update")
            self._set(status="ready", progress=100, staged=str(target))
        except Exception as e:
            self._set(status="error", error=f"Download gagal: {e}")

    def apply_and_restart(self) -> dict:
        st = self.snapshot()
        if st["status"] != "ready":
            return st
        if not is_frozen():
            self._set(status="error", error="Update hanya bisa dipasang pada versi .exe (mode developer: git pull).")
            return self.snapshot()
        src = Path(st["staged"])
        dst = install_dir()
        exe = dst / "LogCheck.exe"
        bat = self.staging / "apply_update.bat"
        log = self.staging / "apply_update.log"
        bat.write_text(
            "@echo off\r\n"
            f"set PID={os.getpid()}\r\n"
            ":wait\r\n"
            'tasklist /FI "PID eq %PID%" 2>nul | find "%PID%" >nul\r\n'
            "if not errorlevel 1 (timeout /t 1 /nobreak >nul & goto wait)\r\n"
            f'robocopy "{src}" "{dst}" /E /IS /IT /R:5 /W:1 /NFL /NDL /NJH /NJS > "{log}"\r\n'
            f'start "" "{exe}"\r\n',
            encoding="utf-8",
        )
        subprocess.Popen(["cmd", "/c", str(bat)], creationflags=0x08000000 | 0x00000008,  # no window, detached
                         close_fds=True)
        self._set(status="restarting")
        threading.Timer(0.8, lambda: os._exit(0)).start()
        return self.snapshot()
