"""Local Audio TTS: a small web server for this computer only (127.0.0.1).

    python app/server.py [--port 7869] [--open]
"""

import argparse
import base64
import binascii
import collections
import ctypes
import io
import json
import mimetypes
import os
import platform
import re
import sys
import threading
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

import engine as engine_module
from catalog import LANGUAGES
from engine import SAMPLE_RATE, Engine, NotReady, UserError
from update import RESTART, UpdateError, Updater, tidy

WEB = Path(__file__).resolve().parent / "web"
PORT = 7869
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}
MAX_BODY = 4_000_000  # 20 s of float32 audio in base64 is 2.6 MB
MAX_DISCARD = 32_000_000
KEPT_CLIPS, KEPT_BYTES = 12, 48_000_000
SECURITY = {
    "Content-Security-Policy": "default-src 'self'; media-src 'self' blob:; img-src 'self' data:; "
    "style-src 'self' 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
}


class Clips:
    """The latest results, in memory only, for downloads."""

    def __init__(self):
        self._lock = threading.Lock()
        self._clips = collections.OrderedDict()

    def add(self, name, pcm):
        with self._lock:
            self._clips[name] = pcm
            while len(self._clips) > 1 and (
                len(self._clips) > KEPT_CLIPS
                or sum(map(len, self._clips.values())) > KEPT_BYTES
            ):
                self._clips.popitem(last=False)

    def get(self, name):
        with self._lock:
            return self._clips.get(name)


