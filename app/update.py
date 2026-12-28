"""Updates from GitHub: what the newest version is, getting it ready, and putting it in its place.

While the app runs, the new version is downloaded to .update and tested there, with a second set of
components if they changed. Then the server leaves with the code RESTART, and "Start Local Audio
TTS.bat" runs `update.py --apply`, which swaps the files, and starts the app again. If anything
fails, the version in use stays as it was. The folders in OURS are never touched.
"""

import filecmp
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

REPO, BRANCH = "leggin2020/Local-Audio-TTS-Community", "main"
API = f"https://api.github.com/repos/{REPO}"
ZIP = f"https://codeload.github.com/{REPO}/zip"
GIT = f"https://github.com/{REPO}.git"
# For tests/test_update.py: a stand-in for GitHub, and only on this computer.
if re.fullmatch(r"http://127\.0\.0\.1:\d+", os.environ.get("LOCAL_AUDIO_TTS_GITHUB", "")):
    API, ZIP = (os.environ["LOCAL_AUDIO_TTS_GITHUB"] + part for part in ("/api", "/zip"))

ROOT = Path(__file__).resolve().parent.parent
VENV = ROOT / ".venv"
WORK = ROOT / ".update"
NEXT = WORK / "next"  # the new version, complete
NEW_VENV, OLD_VENV = WORK / "venv", WORK / "old-venv"
PREVIOUS = WORK / "previous"  # the files that the last update replaced
BASE = WORK / "base"  # the Python that applies the update
READY = WORK / "ready.json"  # what is left to do; while it exists, the launcher finishes the update
PROBLEM = WORK / "problem.txt"
INSTALLER = WORK / "needs-installer"  # tells the launcher to open the installer
LOG = WORK / "update.log"

OURS = {".git", ".tools", ".update", ".venv", "data", "models"}
NEEDED = ["Install.bat", "Start Local Audio TTS.bat", "app/server.py", "app/requirements.lock"]
RESTART = 75  # the launcher starts the app again after this exit code
NEEDS_INSTALLER = 3
FRESH = 3600  # seconds an answer from GitHub is good for
MAX_ZIP = 200_000_000
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
GENTLE = HIDDEN | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)

OFFLINE = "GitHub could not be reached. Check your internet connection and try again."
BUSY = "GitHub is not answering right now. Try again in a while."
DAMAGED = "The new version did not download correctly. Try again."
NO_PARTS = "The new components could not be installed. Check your internet connection and try again."
NO_SPACE = "There is not enough disk space for the update. Free at least 1 GB and try again."
NOT_WORKING = "The new version did not pass its test on this PC, so nothing was changed."
IN_USE = "A file was in use, so the update was undone. Close the app's other windows and try again."
OWN_CHANGES = "This copy has changes of its own, so it has to be updated with git."


class UpdateError(Exception):
    """A problem to show to the person as it is."""


class Missing(UpdateError):
    """GitHub doesn't know what was asked for."""


def log(text):
    try:
        WORK.mkdir(exist_ok=True)
        with LOG.open("a", encoding="utf-8") as file:
            file.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    except OSError:
        pass


# What this copy is, and what GitHub has


