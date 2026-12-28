"""Tests app/update.py on small copies of the app in a temporary folder, with a stand-in for GitHub.

    .venv\\Scripts\\python.exe tests\\test_update.py        needs git; takes about a minute

Nothing outside the temporary folder changes and the real GitHub is never asked.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
from client import Api  # noqa: E402
from fake_github import GitHub  # noqa: E402

REAL = Path(__file__).resolve().parent.parent
STUB = "import sys\nprint('testing')\nsys.exit({code})\n"
MAKE_VENV = """param([string]$UpdateFor, [string]$Events)
if (Test-Path "$UpdateFor\\no-internet") { exit 1 }
Copy-Item "$UpdateFor\\.venv" "$UpdateFor\\.update\\venv" -Recurse
Set-Content "$UpdateFor\\.update\\venv\\mark.txt" 'new' -NoNewline
"""


def write(folder, files):
    for name, text in files.items():
        path = folder / name
        if text is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


class Case(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="tts update ñ "))
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.source = self.folder / "source"
        self.source.mkdir()
        self.git("init", "-q", "-b", "main")
        for key, value in (("user.name", "Test"), ("user.email", "test@example.com"), ("core.autocrlf", "false")):
            self.git("config", key, value)
        shutil.copy(REAL / ".gitattributes", self.source)
        self.first = self.commit("First version", {
            "app/version.txt": "$Format:%H %ct$\n",
            "app/server.py": "one\n",
            "app/update.py": STUB.format(code=0),
            "app/requirements.lock": "numpy==1\n",
            "app/old/gone.py": "left over\n",
            "installer/engine.ps1": MAKE_VENV,
            "Install.bat": "@echo off\n",
            "Start Local Audio TTS.bat": "@echo off\n",
            "README.md": "Hola\n",
        })  # fmt: skip
        self.hub = GitHub(self.source)
        threading.Thread(target=self.hub.serve_forever, daemon=True).start()
        self.addCleanup(self.hub.server_close)
        self.addCleanup(self.hub.shutdown)

    def git(self, *arguments, at=None):
        command = ["git", "-C", str(at or self.source), *arguments]
        done = subprocess.run(command, check=True, capture_output=True, text=True, encoding="utf-8")
        return done.stdout.strip()

    def commit(self, message, files):
        write(self.source, files)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def install(self, clone=False):
        """A copy as people have it: from GitHub's ZIP, with voices, model and components of its own."""
        root = self.folder / "app copy"
        if clone:
            self.git("clone", "-q", "-c", "core.autocrlf=true", str(self.source), str(root), at=self.folder)
            write(root / ".git/info", {"exclude": "*\n"})
        else:
            pack = self.folder / "copy.zip"
            pack.write_bytes(self.hub.zip(self.first))
            shutil.unpack_archive(pack, self.folder)
            (self.folder / f"Repo-{self.first}").rename(root)
        write(root, {"data/voices/c_1.json": "my voice", "models/model.gguf": "weights", ".tools/uv.exe": "uv"})
        write(root, {".venv/mark.txt": "old"})
        (root / ".venv/Scripts").mkdir()
        shutil.copy(Path(sys.prefix) / "pyvenv.cfg", root / ".venv")
        shutil.copy(Path(sys.prefix) / "Scripts/python.exe", root / ".venv/Scripts")
        self.root = root
        return self.load()

    def load(self):
        """The real update.py, running from the copy."""
        path = self.folder / "loader" / "app" / "update.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        text = (REAL / "app/update.py").read_text(encoding="utf-8")
        here = "ROOT = Path(__file__).resolve().parent.parent"
        self.assertIn(here, text)
        path.write_text(text.replace(here, f"ROOT = Path({str(self.root)!r})"), encoding="utf-8")
        self.script = path
        os.environ["LOCAL_AUDIO_TTS_GITHUB"] = self.hub.url
        spec = importlib.util.spec_from_file_location("update_under_test", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.GIT = str(self.source)
        self.assertTrue(module.API.startswith(self.hub.url))
        return module

    def updater(self, module, state="available"):
        updater = module.Updater()
        updater.check()
        self.assertEqual(updater.state, state)
        return updater

    def get_ready(self, module, state="ready"):
        updater = self.updater(module)
        updater.start()
        self.wait(updater)
        self.assertEqual(updater.state, state, updater.error)
        return updater

    def wait(self, updater):
        until = time.monotonic() + 60
        while updater.state == "working" and time.monotonic() < until:
            time.sleep(0.02)

    def apply(self):
        """As the launcher does: with the Python that prepare() left outside .venv."""
        python = self.root / ".update/base/Scripts/python.exe"
        return subprocess.run([str(python), str(self.script), "--apply"], cwd=self.root, timeout=60).returncode

    def text(self, name):
        return (self.root / name).read_text(encoding="utf-8")

    def snapshot(self):
        """Every file of the copy except .update and what Python or git keep for themselves."""
        skip = {".update", ".git", "__pycache__"}
        files = [p for p in self.root.rglob("*") if p.is_file() and not skip & set(p.relative_to(self.root).parts)]
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in files}


