"""Tests the studio's web API against a running server. Standard library only.

    .venv\\Scripts\\python.exe tests\\test_api.py --base http://127.0.0.1:7869
    ... -k Clone        only the tests whose name matches
    ... -v              list every test

It changes nothing on the server except voices it clones itself, and it deletes those by id at the end.
"""

import argparse
import array
import base64
import io
import json
import math
import re
import socket
import struct
import sys
import threading
import time
import unittest
import wave
from urllib.parse import urljoin, urlsplit

sys.dont_write_bytecode = True
from client import RATE, Api, ApiError, float32_base64  # noqa: E402

LANGUAGES = ["en", "es", "fr", "de", "it", "pt", "ja", "ko", "zh"]
SHORT = "The kettle is on and the bread is still warm."
RECORDING = "The morning train was late again, so we walked along the river and talked about the summer."
LONG = (
    "The little harbour wakes up slowly in the winter. First the baker opens his door, and the smell of "
    "fresh bread drifts along the empty street. Then the fishing boats come home, one after another, with "
    "their lamps still burning. The gulls follow them and complain about everything. By nine the market is "
    "full of voices, and somebody is always laughing near the coffee stand. In the afternoon the light turns "
    "gold, the children run down to the water, and the old men argue about the weather. When the evening "
    "comes, the windows light up, and the whole town smells of soup and wood smoke."
)

api: Api = None
info = {}  # status, voices, voice, answer_while_loading


def setUpModule():
    first = api.status()
    if first["state"] == "loading":
        status, _, data = api.request("POST", "/api/speak", speak_body())
        if api.status()["state"] == "loading":
            info["answer_while_loading"] = status, data
    info["status"] = api.wait_ready()
    info["voices"] = v = api.voices()
    info["voice"] = next((b["id"] for b in v["builtin"] if b["language"] == "en"), v["builtin"][0]["id"])


def tearDownModule():
    api.clean_up()
    before, after = info["voices"]["cloned"], api.voices()["cloned"]
    left = {v["id"]: v for v in after}
    for v in before:
        if left.get(v["id"]) != v:
            raise AssertionError(f"A saved voice that is not ours changed or vanished: {v['id']}")
    if any(v["name"].startswith(api.tag) for v in after):
        raise AssertionError("A test voice was left behind")


def speak_body(**changes):
    return {"text": SHORT, "voice": info.get("voice", "x"), "language": "en", "seed": 1, **changes}


def utf16(text, start, end):
    """What text.slice(start, end) gives in JavaScript. Fails if it cuts an emoji in half."""
    return text.encode("utf-16-le")[2 * start:2 * end].decode("utf-16-le")


def mp3_info(data):
    """Walk the MPEG layer 3 frames. Returns (seconds, sample rate, unread bytes)."""
    i = 0
    if data[:3] == b"ID3":
        i = 10 + sum((b & 127) << s for b, s in zip(data[6:10], (21, 14, 7, 0)))
    seconds, rate = 0.0, 0
    while i + 4 <= len(data):
        h = int.from_bytes(data[i:i + 4], "big")
        version, layer, bits, sr = h >> 19 & 3, h >> 17 & 3, h >> 12 & 15, h >> 10 & 3
        if h >> 21 != 0x7FF or version == 1 or layer != 1 or bits in (0, 15) or sr == 3:
            break
        rate = (44100, 48000, 32000)[sr] // {3: 1, 2: 2, 0: 4}[version]
        table = ((32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320) if version == 3
                 else (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160))
        n = 1152 if version == 3 else 576
        seconds += n / rate
        i += n // 8 * table[bits - 1] * 1000 // rate + (h >> 9 & 1)
    return seconds, rate, len(data) - i


class Base(unittest.TestCase):
    def refused(self, answer, *statuses):
        """A clean refusal: the expected status and {"error": "a sentence"} as JSON."""
        status, headers, data = answer
        shown = f"HTTP {status} {data[:200]!r}"
        if statuses:
            self.assertIn(status, statuses, shown)
        else:
            self.assertTrue(400 <= status < 500, shown)
        self.assertEqual(headers.get_content_type(), "application/json", shown)
        error = json.loads(data).get("error")
        self.assertIsInstance(error, str, shown)
        self.assertTrue(error.strip(), shown)
        self.assertNotIn("Traceback", error)

    def number(self, value, low=0):
        self.assertIsInstance(value, (int, float))
        self.assertNotIsInstance(value, bool)
        self.assertGreaterEqual(value, low)


class Test1Shape(Base):
    def test_status(self):
        s = info["status"]
        self.assertEqual(s["state"], "ready")
        self.assertIsNone(s["error"])
        for key in ("engine", "cpu", "model"):
            self.assertTrue(isinstance(s[key], str) and s[key], key)
        self.assertGreaterEqual(s["threads"], 1)
        self.number(s["memoryMB"], 1)
        for key in ("cloning", "japanese", "busy"):
            self.assertIsInstance(s[key], bool, key)
        self.assertTrue(s["cloning"], "voice cloning is off")
        self.assertTrue(s["japanese"], "Japanese is off")
        self.assertEqual(s["limits"], {"text": 5000, "transcript": 600, "referenceMin": 1, "referenceMax": 20})

    def test_languages(self):
        languages = info["voices"]["languages"]
        self.assertEqual([x["code"] for x in languages], LANGUAGES)
        for x in languages:
            with self.subTest(x["code"]):
                self.assertTrue(x["name"] and x["native"])
                self.assertTrue(x["samples"] and all(isinstance(t, str) and t.strip() for t in x["samples"]))
                self.assertTrue(x["readingPrompt"].strip())

    def test_builtin_voices(self):
        voices = info["voices"]["builtin"]
        self.assertEqual(len(voices), 22)
        self.assertEqual(len({v["id"] for v in voices}), 22, "duplicate ids")
        for v in voices:
            with self.subTest(v["id"]):
                self.assertTrue(v["name"])
                self.assertIn(v["language"], LANGUAGES)
                self.assertIn(v["gender"], ("female", "male"))
        self.assertEqual({v["language"] for v in voices}, set(LANGUAGES), "a language has no voice")

    def test_cloned_voices(self):
        for v in info["voices"]["cloned"]:
            self.check_cloned(v)

    def check_cloned(self, v):
        self.assertRegex(v["id"], r"^c_\w+$")
        self.assertTrue(v["name"] and v["transcript"])
        self.assertIn(v["language"], LANGUAGES)
        self.number(v["created"], 1.6e9)
        self.number(v["seconds"], 0.1)
        self.assertIsInstance(v["notices"], list)


class Test2Static(Base):
    def test_page_and_its_files(self):
        status, headers, data = api.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "text/html")
        self.assertIn("default-src 'self'", headers.get("Content-Security-Policy", ""))
        html = data.decode("utf-8")
        links = re.findall(r"""<(?:script|link|img|source|audio)\b[^>]*?\s(?:src|href)=["']([^"']+)""", html)
        links = [x for x in links if not x.startswith("data:")]
        kinds = {"css": ("text/css",), "js": ("text/javascript", "application/javascript"),
                 "svg": ("image/svg+xml",), "png": ("image/png",),
                 "ico": ("image/x-icon", "image/vnd.microsoft.icon")}
        for ext in ("css", "js"):
            self.assertTrue(any(urlsplit(x).path.endswith("." + ext) for x in links), f"no {ext} file in the page")
        for link in links:
            with self.subTest(link):
                url = urlsplit(urljoin(api.base + "/", link))
                self.assertEqual(f"{url.scheme}://{url.netloc}", api.base, "the page must work offline")
                status, headers, data = api.request("GET", url.path)
                self.assertEqual(status, 200)
                self.assertTrue(data)
                ext = url.path.rsplit(".", 1)[-1]
                if ext in kinds:
                    self.assertIn(headers.get_content_type(), kinds[ext])

    def test_unknown_paths(self):
        for method, path in (("GET", "/nope.html"), ("GET", "/api/nope"), ("GET", "/api/clips/nope.wav"),
                             ("GET", "/api/clips/nope.mp3"), ("GET", "/api/clips/nope.exe"), ("POST", "/api/nope")):
            with self.subTest(f"{method} {path}"):
                status, headers, data = api.request(method, path, b"{}" if method == "POST" else None)
                self.assertEqual(status, 404)
                if path.startswith("/api/"):
                    self.refused((status, headers, data), 404)

    def test_path_traversal(self):
        up = ("../", "..%2f", "%2e%2e/", "%2e%2e%2f", "..\\", "..%5c", "..%255c", "....//")
        targets = [f"/{u * n}server.py" for u in up for n in (1, 2)]
        targets += [f"/{u * 8}Windows/win.ini" for u in up]
        targets += ["/app.css/../../server.py", "/server.py", "/C:/Windows/win.ini", "/C:%5cWindows%5cwin.ini",
                    "//127.0.0.1/C$/Windows/win.ini", "/app.css%00.py", "/app.css::$DATA", "/data/voices/",
                    "/api/clips/..%2f..%2fserver.py", "/api/clips/../../server.py"]
        for path in targets:
            with self.subTest(path):
                status, _, data = api.request("GET", path)
                self.assertTrue(400 <= status < 500, f"HTTP {status} {data[:80]!r}")
                self.assertNotIn(b"import ", data)
                self.assertNotIn(b"[fonts]", data)


