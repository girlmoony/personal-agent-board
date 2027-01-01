"""The local board UI, with no file browser, subprocess runner or remote API."""
import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import sqlite3
import sys
from threading import Thread
from http.client import HTTPConnection
import webbrowser

from store import Board
from roster import LABELS

BASE = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 47832
FILES = {"/": ("index.html", "text/html"), "/board.js": ("board.js", "text/javascript"),
         "/planner.html": ("planner.html", "text/html"),
         "/planner.js": ("planner.js", "text/javascript"),
         "/planner.css": ("planner.css", "text/css"),
         "/style.css": ("style.css", "text/css")}


class LocalServer(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True

    def __init__(self, port, db_path):
        self.board = Board(db_path)
        self.key = secrets.token_urlsafe(24)
        super().__init__((HOST, port), Handler)
        self.host_header = f"{HOST}:{self.server_port}"
        self.origin = "http://" + self.host_header


class Handler(BaseHTTPRequestHandler):
    server_version = "LocalBoard"
    sys_version = ""
    timeout = 12

    def log_message(self, *args):
        pass

    def respond(self, code=200, obj=None, mime="application/json"):
        data = (obj if isinstance(obj, bytes) else b"" if obj is None
                else json.dumps(obj, ensure_ascii=False).encode("utf-8"))
        self.send_response(code)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self'; script-src 'self'; "
                         "connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if data:
            self.wfile.write(data)

    def local(self):
        return (self.headers.get("Host") == self.server.host_header
                and self.headers.get("Origin", self.server.origin) == self.server.origin
                and self.headers.get("Sec-Fetch-Site", "none") in ("none", "same-origin"))

    def do_GET(self):
        # Allow navigating to the board from a local launcher or a chat link.
        if self.headers.get("Host") != self.server.host_header:
            return self.respond(403)
        if self.path in FILES:
            name, mime = FILES[self.path]
            return self.respond(200, (BASE / name).read_bytes(), mime)
        if self.path == "/health":
            return self.respond(200, {"service": "personal-agent-board"})
        if self.path == "/favicon.ico":
            return self.respond(204)
        if self.path != "/api/state" or not self.local() or self.headers.get("X-Board") != "ui":
            return self.respond(404)
        try:
            # Skip full history serialization if this browser is already current.
            with closing(sqlite3.connect(self.server.board.path, timeout=5)) as db:
                n = db.execute("SELECT COALESCE(max(id),0) FROM events").fetchone()[0]
            if self.headers.get("X-Cursor") == f"{self.server.key}.{n}":
                return self.respond(204)
            state = self.server.board.snapshot()
            state.update(key=self.server.key, folder=str(BASE), agents=LABELS,
                         windows=sys.platform == "win32", demo=getattr(self.server, "demo", False))
            return self.respond(200, state)
        except sqlite3.Error:
            return self.respond(503, {"error": "正在读取本地数据库，请重试。"})

    def do_POST(self):
        # Consume small request bodies before returning an error. On Windows a
        # close with unread data can otherwise reset the peer before it sees 403.
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.respond(400, {"error": "请求长度无效。"})
        if not 0 < n <= 100000:
            return self.respond(400, {"error": "消息大小不合适。"})
        raw = self.rfile.read(n)
        if len(raw) != n:
            return self.respond(400, {"error": "未收到完整请求。"})
        if (not self.local() or self.headers.get("Origin") != self.server.origin
                or self.headers.get("Content-Type", "").split(";")[0] != "application/json"
                or self.headers.get("X-Board-Key") != self.server.key):
            return self.respond(403, {"error": "连接已失效，请刷新页面再试。"})
        if self.path == "/api/stop":
            self.respond(200, {"stopping": True})
            Thread(target=self.server.shutdown, daemon=True).start()
            return
        if self.path != "/api/post":
            return self.respond(404)
        try:
            msg = json.loads(raw.decode("utf-8"))
            if not isinstance(msg, dict) or msg.get("kind") not in ("message", "task", "decision", "update"):
                raise ValueError("无效操作。")
            event = self.server.board.post("me", msg)
            self.respond(201, event)
        except (UnicodeError, json.JSONDecodeError, RecursionError):
            self.respond(400, {"error": "无法读取提交的内容。"})
        except ValueError as ex:
            self.respond(400, {"error": str(ex)})
        except sqlite3.Error:
            self.respond(503, {"error": "本地数据库暂时不可用，请重试。"})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    url = f"http://{HOST}:{args.port}"
    try:
        server = LocalServer(args.port, BASE / "data" / "board.sqlite3")
    except OSError as exc:
        # Reopen only the matching checkout, never another board on this port.
        try:
            with closing(HTTPConnection(HOST, args.port, timeout=2)) as conn:
                conn.request("GET", "/api/state", headers={"X-Board": "ui"})
                state = json.load(conn.getresponse())
                if state.get("folder") != str(BASE) or state.get("demo"):
                    raise ValueError("unrelated service")
        except (OSError, ValueError, AttributeError) as cause:
            raise RuntimeError(f"Cannot start on {url}. Try another --port. {exc}") from cause
        if args.open:
            webbrowser.open(url)
        return
    with server:
        if sys.stdout:
            print(server.origin, flush=True)
        if args.open:
            webbrowser.open(server.origin)
        server.serve_forever(poll_interval=.3)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        if sys.stderr is None and sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, f"无法启动本机消息板。\n{exc}", "Personal Agent Board", 16)
        else:
            raise