class TestCheck(Case):
    def test_versions(self):
        module = self.install()
        self.assertEqual(module.installed()[0], self.first)
        self.updater(module, "current")

        self.commit("Second version\n\nDetails nobody needs", {"README.md": "Two"})
        third = self.commit("Third version", {"README.md": "Three"})
        updater = self.updater(module)
        self.assertEqual(updater.latest["commit"], third)
        self.assertEqual(updater.latest["notes"], ["Third version", "Second version"])
        json.dumps(updater.report())

    def test_answers_are_reused(self):
        module = self.install()
        updater = self.updater(module, "current")
        asked = len(self.hub.asked)
        updater.check()
        self.assertEqual(len(self.hub.asked), asked)
        updater.check(force=True)
        self.assertGreater(len(self.hub.asked), asked)

    def test_copy_newer_than_github(self):
        old, self.first = self.first, self.commit("Newer", {"README.md": "Newer"})
        module = self.install()
        self.git("reset", "-q", "--hard", old)
        self.updater(module, "current")

    def test_history_rewritten(self):
        module = self.install()
        self.git("checkout", "-q", "--orphan", "again")
        sha = self.commit("All in one", {"README.md": "Rewritten"})
        self.git("branch", "-f", "main", "again")
        self.assertEqual(self.updater(module).latest["commit"], sha)
        write(self.root, {"app/version.txt": f"{'a' * 40} 1"})  # a commit GitHub doesn't have
        updater = self.updater(module)
        self.assertEqual(updater.latest["notes"], ["All in one"])

    def test_version_unknown(self):
        module = self.install()
        write(self.root, {"app/version.txt": "$Format:%H %ct$\n"})
        self.assertEqual(module.installed(), (None, None, False))
        self.get_ready(module)
        self.assertEqual(self.apply(), 0)
        self.assertEqual(module.installed()[0], self.first)

    def test_no_answer(self):
        module = self.install()
        updater = module.Updater()
        self.hub.trouble = "limit"
        with self.assertRaisesRegex(module.UpdateError, "GitHub is not answering"):
            updater.check()
        module.API = "http://127.0.0.1:9/api"
        with self.assertRaisesRegex(module.UpdateError, "could not be reached"):
            updater.check()
        self.assertEqual(updater.state, "idle")


