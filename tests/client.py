"""Small client for the studio's API, shared by the test scripts. Standard library only."""

import array
import base64
import http.client
import json
import sys
import time
import uuid
from urllib.parse import urlsplit

RATE = 24000


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


class Clip:
    """Everything one /api/speak request returned."""

    def __init__(self, text):
        self.text, self.events, self.pcm = text, [], b""
        self.start, self.done = None, None
        self.marks = {}  # segment -> last marks message
        self.first_audio = self.wall = None  # seconds, measured here

    @property
    def seconds(self):
        return len(self.pcm) / 2 / RATE

    def samples(self):
        a = array.array("h", self.pcm)
        if sys.byteorder == "big":
            a.byteswap()
        return a


def float32_base64(samples):
    """int16 samples -> the base64 float32 format /api/clone takes."""
    a = array.array("f", (s / 32768 for s in samples))
    if sys.byteorder == "big":
        a.byteswap()
    return base64.b64encode(a.tobytes()).decode()


class Api:
    def __init__(self, base, timeout=180):
        self.base = base.rstrip("/")
        parts = urlsplit(self.base)
        self.host, self.port = parts.hostname, parts.port or 80
        self.timeout = timeout
        self.tag = "zz-test-" + uuid.uuid4().hex[:8]  # marks the voices this run makes
        self.made = set()  # ids of the voices this run made

    def open(self, method, path, body=None, headers=None, timeout=None):
        """Send one request. A header set to None is left out. Returns (connection, response)."""
        if body is not None and not isinstance(body, bytes):
            body = json.dumps(body).encode()
        h = {"Host": f"{self.host}:{self.port}"}
        if method != "GET":
            h["Origin"] = self.base
        if method == "POST":
            h["Content-Type"] = "application/json"
            h["Content-Length"] = str(len(body or b""))
        h.update(headers or {})
        conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout or self.timeout)
        try:
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for k, v in h.items():
                if v is not None:
                    conn.putheader(k, v)
            conn.endheaders(body or None)
            return conn, conn.getresponse()
        except BaseException:
            conn.close()
            raise

    def request(self, method, path, body=None, headers=None, timeout=None):
        """Returns (status, headers, bytes)."""
        conn, r = self.open(method, path, body, headers, timeout)
        try:
            return r.status, r.headers, r.read()
        finally:
            r.close()
            conn.close()

    def json(self, method, path, body=None):
        status, _, data = self.request(method, path, body)
        if status != 200:
            raise ApiError(status, data[:300].decode("utf-8", "replace"))
        return json.loads(data)

    def status(self):
        return self.json("GET", "/api/status")

    def voices(self):
        return self.json("GET", "/api/voices")

    def wait_ready(self, seconds=240):
        end = time.monotonic() + seconds
        while True:
            s = self.status()
            if s["state"] == "ready":
                return s
            if s["state"] == "error" or time.monotonic() > end:
                raise RuntimeError(f"The server is not ready: {s['state']}: {s.get('error')}")
            time.sleep(0.5)

    def stream(self, text, voice, language, seed=42, **options):
        """Yield events as they arrive. Closing the generator drops the connection."""
        body = {"text": text, "voice": voice, "language": language, "seed": seed, **options}
        conn, r = self.open("POST", "/api/speak", body)
        try:
            if r.status != 200:
                raise ApiError(r.status, r.read()[:300].decode("utf-8", "replace"))
            kind = r.headers.get_content_type()
            if kind != "application/x-ndjson":
                raise RuntimeError(f"/api/speak answered with {kind}")
            while line := r.readline():
                if line.strip():
                    yield json.loads(line)
        finally:
            r.close()
            conn.close()

    def speak(self, text, voice, language, seed=42, **options):
        clip, t0, parts = Clip(text), time.perf_counter(), []
        for e in self.stream(text, voice, language, seed, **options):
            clip.events.append(e)
            kind = e["type"]
            if kind == "start":
                clip.start = e
            elif kind == "audio":
                if clip.first_audio is None:
                    clip.first_audio = time.perf_counter() - t0
                parts.append(base64.b64decode(e["pcm"], validate=True))
            elif kind == "marks":
                clip.marks[e["segment"]] = e
            elif kind == "done":
                clip.done = e
            elif kind == "error":
                raise RuntimeError(f"The stream ended with an error: {e['message']}")
        clip.wall = time.perf_counter() - t0
        clip.pcm = b"".join(parts)
        if clip.done is None:
            raise RuntimeError("The stream stopped without a 'done' line")
        return clip

    def clone(self, samples, transcript, language, name="", **changes):
        """POST /api/clone. Returns (status, answer) and remembers the voice for clean_up()."""
        audio = samples if isinstance(samples, str) else float32_base64(samples)
        body = {"name": f"{self.tag} {name}".strip(), "language": language,
                "transcript": transcript, "audio": audio, "consent": True}
        body.update(changes)
        status, _, data = self.request("POST", "/api/clone", body)
        answer = json.loads(data)
        if status == 200:
            self.made.add(answer["voice"]["id"])
        return status, answer

    def delete(self, voice_id):
        answer = self.json("DELETE", f"/api/voices/{voice_id}")
        self.made.discard(voice_id)
        return answer

    def clean_up(self):
        """Delete, by id, only the voices this run made. Also finds one whose reply was lost."""
        cloned = self.voices()["cloned"]
        mine = {v["id"] for v in cloned if v["name"].startswith(self.tag)}
        for voice_id in mine | (self.made & {v["id"] for v in cloned}):
            self.delete(voice_id)
