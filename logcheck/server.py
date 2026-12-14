"""Server HTTP lokal (127.0.0.1) yang melayani UI dan API JSON."""
from __future__ import annotations

import json
import mimetypes
import os
import secrets
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, ai, config, report
from .analyzer import analyze_dpo
from .updater import Updater

TOKEN = secrets.token_urlsafe(24)
STATE = {"result": None, "last_ping": time.time(), "pinged": False}
UPDATER = Updater()
_dialog_lock = threading.Lock()


def web_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "logcheck" / "web" if (base / "logcheck" / "web").exists() else Path(__file__).resolve().parent / "web"


def _tk_dialog(kind: str, **kw) -> str:
    with _dialog_lock:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            if kind == "dir":
                return filedialog.askdirectory(parent=root, **kw) or ""
            return filedialog.asksaveasfilename(parent=root, **kw) or ""
        finally:
            root.destroy()


def _inside(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([os.path.abspath(path), os.path.abspath(root)]) == os.path.abspath(root)
    except ValueError:
        return False


class Handler(BaseHTTPRequestHandler):
    server_version = "LogCheck"

    def log_message(self, *args):  # senyap
        pass

    def _json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        return secrets.compare_digest(self.headers.get("X-Token", ""), TOKEN)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path.startswith("/api/"):
            if not self._authorized():
                return self._json({"error": "unauthorized"}, 403)
            return self.api_get(path)
        if path == "/":
            path = "/index.html"
        f = (web_dir() / path.lstrip("/")).resolve()
        if not _inside(str(f), str(web_dir().resolve())) or not f.is_file():
            self.send_error(404)
            return
        data = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", (mimetypes.guess_type(f.name)[0] or "application/octet-stream") + ("; charset=utf-8" if f.suffix in (".html", ".js", ".css") else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if not self._authorized():
            return self._json({"error": "unauthorized"}, 403)
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            body = {}
        try:
            self.api_post(self.path.split("?")[0], body)
        except ai.AIError as e:
            self._json({"error": str(e)}, 400)
        except Exception as e:
            traceback.print_exc()
            self._json({"error": f"{type(e).__name__}: {e}"}, 500)

    # ------------------------------------------------------------------ API
    def api_get(self, path):
        if path == "/api/state":
            return self._json({"version": __version__, "config": config.public(config.load()),
                               "result": STATE["result"], "update": UPDATER.snapshot()})
        if path == "/api/update":
            return self._json(UPDATER.snapshot())
        self._json({"error": "not found"}, 404)

    def api_post(self, path, body):
        if path == "/api/ping":
            STATE["last_ping"], STATE["pinged"] = time.time(), True
            return self._json({"ok": True})
        if path == "/api/pick-folder":
            start = config.load().get("last_folder") or ""
            folder = _tk_dialog("dir", title="Pilih folder DPO (atau folder Hole ID)",
                                initialdir=os.path.dirname(start) if start else None)
            return self._json({"path": folder})
        if path == "/api/analyze":
            folder = (body.get("path") or "").strip()
            if not folder:
                return self._json({"error": "Folder belum dipilih"}, 400)
            project = body.get("project") or None
            result = analyze_dpo(folder, project if project in ("GC", "RDP") else None)
            STATE["result"] = result
            config.save({"last_folder": folder})
            return self._json(result)
        if path == "/api/ai":
            res = STATE["result"]
            if not res:
                return self._json({"error": "Belum ada hasil cek"}, 400)
            if not config.load().get("ai_enabled", True):
                return self._json({"error": "AI Insight dimatikan di Pengaturan"}, 400)
            text = ai.insight(res, body.get("hole") or None, (body.get("question") or "").strip() or None)
            return self._json({"text": text})
        if path == "/api/settings":
            vals = {}
            if "api_key" in body and body["api_key"] is not None:
                vals["api_key"] = body["api_key"].strip()
            if "ai_enabled" in body:
                vals["ai_enabled"] = bool(body["ai_enabled"])
            if "auto_check_update" in body:
                vals["auto_check_update"] = bool(body["auto_check_update"])
            return self._json(config.public(config.save(vals)))
        if path == "/api/export":
            res = STATE["result"]
            if not res:
                return self._json({"error": "Belum ada hasil cek"}, 400)
            target = _tk_dialog("save", title="Simpan laporan", defaultextension=".xlsx",
                                initialfile=f"LogCheck_{res['dpo_id']}.xlsx", filetypes=[("Excel", "*.xlsx")])
            if not target:
                return self._json({"path": ""})
            report.export_excel(res, target)
            return self._json({"path": target})
        if path == "/api/open":
            res = STATE["result"]
            p = body.get("path") or ""
            if res and p and _inside(p, res["path"]) and os.path.exists(p):
                os.startfile(p)  # noqa: S606 - hanya path di dalam folder DPO yang sedang dicek
                return self._json({"ok": True})
            return self._json({"error": "Path tidak diizinkan"}, 400)
        if path == "/api/update/check":
            return self._json(UPDATER.check())
        if path == "/api/update/download":
            return self._json(UPDATER.start_download())
        if path == "/api/update/apply":
            return self._json(UPDATER.apply_and_restart())
        self._json({"error": "not found"}, 404)


def start(port: int = 0) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd
