"""The installer's steps that need Python: the voice model, and the tests of voices, cloning and app.

engine.ps1 runs it with the app's own Python. Progress goes to a file, one JSON object a line:
{"step": "models", "state": "running|action|ok|warn|fail", "key": "modelsProgress", "values": [...]}
where key names a text in strings.json.
"""

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import download_models as models

WAIT = 15 * 60  # seconds for the person to accept or authorize
HUB = "huggingface.co"


class Failed(Exception):
    def __init__(self, key, *values):
        super().__init__(key)
        self.key, self.values = key, values


class Report:
    def __init__(self, path):
        self.path, self.step = path, None

    def __call__(self, state, key="", *values, **extra):
        event = {"step": self.step, "state": state, "key": key, "values": [str(v) for v in values], **extra}
        line = json.dumps(event, ensure_ascii=False)
        with open(self.path, "a", encoding="utf-8", newline="\n") as file:
            file.write(line + "\n")
        print(line, flush=True)


# The model


def sign_in(report):
    """An access token and its account's name. A login made here stays in memory only."""
    from huggingface_hub import HfApi, get_token
    from huggingface_hub.errors import DeviceCodeError, HfHubHTTPError
    from huggingface_hub.utils._oauth_device import poll_device_token, request_device_code

    saved = get_token()
    if saved:
        try:
            return saved, HfApi().whoami(token=saved)["name"]
        except HfHubHTTPError:
            pass  # expired or revoked: ask for a new one
    info = request_device_code()
    info["expires_in"] = min(info["expires_in"], WAIT)
    report(
        "action", "accountCode", kind="code", code=info["user_code"], url=info["verification_uri_complete"]
    )
    try:
        token = poll_device_token(info)["access_token"]
    except DeviceCodeError as error:
        denied = "denied" in str(error).lower()
        raise Failed("accountDenied" if denied else "accountExpired") from error
    return token, HfApi().whoami(token=token)["name"]


def wait_for_terms(report, token):
    from huggingface_hub import HfApi
    from huggingface_hub.errors import GatedRepoError

    asked, until = False, time.monotonic() + WAIT
    while time.monotonic() < until:
        try:
            return HfApi().auth_check(models.REPO, token=token)
        except GatedRepoError:
            if not asked:
                asked = True
                report("action", "accountTerms", kind="terms", url=f"https://{HUB}/{models.REPO}")
            time.sleep(4)
    raise Failed("accountTimeout")


def get_model(report):
    report.step = "account"
    report("running", "working")
    if not models.problems():
        report("ok", "accountNotNeeded")
        report.step = "models"
        return report("ok", "modelsOk", models.megabytes())
    token, name = sign_in(report)
    wait_for_terms(report, token)
    report("ok", "accountOk", name)

    report.step = "models"
    report("running", "downloading")
    finished = threading.Event()

    def progress():
        while not finished.wait(0.7):
            done = min(models.megabytes(), models.DOWNLOAD_MB)
            share = done / models.DOWNLOAD_MB
            report("running", "modelsProgress", done, models.DOWNLOAD_MB, share=round(share, 3))

    thread = threading.Thread(target=progress, daemon=True)
    thread.start()
    try:
        models.download(token)
    finally:
        finished.set()
        thread.join()
    report("running", "modelsChecking")
    damaged = models.problems()
    if damaged:
        raise Failed("modelsBad", ", ".join(damaged))
    report("ok", "modelsOk", models.megabytes())


# The tests


def listen(events):
    """The audio of a request, as samples from -1 to 1, and its last event."""
    import base64

    import numpy as np

    pcm, last = [], {}
    for last in events:
        if last["type"] == "audio":
            pcm.append(base64.b64decode(last["pcm"]))
    return np.frombuffer(b"".join(pcm), dtype="<i2") / 32768, last


def sounds_right(samples, last):
    seconds = len(samples) / 24_000
    return last.get("type") == "done" and seconds > 0.8 and float((samples**2).mean()) ** 0.5 > 0.01