class Studio(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # on Windows, True lets two servers share one port

    def __init__(self, port, engine):
        self.engine, self.clips, self.updater = engine, Clips(), Updater()
        self.exit_code = 0
        self.cpu = processor_name()
        super().__init__(("127.0.0.1", port), Handler)
        port = self.server_address[1]
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.origins = {f"http://{host}" for host in self.hosts}

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "LocalAudioTTS", ""
    disable_nagle_algorithm = True
    timeout = 120
    body_read = False

    def log_message(self, *_):
        pass

    # Replies

    def reply(self, data, kind="application/json", status=200, extra=()):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for name, value in [*SECURITY.items(), *extra]:
            self.send_header(name, value)
        if status >= 400:
            self.close_connection = True  # a refused body may still be unread
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def fail(self, status, message):
        self.discard()
        self.reply({"error": message}, status=status)

    def discard(self):
        """Read what is left of a refused body: closing on unread data would reset the connection,
        and the page would see a network error instead of the message."""
        length = self.headers.get("Content-Length", "")
        left = int(length) if length.isdigit() and not self.body_read else 0
        self.body_read = True
        if left > MAX_DISCARD:
            return
        self.connection.settimeout(5)
        try:
            while left > 0 and (data := self.rfile.read(min(left, 65536))):
                left -= len(data)
        except OSError:
            pass

    def allowed(self, changes=False):
        """Only this app's own page may use the server, whatever other sites the browser has open."""
        if self.headers.get("Host") not in self.server.hosts:
            self.fail(403, "This address is not allowed.")
            return False
        if changes and self.headers.get("Origin") not in self.server.origins:
            self.fail(403, "This request did not come from the studio's own page.")
            return False
        return True

    # GET

    def do_GET(self):
        self.body_read = False
        if not self.allowed():
            return
        path = self.path.split("?", 1)[0]
        if path == "/api/status":
            return self.reply(self.status())
        if path == "/api/voices":
            engine = self.server.engine
            clones = sorted(engine.clones.values(), key=lambda v: -v["created"])
            return self.reply({"languages": LANGUAGES, "builtin": engine.builtin, "cloned": clones})
        if path == "/api/update":
            return self.reply(self.server.updater.report())
        clip = re.fullmatch(r"/api/clips/([0-9a-f]{8})\.(wav|mp3)", path)
        if clip:
            return self.clip(*clip.groups())
        name = "index.html" if path == "/" else path[1:]
        files = {f.name: f for f in WEB.iterdir() if f.is_file()} if WEB.is_dir() else {}
        if name in files:
            kind = TYPES.get(files[name].suffix) or mimetypes.guess_type(name)[0]
            return self.reply(files[name].read_bytes(), kind or "application/octet-stream")
        self.fail(404, "Not found.")

    do_HEAD = do_GET

    def status(self):
        engine = self.server.engine
        return {
            "state": engine.state,
            "error": engine.error,
            "engine": "CPU",
            "cpu": self.server.cpu,
            "threads": engine.threads,
            "memoryMB": memory_mb(),
            "model": "NeuTTS Mini 1",
            "cloning": engine.has_encoder,
            "japanese": engine.has_japanese,
            "busy": engine.busy,
            "limits": {
                "text": engine_module.MAX_TEXT,
                "transcript": engine_module.MAX_TRANSCRIPT,
                "referenceMin": engine_module.MIN_REFERENCE,
                "referenceMax": engine_module.MAX_REFERENCE,
            },
        }

    def clip(self, name, kind):
        pcm = self.server.clips.get(name)
        if pcm is None:
            return self.fail(404, "That clip is no longer in memory. Generate it again.")
        import soundfile

        out = io.BytesIO()
        samples = np.frombuffer(pcm, dtype="<i2")
        if kind == "wav":
            soundfile.write(out, samples, SAMPLE_RATE, format="WAV", subtype="PCM_16")
        else:
            soundfile.write(out, samples, SAMPLE_RATE, format="MP3", subtype="MPEG_LAYER_III")
        self.reply(
            out.getvalue(),
            "audio/wav" if kind == "wav" else "audio/mpeg",
            extra=[("Content-Disposition", f'attachment; filename="neutts-{name}.{kind}"')],
        )

    # POST and DELETE

    def body(self):
        """The JSON object of a request, or None after a refusal."""
        if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
            return self.fail(415, "Send JSON.")
        length = self.headers.get("Content-Length", "")
        if not length.isdigit():
            return self.fail(411, "The request has no length.")
        if int(length) > MAX_BODY:
            return self.fail(413, "The request is too large.")
        self.body_read = True
        try:
            data = json.loads(self.rfile.read(int(length)))
        except (ValueError, RecursionError):
            data = None
        if not isinstance(data, dict):
            return self.fail(400, "The request is not valid.")
        return data

    def do_POST(self):
        self.body_read = False
        if not self.allowed(changes=True):
            return
        route = {
            "/api/speak": self.speak,
            "/api/clone": self.clone,
            "/api/prepare": self.prepare,
            "/api/update/check": self.check_update,
            "/api/update/start": self.start_update,
            "/api/update/restart": self.restart,
        }.get(self.path)
        if route is None:
            return self.fail(404, "Not found.")
        data = self.body()
        if data is None:
            return
        try:
            route(data)
        except NotReady as error:
            self.fail(503, str(error))
        except UserError as error:
            self.fail(400, str(error))
        except UpdateError as error:
            self.fail(502, str(error))
        except ConnectionError:
            self.close_connection = True

    def do_DELETE(self):
        self.body_read = False
        if not self.allowed(changes=True):
            return
        voice = re.fullmatch(r"/api/voices/(\w{1,40})", self.path)
        try:
            if not voice:
                raise KeyError(self.path)
            self.server.engine.delete(voice[1])
        except NotReady as error:
            return self.fail(503, str(error))
        except KeyError:
            return self.fail(404, "There is no saved voice with that name.")
        self.reply({"ok": True})

    def speak(self, data):
        engine = self.server.engine
        options = {name: data[name] for name in ("mood", "strength", "pauses", "breaths") if name in data}
        request = engine.check(
            data.get("text"), data.get("voice"), data.get("language"), data.get("seed"), **options
        )
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Cache-Control", "no-store")
        for name, value in SECURITY.items():
            self.send_header(name, value)
        self.end_headers()
        events = engine.speak(*request)
        try:
            for event in events:
                if event["type"] == "done":
                    self.server.clips.add(event["id"], event.pop("_pcm"))
                self.send_line(event)
        except ConnectionError:
            raise  # the page went away or pressed Stop
        except Exception as error:
            known = isinstance(error, (UserError, ValueError, FileNotFoundError))
            if not known:
                print(f"Speech failed: {type(error).__name__}: {error}", flush=True)
            message = str(error) if known else "The engine had a problem. Try again."
            self.send_line({"type": "error", "message": message})
        finally:
            events.close()  # frees the engine at once
        self.wfile.write(b"0\r\n\r\n")

    def prepare(self, data):
        """Get a voice's mood ready while the person is still writing."""
        self.server.engine.prepare(data.get("voice"), data.get("mood"), data.get("strength", "normal"))
        self.reply({"ok": True})

    def send_line(self, event):
        line = json.dumps(event, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
        self.wfile.write(b"%x\r\n%s\r\n" % (len(line), line))

    def clone(self, data):
        try:
            raw = base64.b64decode(data.get("audio") or "", validate=True)
        except (binascii.Error, ValueError, TypeError):
            raise UserError("The recording could not be read. Record it again.") from None
        if not raw or len(raw) % 4:
            raise UserError("The recording could not be read. Record it again.")
        voice, notices, elapsed = self.server.engine.clone(
            data.get("name"),
            data.get("language"),
            data.get("transcript"),
            np.frombuffer(raw, dtype="<f4"),
            data.get("consent"),
        )
        self.reply({"voice": voice, "notices": notices, "elapsed": round(elapsed, 2)})

    # Updates

    def check_update(self, data):
        self.server.updater.check(force=data.get("force") is True)
        self.reply(self.server.updater.report())

    def start_update(self, data):
        self.server.updater.start()
        self.reply(self.server.updater.report())

    def restart(self, data):
        """Leave, so that the launcher puts the new version in place and starts it."""
        updater = self.server.updater
        if updater.state != "ready" or not updater.restarts:
            return self.fail(409, "There is no update to finish.")
        if self.server.engine.busy and data.get("force") is not True:
            return self.fail(409, "The studio is busy. The update finishes in a moment.")
        self.reply({"ok": True})
        self.server.exit_code = RESTART
        self.server.shutdown()


def processor_name():
    name = platform.processor()
    if sys.platform == "win32":
        import winreg

        try:
            key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as opened:
                name = winreg.QueryValueEx(opened, "ProcessorNameString")[0]
        except OSError:
            pass
    name = re.sub(r"\((R|TM)\)|\bCPU\b|@.*", "", name)
    return " ".join(name.split()) or "CPU"


def memory_mb():
    """This process's memory in use, as Task Manager counts it."""
    if sys.platform != "win32":
        return None

    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32)] + [
            (name, ctypes.c_size_t)
            for name in ("peak", "working", "a", "b", "c", "d", "pagefile", "peakPagefile")
        ]

    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.K32GetProcessMemoryInfo.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(Counters),
        ctypes.c_uint32,
    ]
    if not kernel.K32GetProcessMemoryInfo(
        kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
    ):
        return None
    return round(counters.working / 1e6)