def git(*arguments):
    """Run git here. Returns its exit code and output."""
    try:
        done = subprocess.run(
            ["git", "-C", str(ROOT), *arguments],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
            stdin=subprocess.DEVNULL, creationflags=HIDDEN, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as error:
        return 1, str(error)
    return done.returncode, (done.stdout + done.stderr).strip()


def installed():
    """This copy's commit, its date in Unix time, and whether it is a git clone.

    GitHub writes the first two in version.txt when it makes a ZIP (see .gitattributes)."""
    try:
        text = (ROOT / "app" / "version.txt").read_text(encoding="utf-8")
    except OSError:
        text = ""
    clone = False
    if "$Format" in text and (ROOT / ".git").exists():
        clone, (_, text) = True, git("log", "-1", "--format=%H %ct")
    found = re.fullmatch(r"([0-9a-f]{40}) (\d+)", text.strip())
    return (found[1], int(found[2]), clone) if found else (None, None, clone)


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Local-Audio-TTS"})
    try:
        return urllib.request.urlopen(request, timeout=20)
    except urllib.error.HTTPError as error:
        error.close()
        log(f"{url}: HTTP {error.code}")
        raise (Missing if error.code in (404, 422) else UpdateError)(BUSY) from None
    except (OSError, ssl.SSLError) as error:
        log(f"{url}: {error}")
        raise UpdateError(OFFLINE) from None


def ask(path):
    try:
        with fetch(API + path) as answer:
            return json.load(answer)
    except (OSError, ValueError) as error:
        log(f"{path}: {error}")
        raise UpdateError(BUSY) from None


def newest(commit, clone=False):
    """The newest version on GitHub, or None if this copy has it already."""
    head = ask(f"/commits/{BRANCH}")
    latest = head["sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", latest):
        raise UpdateError(BUSY)
    if latest == commit or (clone and not git("merge-base", "--is-ancestor", latest, "HEAD")[0]):
        return None
    commits = [head]
    if commit:
        try:
            between = ask(f"/compare/{commit}...{latest}")
            if between["status"] in ("behind", "identical"):
                return None
            commits = between["commits"]
        except Missing:
            pass  # this copy's commit is no longer in the history, or never was
    titles = [c["commit"]["message"].strip().split("\n")[0] for c in commits if len(c["parents"]) < 2]
    return {
        "commit": latest,
        "date": head["commit"]["committer"]["date"],
        "notes": [title[:160] for title in reversed(titles)][:8],
    }


# Getting it ready, while the app keeps working


def safe(name):
    """Whether a path from GitHub stays inside this folder."""
    parts = name.split("/")
    return not re.search(r'[\\:*?"<>|\x00-\x1f]', name) and not any(p.strip(". ") == "" for p in parts)


def ours(name):
    return name.split("/")[0].casefold() in OURS


def erase(path):
    """Delete a folder of .update, if it's there."""
    if path.exists():
        shutil.rmtree(path)


def download(commit):
    """The new version's files in NEXT. Returns their names."""
    erase(NEXT)
    NEXT.mkdir(parents=True)
    names = []
    with tempfile.TemporaryFile(dir=WORK) as archive:
        try:
            with fetch(f"{ZIP}/{commit}") as answer:
                while data := answer.read(1 << 16):
                    archive.write(data)
                    if archive.tell() > MAX_ZIP:
                        raise UpdateError(DAMAGED)
            with zipfile.ZipFile(archive) as pack:
                for item in pack.infolist():
                    name = item.filename.partition("/")[2]  # inside one folder, named by GitHub
                    if item.is_dir() or ours(name):
                        continue
                    if not safe(name) or item.file_size > MAX_ZIP:
                        raise UpdateError(DAMAGED)
                    target = NEXT / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with pack.open(item) as source, target.open("wb") as file:
                        shutil.copyfileobj(source, file)
                    names.append(name)
        except (OSError, zipfile.BadZipFile, EOFError) as error:
            log(f"Download: {error}")
            full = shutil.disk_usage(ROOT).free < 50_000_000
            raise UpdateError(NO_SPACE if full else DAMAGED) from None
    version = NEXT / "app" / "version.txt"
    if any(name not in names for name in NEEDED) or not version.is_file():
        raise UpdateError(DAMAGED)
    if not version.read_text(encoding="utf-8").startswith(commit):
        raise UpdateError(DAMAGED)
    return names


def dropped(commit, names):
    """The files of this copy's version that the new one no longer has."""
    if not commit:
        return []
    try:
        tree = ask(f"/git/trees/{commit}?recursive=1")["tree"]
    except UpdateError:
        return []  # a file left over does no harm
    kept = {name.casefold() for name in names}
    old = [entry["path"] for entry in tree if entry["type"] == "blob"]
    return [name for name in old if name.casefold() not in kept and safe(name) and not ours(name)]


def renew_components():
    """If the components changed, a second set in NEW_VENV, made by the new version's installer."""
    erase(NEW_VENV)
    old, new = (folder / "app" / "requirements.lock" for folder in (ROOT, NEXT))
    if old.is_file() and old.read_text(encoding="utf-8") == new.read_text(encoding="utf-8"):
        return False
    if shutil.disk_usage(ROOT).free < 1_000_000_000:
        raise UpdateError(NO_SPACE)
    engine, events = NEXT / "installer" / "engine.ps1", WORK / "components.txt"
    events.unlink(missing_ok=True)
    done = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(engine),
         "-UpdateFor", str(ROOT), "-Events", str(events)],
        cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, timeout=1800, creationflags=GENTLE,
    )  # fmt: skip
    if done.returncode:
        log(f"Components: {events.read_text(encoding='utf-8') if events.exists() else done.stderr}")
        raise UpdateError(NO_PARTS)
    return True