def test_voices(report, folder):
    report.step = "voices"
    report("running", "working")
    import catalog
    from engine import Engine

    studio = Engine(voices=folder)
    studio.load()
    if studio.state != "ready":
        raise Failed("raw", studio.error)
    texts = {language["code"]: language["samples"][0] for language in catalog.LANGUAGES}
    names = {language["code"]: language["native"] for language in catalog.LANGUAGES}
    bad, audio, spent, recording = [], 0.0, 0.0, None
    for number, voice in enumerate(studio.builtin, 1):
        language = voice["language"]
        report(
            "running", "voicesProgress", number, len(studio.builtin),
            f"{voice['name']} ({names[language]})", share=number / len(studio.builtin),
        )  # fmt: skip
        request = studio.check(texts[language], voice["id"], language, 42, mood="plain")
        samples, last = listen(studio.speak(*request))
        if sounds_right(samples, last):
            audio, spent = audio + last["duration"], spent + last["elapsed"]
        else:
            bad.append(voice["name"])
        if voice["id"] == "lucia":
            recording = samples
    if bad:
        raise Failed("voicesBad", ", ".join(bad))
    report("ok", "voicesOk", len(studio.builtin), len(texts), round(audio / spent))
    return studio, recording, texts["es"]


def test_cloning(report, studio, recording, transcript):
    report.step = "cloning"
    report("running", "working")
    import numpy as np

    voice, _, _ = studio.clone("Test", "es", transcript, recording.astype(np.float32), True)
    request = studio.check("[feliz] Hola, esta es una voz de prueba.", voice["id"], "es", 42)
    samples, last = listen(studio.speak(*request))
    fine = sounds_right(samples, last) and not last["notices"]  # one means that the mood failed
    studio.delete(voice["id"])
    if not fine:
        raise Failed("cloningBad")
    report("ok", "cloningOk")


def test_app(report):
    """Start the real server on a spare port, use it as the page does, and stop it."""
    report.step = "app"
    report("running", "working")
    with socket.socket() as spare:
        spare.bind(("127.0.0.1", 0))
        port = spare.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def fetch(path, data=None):
        headers = {"Origin": base, "Content-Type": "application/json"}
        body = None if data is None else json.dumps(data).encode()
        return opener.open(urllib.request.Request(base + path, body, headers), timeout=60).read()

    server = subprocess.Popen(
        [sys.executable, str(ROOT / "app" / "server.py"), "--port", str(port)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )  # fmt: skip
    try:
        until, status = time.monotonic() + 90, {}
        while status.get("state") != "ready":
            if server.poll() is not None or time.monotonic() > until or status.get("state") == "error":
                raise Failed("appBad", status.get("error") or "server")
            try:
                status = json.loads(fetch("/api/status"))
            except OSError:
                pass
            time.sleep(0.2)
        for path in ("/", "/app.js", "/app.css", "/player.js", "/i18n.js"):
            if len(fetch(path)) < 200:
                raise Failed("appBad", path)
        voices = json.loads(fetch("/api/voices"))
        if len(voices["builtin"]) != 22 or len(voices["languages"]) != 9:
            raise Failed("appBad", "/api/voices")
        request = {"text": "Todo funciona.", "voice": "lucia", "language": "es", "seed": 42}
        samples, last = listen(map(json.loads, fetch("/api/speak", request).splitlines()))
        if not sounds_right(samples, last) or len(fetch(f"/api/clips/{last['id']}.mp3")) < 2000:
            raise Failed("appBad", "/api/speak")
    finally:
        server.terminate()
        server.wait(10)
    report("ok", "appOk")


def offline(error):
    """Whether an error, or what caused it, is about the connection."""
    while error is not None:
        name = type(error).__name__
        if isinstance(error, (ConnectionError, TimeoutError)) or name in (
            "ConnectError", "ConnectTimeout", "ReadTimeout", "ReadError", "TransportError",
            "LocalEntryNotFoundError", "OfflineModeIsEnabled",
        ):  # fmt: skip
            return True
        error = error.__cause__ or error.__context__
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", required=True)
    report = Report(parser.parse_args().events)
    try:
        get_model(report)
        with tempfile.TemporaryDirectory(prefix="local-audio-tts-", ignore_cleanup_errors=True) as folder:
            test_cloning(report, *test_voices(report, folder))
        test_app(report)
    except Failed as error:
        report("fail", error.key, *error.values)
        return 1
    except Exception as error:
        import traceback

        traceback.print_exc()
        if report.step in ("account", "models") and offline(error):
            report("fail", "noNetwork", HUB)
        else:
            report("fail", "raw", f"{type(error).__name__}: {error}"[:300])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