class TestUpdate(Case):
    def second(self, **more):
        return self.commit("Second version", {
            "app/server.py": "two\n", "app/web/new page.js": "new\n", "app/old/gone.py": None, **more,
        })  # fmt: skip

    def test_files(self):
        module = self.install()
        write(self.root, {"README.md": "My own notes", "app/mine.txt": "mine"})
        sha = self.second(**{"README.md": "Hola, dos\n", "Install.bat": "@echo two\n"})
        before = self.snapshot()
        self.get_ready(module)
        self.assertEqual(self.snapshot(), before, "nothing changes while the app is open")

        self.assertEqual(self.apply(), 0)
        self.assertEqual(module.installed()[0], sha)
        self.assertEqual(self.text("app/server.py"), "two\n")
        self.assertEqual(self.text("app/web/new page.js"), "new\n")
        self.assertEqual((self.root / "Install.bat").read_bytes(), b"@echo two\r\n")
        self.assertFalse((self.root / "app/old").exists())
        self.assertEqual(self.text("app/mine.txt"), "mine")
        self.assertEqual(self.text(".update/previous/README.md"), "My own notes")
        for name in ("data/voices/c_1.json", "models/model.gguf", ".tools/uv.exe", ".venv/mark.txt"):
            self.assertEqual((self.root / name).read_bytes(), before[name])
        self.assertFalse((self.root / ".update/ready.json").exists())
        self.updater(module, "current")

        module.tidy()
        left = {path.name for path in (self.root / ".update").iterdir()}
        self.assertLessEqual(left, {"previous", "update.log"})

    def test_components(self):
        module = self.install()
        self.second(**{"app/requirements.lock": "numpy==2\n"})
        self.get_ready(module)
        self.assertEqual(self.text(".venv/mark.txt"), "old")
        self.assertEqual(self.apply(), 0)
        self.assertEqual(self.text(".venv/mark.txt"), "new")
        self.assertTrue((self.root / ".venv/Scripts/python.exe").is_file())

    def test_components_without_internet(self):
        module = self.install()
        self.second(**{"app/requirements.lock": "numpy==2\n"})
        write(self.root, {"no-internet": ""})
        before = self.snapshot()
        self.assertIn("components could not be installed", self.get_ready(module, "available").error)
        self.assertEqual(self.snapshot(), before)

    def test_version_that_does_not_work(self):
        module = self.install()
        self.second(**{"app/update.py": STUB.format(code=1)})
        before = self.snapshot()
        updater = self.get_ready(module, "available")
        self.assertIn("did not pass its test", updater.error)
        self.assertFalse((self.root / ".update/ready.json").exists())
        self.assertEqual(self.snapshot(), before)
        fixed = self.commit("Fixed", {"app/update.py": STUB.format(code=0)})
        updater.start()  # without another check: it takes the newest at that moment
        self.wait(updater)
        self.assertEqual((updater.state, updater.error), ("ready", None))
        self.assertEqual(self.apply(), 0)
        self.assertEqual(module.installed()[0], fixed)

    def test_new_model(self):
        module = self.install()
        self.second(**{"app/update.py": STUB.format(code=3)})
        self.assertTrue(self.get_ready(module).installer)
        self.assertEqual(self.apply(), 0)
        self.assertTrue((self.root / ".update/needs-installer").exists())

    def test_bad_downloads(self):
        module = self.install()
        self.second()
        before = self.snapshot()
        for trouble in ("cut", "outside", "unmarked", "incomplete"):
            with self.subTest(trouble):
                self.hub.trouble = trouble
                self.assertIn("did not download correctly", self.get_ready(module, "available").error)
                self.assertFalse(list(self.folder.rglob("outside.txt")))
        self.assertEqual(self.snapshot(), before)

    def test_personal_folders_are_never_written(self):
        module = self.install()
        self.second(**{"data/voices/c_1.json": "theirs", "Models/model.gguf": "theirs", ".venv/mark.txt": "theirs"})
        before = self.snapshot()
        self.get_ready(module)
        self.assertEqual(self.apply(), 0)
        for name in ("data/voices/c_1.json", "models/model.gguf", ".venv/mark.txt"):
            self.assertEqual((self.root / name).read_bytes(), before[name])

    def test_file_in_use(self):
        """All or nothing: a file that Windows won't let go undoes the rest, components included."""
        module = self.install()
        self.second(**{"app/requirements.lock": "numpy==2\n", "app/a first.py": "added\n"})
        before = self.snapshot()
        self.get_ready(module)
        with (self.root / "app/server.py").open("rb"):
            self.assertEqual(self.apply(), 1)
        self.assertEqual(self.snapshot(), before)
        updater = module.Updater()
        self.assertIn("file was in use", updater.error)
        self.assertEqual(updater.state, "idle")
        self.get_ready(module)
        self.assertEqual(self.apply(), 0)
        self.assertEqual(self.text(".venv/mark.txt"), "new")

    def test_components_in_use(self):
        module = self.install()
        self.second(**{"app/requirements.lock": "numpy==2\n"})
        before = self.snapshot()
        self.get_ready(module)
        with (self.root / ".venv/mark.txt").open("rb"):
            self.assertEqual(self.apply(), 1)
        self.assertEqual(self.snapshot(), before)

    def test_power_cut(self):
        """The launcher runs --apply again when the first one did not finish, from any point."""
        module = self.install()
        sha = self.second(**{"app/requirements.lock": "numpy==2\n"})
        self.get_ready(module)
        stage = self.root / ".update"
        (self.root / ".venv").rename(stage / "old-venv")
        shutil.copy(stage / "next/README.md", self.root)
        shutil.copy(stage / "next/app/server.py", self.root / "app")
        self.assertEqual(self.apply(), 0)
        self.assertEqual(module.installed()[0], sha)
        self.assertEqual(self.text(".venv/mark.txt"), "new")
        self.assertFalse((self.root / "app/old").exists())