def try_out():
    """Let the new version test itself with this copy's model. Returns whether it needs the installer."""
    python = (NEW_VENV if NEW_VENV.is_dir() else VENV) / "Scripts" / "python.exe"
    if not python.is_file():
        python = Path(sys.executable)
    done = subprocess.run(
        [str(python), "-B", str(NEXT / "app" / "update.py"), "--test", str(ROOT / "models")],
        cwd=WORK, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=600, creationflags=GENTLE, env={**os.environ, "PYTHONUTF8": "1"},
    )  # fmt: skip
    if done.returncode not in (0, NEEDS_INSTALLER):
        log(f"Test: exit code {done.returncode}\n{done.stdout}{done.stderr}")
        raise UpdateError(NOT_WORKING)
    return done.returncode == NEEDS_INSTALLER


def check_clone(commit):
    """Fetch the commit into a git clone, and make sure that moving to it loses nothing."""
    _, branch = git("rev-parse", "--abbrev-ref", "HEAD")
    changed = git("status", "--porcelain", "--untracked-files=no")
    if branch != BRANCH or changed != (0, ""):
        raise UpdateError(OWN_CHANGES)
    code, said = git("fetch", "--no-tags", GIT, BRANCH)
    if code:
        log(f"git fetch: {said}")
        raise UpdateError(OFFLINE)
    if git("merge-base", "--is-ancestor", "HEAD", commit)[0]:
        raise UpdateError(OWN_CHANGES)


def prepare(commit, current, clone, step=lambda name: None):
    """Everything that can be done with the app open. At the end, READY says what is left."""
    step("download")
    READY.unlink(missing_ok=True)
    erase(PREVIOUS)
    if clone:
        check_clone(commit)
    names = download(commit)
    plan = {"commit": commit, "clone": clone, "files": names}
    plan["remove"] = [] if clone else dropped(current, names)
    step("components")
    renew_components()
    step("test")
    plan["installer"] = try_out()
    if VENV.is_dir():
        # Windows can't move a folder whose python.exe is running, so .venv gets swapped from outside.
        (BASE / "Scripts").mkdir(parents=True, exist_ok=True)
        for part in ("pyvenv.cfg", "Scripts/python.exe"):
            shutil.copyfile(VENV / part, BASE / part)
    draft = WORK / "ready.new"
    draft.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    os.replace(draft, READY)
    return plan


# Putting it in its place, with the app closed


def patiently(action, *arguments):
    """An antivirus may hold a file for a moment after the app closes."""
    for left in range(20, -1, -1):
        try:
            return action(*arguments)
        except PermissionError:
            if not left:
                raise
            time.sleep(0.25)