class Test3Security(Base):
    """A page on another site must not be able to use the studio."""

    def bad_requests(self):
        port = f":{api.port}"
        return {
            "other origin": ({"Origin": "http://evil.example"}, (403,)),
            "same host, other port": ({"Origin": f"http://{api.host}:1"}, (403,)),
            "https origin": ({"Origin": f"https://{api.host}{port}"}, (403,)),
            "null origin": ({"Origin": "null"}, (403,)),
            "look-alike origin": ({"Origin": f"{api.base}.evil.example"}, (403,)),
            "no origin": ({"Origin": None}, (403,)),
            "other host": ({"Host": "evil.example"}, (403,)),
            "rebound host": ({"Host": "evil.example" + port, "Origin": "http://evil.example" + port}, (403,)),
            "no host": ({"Host": None}, (400, 403)),
        }

    def test_speak_and_clone(self):
        cases = self.bad_requests()
        for kind in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x", None):
            cases[f"content type {kind}"] = ({"Content-Type": kind}, (403, 415))
        for name, (headers, statuses) in cases.items():
            for path in ("/api/speak", "/api/clone"):
                with self.subTest(f"{path} {name}"):
                    self.refused(api.request("POST", path, speak_body(), headers), *statuses)

    def test_refused_clone_never_runs(self):
        """The same with a body that would make a voice. Here a dropped connection is a refusal too."""
        before = api.voices()["cloned"]
        tone = [6000 * ((i // 60) % 2 * 2 - 1) for i in range(3 * RATE)]
        clone = {"name": f"{api.tag} blocked", "language": "en", "transcript": SHORT, "consent": True,
                 "audio": float32_base64(tone)}
        cases = {**self.bad_requests(), "content type": ({"Content-Type": "text/plain"}, (403, 415))}
        for name, (headers, statuses) in cases.items():
            with self.subTest(name):
                try:
                    self.assertIn(api.request("POST", "/api/clone", clone, headers)[0], statuses)
                except ConnectionError:
                    pass
        time.sleep(1)
        self.assertEqual(api.voices()["cloned"], before, "a refused request still made a voice")

    def test_reading_from_another_host_name(self):
        """DNS rebinding: transcripts and voice names must not be readable through another name."""
        for path in ("/api/voices", "/api/status"):
            with self.subTest(path):
                self.refused(api.request("GET", path, headers={"Host": f"evil.example:{api.port}"}), 403)

    def test_no_cors(self):
        _, headers, _ = api.request("GET", "/api/voices", headers={"Origin": "http://evil.example"})
        self.assertIsNone(headers.get("Access-Control-Allow-Origin"))


class Test4BadInput(Base):
    def test_speak(self):
        limit = info["status"]["limits"]["text"]
        cases = {
            "empty text": speak_body(text=""), "only spaces": speak_body(text=" \n\t\u3000 "),
            "too long": speak_body(text="a " * (limit // 2) + "b"), "text is a number": speak_body(text=5),
            "text is null": speak_body(text=None), "unknown voice": speak_body(voice="nobody"),
            "unknown clone": speak_body(voice="c_00000000"), "voice is a path": speak_body(voice="../../x"),
            "voice is null": speak_body(voice=None), "voice is a list": speak_body(voice=["x"]),
            "unknown language": speak_body(language="xx"), "language is null": speak_body(language=None),
            "seed is text": speak_body(seed="abc"),
            "cut JSON": b'{"text": "hello', "no JSON": b"hello", "empty body": b"", "bad UTF-8": b'{"text": "\xff\xfe"}',
            "a list": b"[]", "a string": b'"hello"', "null": b"null", "a number": b"1", "no fields": b"{}",
            "deep nesting": b"[" * 100000,
        }
        for name, body in cases.items():
            with self.subTest(name):
                self.refused(api.request("POST", "/api/speak", body, timeout=20), 400)

    def test_body_size(self):
        """The server must answer from the headers alone: we never send the body it announces."""
        for length in ("200000000", "99999999999999999999", "-1", "abc", None):
            for path in ("/api/speak", "/api/clone"):
                with self.subTest(f"{path} Content-Length: {length}"):
                    try:
                        answer = api.request("POST", path, None, {"Content-Length": length}, timeout=8)
                    except (socket.timeout, TimeoutError):
                        self.fail("no answer in 8 s: the server is waiting for the body")
                    self.refused(answer, 400, 411, 413)

    def test_oversized_body_is_answered(self):
        """A page that really sends too much must be able to read why it was refused."""
        for path in ("/api/speak", "/api/clone"):
            with self.subTest(path):
                body = json.dumps(speak_body(audio="A" * 6_000_000)).encode()
                try:
                    answer = api.request("POST", path, body, timeout=20)
                except ConnectionError as e:
                    self.fail(f"the connection was cut before the answer could be read: {e}")
                self.refused(answer, 400, 413)

    def test_still_works_afterwards(self):
        self.assertGreater(api.speak(SHORT, info["voice"], "en").seconds, 0.5)


class Test5Speak(Base):
    def check(self, clip):
        types = [e["type"] for e in clip.events]
        self.assertEqual((types[0], types[-1]), ("start", "done"))
        lines = [kind for kind in types[1:-1] if kind != "preparing"]  # the first time of a voice in a mood
        self.assertEqual(set(lines), {"audio", "marks"}, "unexpected lines in the stream")
        start, done = clip.start, clip.done
        self.assertEqual(start["sampleRate"], RATE)
        self.assertGreaterEqual(start["segments"], 1)
        self.assertRegex(start["id"], r"^\w+$")
        self.assertEqual(done["id"], start["id"])
        self.assertGreater(clip.seconds, 0.3)
        self.assertEqual(len(clip.pcm) % 2, 0)
        self.assertGreater(max(map(abs, clip.samples())), 300, "the audio is silent")
        self.assertAlmostEqual(done["duration"], clip.seconds, delta=0.02)
        for key in ("elapsed", "firstAudio", "speed"):
            self.number(done[key])
        self.assertLessEqual(done["firstAudio"], done["elapsed"] + 0.01)
        self.assertIsInstance(done["notices"], list)
        self.check_marks(clip)

    def check_marks(self, clip):
        size = len(clip.text.encode("utf-16-le")) // 2
        end = clip.done["duration"] + 0.02
        for e in clip.events:
            if e["type"] != "marks":
                continue
            self.assertIsInstance(e["final"], bool)
            self.assertIn(e["segment"], range(clip.start["segments"]))
            for m in e["marks"]:
                a, b, t0, t1 = m
                self.assertTrue(isinstance(a, int) and isinstance(b, int) and 0 <= a < b <= size, m)
                self.assertTrue(0 <= t0 <= t1 <= end, f"{m} in a clip of {end:.2f} s")
                self.assertTrue(utf16(clip.text, a, b).strip(), f"{m} marks only spaces")
            for m, n in zip(e["marks"], e["marks"][1:]):
                self.assertTrue(m[0] <= n[0] and m[1] <= n[1] and m[2] <= n[2], f"marks go back: {m} {n}")
        self.assertEqual(sorted(clip.marks), list(range(clip.start["segments"])), "a segment has no marks")
        self.assertTrue(all(e["final"] for e in clip.marks.values()), "a segment never got its final marks")
        joined = [m for s in sorted(clip.marks) for m in clip.marks[s]["marks"]]
        for m, n in zip(joined, joined[1:]):
            self.assertTrue(m[0] <= n[0] and m[2] <= n[2] + 0.02, f"segments out of order: {m} {n}")
        return joined

    def test_short_text(self):
        clip = api.speak(SHORT, info["voice"], "en", 7)
        self.check(clip)
        self.assertEqual(clip.start["seed"], 7)

    def test_long_text_is_split(self):
        clip = api.speak(LONG, info["voice"], "en", 7)
        self.check(clip)
        self.assertGreater(clip.start["segments"], 1)
        marks = [m for s in sorted(clip.marks) for m in clip.marks[s]["marks"]]
        marked = set()
        for a, b, _, _ in marks:
            marked.update(range(a, b))
        words = list(re.finditer(r"\w+", LONG))
        missed = [w[0] for w in words if not marked & set(range(*w.span()))]
        self.assertLessEqual(len(missed), len(words) // 50, f"words without a mark: {missed}")
        self.assertGreater(clip.seconds - marks[-1][3], -0.02)
        self.assertLess(clip.seconds - marks[-1][3], 3, "the last word ends long before the audio does")

    def test_marks_count_like_javascript(self):
        """An emoji is one character in Python and two in JavaScript: the marks must use the second."""
        text = "Hello \U0001F600 dear \U0001F680 friends, room 42 is\nopen."
        clip = api.speak(text, info["voice"], "en", 7)
        self.check(clip)
        marked = [utf16(text, *m[:2]) for s in sorted(clip.marks) for m in clip.marks[s]["marks"]]
        for word in ("Hello", "friends", "open"):
            self.assertTrue(any(word in x and len(x) <= len(word) + 4 for x in marked), f"{word!r} not in {marked}")

    def test_voice_speaks_another_language(self):
        voice = next(v["id"] for v in info["voices"]["builtin"] if v["language"] == "es")
        self.check(api.speak(SHORT, voice, "en", 7))

    def test_non_latin_text(self):
        for code in ("ja", "zh", "ko"):
            with self.subTest(code):
                voice = next(v["id"] for v in info["voices"]["builtin"] if v["language"] == code)
                text = info["voices"]["languages"][LANGUAGES.index(code)]["samples"][0]
                self.check(api.speak(text, voice, code, 7))

    def test_seed(self):
        first = api.speak(SHORT, info["voice"], "en", None)
        self.check(first)
        self.assertIsInstance(first.start["seed"], int, "the seed that was picked must be reported")
        again = api.speak(SHORT, info["voice"], "en", first.start["seed"])
        self.assertTrue(first.pcm == again.pcm, "the same seed gave different audio")

    def test_clips(self):
        clip = api.speak(SHORT, info["voice"], "en", 7)
        path = f"/api/clips/{clip.done['id']}"
        status, headers, data = api.request("GET", path + ".wav")
        self.assertEqual(status, 200)
        self.assertIn(headers.get_content_type(), ("audio/wav", "audio/x-wav", "audio/wave"))
        with wave.open(io.BytesIO(data)) as w:
            self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, RATE))
            self.assertTrue(w.readframes(w.getnframes()) == clip.pcm, "the WAV is not the audio that was streamed")
        status, headers, data = api.request("GET", path + ".mp3")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "audio/mpeg")
        seconds, rate, unread = mp3_info(data)
        self.assertEqual(rate, RATE)
        self.assertLessEqual(unread, 128, "damaged MP3")
        self.assertAlmostEqual(seconds, clip.seconds, delta=0.25)
        for bad in (".exe", "", ".wav/..", ".wav.py"):
            with self.subTest(bad):
                self.assertTrue(400 <= api.request("GET", path + bad)[0] < 500)


class Test6Busy(Base):
    def test_disconnect_frees_the_engine(self):
        """Also checks that a text of exactly the longest allowed length is accepted."""
        limit = info["status"]["limits"]["text"]
        text = (LONG + " ") * (limit // len(LONG) + 1)
        text = text[:limit - 1] + "."
        usual = api.speak(SHORT, info["voice"], "en", 7).wall
        stream = api.stream(text, info["voice"], "en", 7)
        for e in stream:
            self.assertIn(e["type"], ("start", "marks", "audio"))
            if e["type"] == "audio":
                break
        self.assertTrue(api.status()["busy"], "status must say busy during generation")
        stream.close()
        t0 = time.monotonic()
        api.speak(SHORT, info["voice"], "en", 7)
        took = time.monotonic() - t0
        self.assertLess(took, usual + 5, f"the next request took {took:.1f} s, usually {usual:.1f} s")
        while api.status()["busy"] and time.monotonic() < t0 + 15:
            time.sleep(0.1)
        self.assertFalse(api.status()["busy"], "still busy after the reader left")

    def test_two_at_once(self):
        texts = [LONG[:LONG.index("Then")].strip(), SHORT]
        alone = [api.speak(t, info["voice"], "en", 7).pcm for t in texts]
        results, gate = [None, None], threading.Barrier(2)

        def run(i):
            gate.wait()
            try:
                results[i] = api.speak(texts[i], info["voice"], "en", 7)
            except Exception as e:
                results[i] = e

        threads = [threading.Thread(target=run, args=(i,)) for i in (0, 1)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        for i, r in enumerate(results):
            self.assertNotIsInstance(r, Exception, r)
            self.assertTrue(r.pcm == alone[i], "two requests at once changed each other's audio")

    def test_refused_while_loading(self):
        if "answer_while_loading" not in info:
            self.skipTest("the model was already loaded when the tests began")
        status, data = info["answer_while_loading"]
        self.assertEqual(status, 503)
        self.assertTrue(json.loads(data)["error"])


class Test7Clone(Base):
    @classmethod
    def setUpClass(cls):
        cls.recording = api.speak(RECORDING, info["voice"], "en", 7).samples()
        assert 3 < len(cls.recording) / RATE < 20, f"recording of {len(cls.recording) / RATE:.1f} s"

    @classmethod
    def tearDownClass(cls):
        api.clean_up()

    def test_errors(self):
        good, limit = self.recording, info["status"]["limits"]["transcript"]
        cases = {
            "too short": dict(samples=good[:RATE // 2]),
            "too long": dict(samples=(good * 8)[:21 * RATE]),
            "silent": dict(samples=array.array("h", bytes(2 * 4 * RATE))),
            "no audio": dict(samples=""),
            "damaged base64": dict(samples="AAAA*AAA"),
            "odd length": dict(samples="AAAA" * RATE + "AAA="),
            "not a number": dict(samples=base64.b64encode(struct.pack("<f", math.nan) * 3 * RATE).decode()),
            "consent is false": dict(consent=False),
            "consent is null": dict(consent=None),
            "consent is a word": dict(consent="no"),
            "no transcript": dict(transcript=""),
            "blank transcript": dict(transcript="   "),
            "transcript too long": dict(transcript="word " * (limit // 5 + 1)),
            "unknown language": dict(language="xx"),
        }
        before = api.voices()["cloned"]
        for name, change in cases.items():
            with self.subTest(name):
                status, answer = api.clone(**{"samples": good, "transcript": RECORDING, "language": "en",
                                              "name": "bad", **change})
                self.assertEqual(status, 400, answer)
                self.assertTrue(isinstance(answer.get("error"), str) and answer["error"].strip(), answer)
        self.assertEqual(api.voices()["cloned"], before, "a refused clone was saved")

    def test_round_trip(self):
        before = api.voices()
        name = "Voz de señora 声"
        status, answer = api.clone(self.recording, RECORDING, "en", name)
        self.assertEqual(status, 200, answer)
        voice = answer["voice"]
        Test1Shape.check_cloned(self, voice)
        self.assertEqual((voice["name"], voice["language"], voice["transcript"]),
                         (f"{api.tag} {name}", "en", RECORDING))
        self.assertAlmostEqual(voice["created"], time.time(), delta=120)
        self.assertLessEqual(voice["seconds"], len(self.recording) / RATE + 0.1)
        self.assertIsInstance(answer["notices"], list)
        self.number(answer["elapsed"])
        self.assertEqual([v for v in api.voices()["cloned"] if v["id"] == voice["id"]], [voice])

        clip = api.speak(SHORT, voice["id"], "en", 7)
        Test5Speak.check(self, clip)
        self.assertTrue(clip.pcm == api.speak(SHORT, voice["id"], "en", 7).pcm, "not repeatable")

        for bad, (headers, statuses) in Test3Security.bad_requests(self).items():
            with self.subTest(f"DELETE with {bad}"):
                self.refused(api.request("DELETE", f"/api/voices/{voice['id']}", headers=headers), *statuses)
        self.assertIn(voice, api.voices()["cloned"], "a refused DELETE still deleted the voice")

        self.assertEqual(api.delete(voice["id"]), {"ok": True})
        self.assertEqual(api.voices(), before)
        self.refused(api.request("DELETE", f"/api/voices/{voice['id']}"), 404)
        self.refused(api.request("POST", "/api/speak", speak_body(voice=voice["id"])), 400)

    check_marks = Test5Speak.check_marks

    def test_only_cloned_voices_can_be_deleted(self):
        before = api.voices()
        for path in (info["voice"], "c_00000000", "..%2fzz-test-none", "%2e%2e%2f%2e%2e%2fzz-test-none", "", "*"):
            with self.subTest(path):
                self.refused(api.request("DELETE", f"/api/voices/{path}"))
        self.assertEqual(api.voices(), before)


class Test9Moods(Base):
    def speak(self, text, **options):
        clip = api.speak(text, info["voice"], "en", 7, **options)
        Test5Speak.check(self, clip)
        return clip

    check_marks = Test5Speak.check_marks

    def test_every_mood(self):
        said = {mood: self.speak(SHORT, mood=mood).pcm for mood in ("natural", "happy", "sad", "whisper", "plain")}
        self.assertEqual(len(set(said.values())), len(said), "two moods sound the same")
        self.assertTrue(self.speak(SHORT, mood="happy").pcm == said["happy"], "a mood is not repeatable")

    def test_tags(self):
        text = "[happy]We won![/happy] [pause 2s] Did you see it? \U0001F600 [sigh] [sad]I missed it."
        clip = self.speak(text)
        self.assertEqual(clip.start["segments"], 3)
        self.assertEqual([utf16(text, *tag) for tag in clip.start["tags"]], ["[happy]", "[/happy]", "[sad]"])
        words = " ".join(utf16(text, *m[:2]) for s in sorted(clip.marks) for m in clip.marks[s]["marks"])
        self.assertEqual(words, "We won! Did you see it? I missed it.")
        first, second = clip.marks[0]["marks"][-1], clip.marks[1]["marks"][0]
        self.assertAlmostEqual(second[2] - first[3], 2.0, delta=0.4)

    def test_pauses(self):
        text = "One, two. Three: four. Five? Six! Seven."
        short, natural, long = (self.speak(text, pauses=p, breaths=False).seconds for p in ("short", "natural", "long"))
        self.assertGreater(natural, short + 0.8)
        self.assertGreater(long, natural + 0.8)

    def test_prepare(self):
        body = {"voice": info["voice"], "mood": "calm", "strength": "soft"}
        self.assertEqual(api.json("POST", "/api/prepare", body), {"ok": True})
        clip = self.speak(SHORT, mood="calm", strength="soft")
        self.assertNotIn("preparing", [e["type"] for e in clip.events])
        for bad in ({"mood": "x"}, {"mood": None}, {"voice": "nobody"}, {"voice": ["x"]}, {"strength": 7}):
            with self.subTest(bad):
                self.refused(api.request("POST", "/api/prepare", {**body, **bad}), 400)
        for bad, (headers, statuses) in Test3Security.bad_requests(self).items():
            with self.subTest(bad):
                self.refused(api.request("POST", "/api/prepare", body, headers), *statuses)

    def test_bad_options(self):
        for bad in ({"mood": "furious"}, {"mood": {}}, {"strength": None}, {"pauses": 3}, {"breaths": 1}):
            with self.subTest(bad):
                self.refused(api.request("POST", "/api/speak", speak_body(**bad)), 400)

    def test_only_tags(self):
        self.refused(api.request("POST", "/api/speak", speak_body(text="[happy] [pause 1s]")), 400)


class Test8Updates(Base):
    """Only what needs no internet and changes nothing; test_update.py tests the updates themselves."""

    def test_report(self):
        report = api.json("GET", "/api/update")
        self.assertIn(report["state"], ("idle", "current", "available"))
        commit, date = report["version"]["commit"], report["version"]["date"]
        if commit is not None:
            self.assertRegex(commit, r"\A[0-9a-f]{40}\Z")
            self.number(date, 1_700_000_000)
        self.assertIsInstance(report["restarts"], bool)

    def test_only_the_page_can_update(self):
        before = api.json("GET", "/api/update")
        for path in ("check", "start", "restart"):
            for bad, (headers, statuses) in Test3Security.bad_requests(self).items():
                with self.subTest(f"{path} with {bad}"):
                    answer = api.request("POST", f"/api/update/{path}", {"force": True}, headers)
                    self.refused(answer, *statuses)
        self.assertEqual(api.json("GET", "/api/update"), before)

    def test_no_restart_without_an_update(self):
        for body in ({}, {"force": True}):
            self.refused(api.request("POST", "/api/update/restart", body), 409)
        self.assertEqual(api.status()["state"], "ready")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://127.0.0.1:7869")
    args, rest = parser.parse_known_args()
    api = Api(args.base)
    try:
        api.status()
    except (OSError, ApiError) as e:
        sys.exit(f"No studio at {args.base}: {e}")
    unittest.main(argv=[sys.argv[0], *rest])