def already_running(port):
    """Whether this app answers on the port, for instance after a second double-click."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}/api/status", timeout=2) as answer:
            return json.load(answer).get("model") == "NeuTTS Mini 1"
    except (OSError, ValueError, AttributeError):
        return False


def serve(engine, port, open_page=False):
    url = f"http://127.0.0.1:{port}"
    try:
        server = Studio(port, engine)
    except OSError:
        if already_running(port):
            print(f"The studio is already running at {url}")
            if open_page:
                webbrowser.open(url)
            return 0
        print(f"Port {port} is in use by another program. Try: --port {port + 1}")
        return 1
    threading.Thread(target=engine.load, name="load", daemon=True).start()
    threading.Thread(target=tidy, name="tidy", daemon=True).start()
    print(f"\n  Local Audio TTS: {url}\n  Keep this window open. Close it, or press Ctrl+C, to stop.\n")
    sys.stdout.flush()
    if open_page and "LOCAL_AUDIO_TTS_UPDATED" not in os.environ:  # then the page is open already
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        server.server_close()
    return server.exit_code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=int(os.environ.get("LOCAL_AUDIO_TTS_PORT", PORT)))
    parser.add_argument("--threads", type=int, default=None, help="processor threads (default: cores)")
    parser.add_argument("--open", action="store_true", help="open the page in the browser")
    options = parser.parse_args()
    return serve(Engine(threads=options.threads), options.port, options.open)


if __name__ == "__main__":
    sys.exit(main())