class TestClone(Case):
    def test_fast_forward(self):
        module = self.install(clone=True)
        self.assertEqual(module.installed()[0], self.first)
        self.assertTrue(module.installed()[2])
        self.updater(module, "current")
        sha = self.commit("Second version", {"app/server.py": "two\n"})
        self.get_ready(module)
        self.assertEqual(self.apply(), 0)
        self.assertEqual(self.git("rev-parse", "HEAD", at=self.root), sha)
        self.assertEqual(self.git("status", "--porcelain", at=self.root), "")
        self.updater(module, "current")

    def test_own_work_is_safe(self):
        module = self.install(clone=True)
        self.commit("Second version", {"app/server.py": "two\n"})
        write(self.root, {"app/server.py": "my work in progress"})
        self.assertIn("changes of its own", self.get_ready(module, "available").error)
        self.assertEqual(self.text("app/server.py"), "my work in progress")

        for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
            self.git("config", key, value, at=self.root)
        self.git("commit", "-q", "-am", "Mine", at=self.root)
        self.assertIn("changes of its own", self.get_ready(module, "available").error)
        self.assertEqual(self.text("app/server.py"), "my work in progress")

    def test_ahead_of_github(self):
        module = self.install(clone=True)
        for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
            self.git("config", key, value, at=self.root)
        write(self.root, {"app/server.py": "not pushed yet"})
        self.git("commit", "-q", "-am", "Mine", at=self.root)
        self.updater(module, "current")


class TestRestart(unittest.TestCase):
    """The server's part, with the stand-in for the model."""

    def test_restart(self):
        import mock_server
        import server

        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        studio = server.Studio(0, mock_server.MockEngine(voices=folder.name))
        self.addCleanup(studio.server_close)
        running = threading.Thread(target=studio.serve_forever, daemon=True)
        running.start()
        api = Api(f"http://127.0.0.1:{studio.server_address[1]}")

        def restart(**body):
            return api.request("POST", "/api/update/restart", body)[0]

        updater, engine = studio.updater, studio.engine
        updater.state, updater.restarts = "ready", False  # started without the launcher
        self.assertEqual(restart(force=True), 409)
        updater.restarts, engine.busy = True, True
        self.assertEqual(restart(), 409)
        self.assertEqual(studio.exit_code, 0)
        self.assertEqual(restart(force=True), 200)
        running.join(5)
        self.assertFalse(running.is_alive())
        self.assertEqual(studio.exit_code, server.RESTART)


if __name__ == "__main__":
    unittest.main()