def put(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    draft = target.with_name(target.name + ".new")
    shutil.copyfile(source, draft)
    try:
        patiently(os.replace, draft, target)
    except OSError:
        draft.unlink(missing_ok=True)
        raise


def swap_components(undo):
    if not NEW_VENV.is_dir():
        return
    if VENV.is_dir():  # it isn't if a power cut stopped this here
        erase(OLD_VENV)
        patiently(os.rename, VENV, OLD_VENV)
    undo.append(lambda: patiently(os.rename, OLD_VENV, VENV))
    patiently(os.rename, NEW_VENV, VENV)
    undo.append(lambda: patiently(os.rename, VENV, NEW_VENV))


def keep(name):
    """Save a file before it is replaced: people may have edited theirs."""
    if not (PREVIOUS / name).exists():
        put(ROOT / name, PREVIOUS / name)


def swap_files(plan, undo):
    for name in plan["files"]:
        new, old = NEXT / name, ROOT / name
        if old.is_file():
            if filecmp.cmp(new, old, shallow=False):
                continue
            keep(name)
            undo.append(lambda old=old, name=name: put(PREVIOUS / name, old))
        else:
            undo.append(lambda old=old: old.unlink(missing_ok=True))
        put(new, old)
    for name in plan["remove"]:
        old = ROOT / name
        if old.is_file():
            keep(name)
            undo.append(lambda old=old, name=name: put(PREVIOUS / name, old))
            patiently(old.unlink)
            for folder in list(old.parents)[: name.count("/")]:
                shutil.rmtree(folder / "__pycache__", ignore_errors=True)
                if any(folder.iterdir()):
                    break
                folder.rmdir()


def apply():
    """Finish what prepare() left ready, all of it or nothing. Safe to run again after a power cut."""
    undo = []
    try:
        plan = json.loads(READY.read_text(encoding="utf-8"))
        swap_components(undo)
        if plan["clone"]:
            code, said = git("merge", "--ff-only", plan["commit"])
            if code:
                log(f"git merge: {said}")
                raise UpdateError(OWN_CHANGES)
        else:
            swap_files(plan, undo)
    except Exception as error:
        log(f"Not applied: {type(error).__name__}: {error}")
        for action in reversed(undo):
            try:
                action()
            except OSError as problem:
                log(f"Not undone: {problem}")
        PROBLEM.write_text(str(error) if isinstance(error, UpdateError) else IN_USE, encoding="utf-8")
        READY.unlink(missing_ok=True)
        return 1
    if plan["installer"]:
        INSTALLER.touch()
    READY.unlink()
    log(f"Updated to {plan['commit']}")
    return 0


def tidy():
    """Remove what an update leaves behind, except the files it replaced."""
    if not READY.exists():
        for folder in (NEXT, NEW_VENV, OLD_VENV, BASE):
            shutil.rmtree(folder, ignore_errors=True)
        (WORK / "components.txt").unlink(missing_ok=True)


# The new version's test of itself


def test(models):
    """Load the model, serve every page and speak. 0 when it works, NEEDS_INSTALLER if the model changed."""
    import download_models
    import server
    from engine import Engine

    if download_models.problems(models):
        return NEEDS_INSTALLER
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as voices:
        engine = Engine(models=models, voices=voices)
        studio = server.Studio(0, engine)
        threading.Thread(target=studio.serve_forever, daemon=True).start()
        engine.load()
        if engine.state != "ready":
            raise RuntimeError(engine.error)
        base = f"http://127.0.0.1:{studio.server_address[1]}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for path in ["/", "/api/status", "/api/update"] + [f"/{file.name}" for file in server.WEB.iterdir()]:
            if not opener.open(base + path, timeout=30).read():
                raise RuntimeError(f"{path} is empty")
        body = json.dumps({"text": "Todo funciona.", "voice": "lucia", "language": "es", "seed": 42})
        headers = {"Origin": base, "Content-Type": "application/json"}
        request = urllib.request.Request(base + "/api/speak", body.encode(), headers)
        last = json.loads(opener.open(request, timeout=120).read().splitlines()[-1])
        if last["type"] != "done" or last["duration"] < 0.5:
            raise RuntimeError(f"/api/speak: {last}")
        studio.shutdown()
    return 0


# What the server offers to the page


class Updater:
    """One update at a time. States: idle, current, available, working, ready."""

    def __init__(self):
        self.commit, self.date, self.clone = installed()
        self.state, self.step, self.error = "idle", None, None
        self.latest, self.checked, self.installer = None, None, False
        self.restarts = os.environ.get("LOCAL_AUDIO_TTS_LAUNCHER") == "1"
        self._one = threading.Lock()
        if READY.exists():
            self.state = "ready"
        elif PROBLEM.exists():
            self.error = PROBLEM.read_text(encoding="utf-8")
            PROBLEM.unlink(missing_ok=True)

    def report(self):
        return {
            "version": {"commit": self.commit, "date": self.date},
            "state": self.state,
            "step": self.step,
            "error": self.error,
            "latest": self.latest,
            "installer": self.installer,
            "restarts": self.restarts,
        }

    def check(self, force=False):
        """Ask GitHub, unless it answered a short while ago. Raises UpdateError."""
        if not self._one.acquire(blocking=False):
            return  # an update is under way, or another page is asking
        try:
            recent = self.checked is not None and time.monotonic() - self.checked < FRESH
            if self.state == "ready" or (recent and not force):
                return
            self.latest = newest(self.commit, self.clone)
            self.checked = time.monotonic()
            self.state = "available" if self.latest else "current"
        finally:
            self._one.release()

    def start(self):
        if self._one.acquire(blocking=False):
            if self.state != "available":
                return self._one.release()
            self.state, self.step, self.error = "working", "download", None
            threading.Thread(target=self._work, name="update", daemon=True).start()

    def _work(self):
        try:
            # The notice may be hours old, and the version it announced replaced since.
            self.latest = newest(self.commit, self.clone)
            if not self.latest:
                self.state = "current"
                return
            plan = prepare(self.latest["commit"], self.commit, self.clone, self._show)
            self.installer = plan["installer"]
            self.state = "ready"
        except Exception as error:
            log(f"Not ready: {type(error).__name__}: {error}")
            self.error = str(error) if isinstance(error, UpdateError) else NOT_WORKING
            self.state = "available"
        finally:
            self.step = None
            self._one.release()

    def _show(self, step):
        self.step = step


if __name__ == "__main__":
    if sys.argv[1:] == ["--apply"]:
        sys.exit(apply())
    if sys.argv[1:2] == ["--test"] and len(sys.argv) == 3:
        sys.exit(test(Path(sys.argv[2])))
    sys.exit(__doc__)
