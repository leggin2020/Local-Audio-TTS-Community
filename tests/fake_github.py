"""The four answers of GitHub that updates use, made from a git repository on this computer.

    python tests/fake_github.py path/to/repository [--port 7880]

Start the app with LOCAL_AUDIO_TTS_GITHUB=http://127.0.0.1:7880 and it takes its updates from there.
"""

import argparse
import io
import json
import re
import subprocess
import sys
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class GitHub(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, repository, port=0):
        self.repository, self.asked = str(repository), []
        self.trouble = None  # limit, cut, outside, unmarked or incomplete
        super().__init__(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.server_address[1]}"

    def git(self, *arguments):
        command = ["git", "-C", self.repository, *arguments]
        return subprocess.run(command, check=True, capture_output=True).stdout

    def commit(self, sha):
        text = self.git("show", "-s", "--format=%H%n%cI%n%P%n%B", sha).decode()
        sha, date, parents, message = text.split("\n", 3)
        return {
            "sha": sha,
            "commit": {"message": message.strip(), "committer": {"date": date}},
            "parents": [{"sha": parent} for parent in parents.split()],
        }

    def compare(self, old, new):
        ahead = self.git("rev-list", "--reverse", f"{old}..{new}").decode().split()
        behind = self.git("rev-list", f"{new}..{old}").decode().split()
        status = "diverged" if ahead and behind else "ahead" if ahead else "behind" if behind else "identical"
        return {"status": status, "commits": [self.commit(sha) for sha in ahead]}

    def tree(self, sha):
        lines = self.git("ls-tree", "-r", "-z", sha).decode().split("\0")
        entries = [line.split("\t") for line in lines if line]
        return {"tree": [{"type": info.split()[1], "path": path} for info, path in entries]}

    def zip(self, sha):
        # As GitHub, which runs on Linux: text files get the line ends that .gitattributes says.
        options = ("-c", "core.autocrlf=false", "-c", "core.eol=lf")
        data = self.git(*options, "archive", "--format=zip", f"--prefix=Repo-{sha}/", sha)
        if self.trouble == "cut":
            return data[: len(data) // 2]
        if self.trouble in ("outside", "unmarked", "incomplete"):
            changed = io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(changed, "w") as new:
                for item in old.infolist():
                    content = old.read(item)
                    if self.trouble == "unmarked" and item.filename.endswith("version.txt"):
                        content = b"$Format:%H %ct$\n"
                    if self.trouble == "incomplete" and item.filename.endswith("server.py"):
                        continue
                    new.writestr(item.filename, content)
                if self.trouble == "outside":
                    new.writestr(f"Repo-{sha}/app/../../outside.txt", "x")
            return changed.getvalue()
        return data


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        hub = self.server
        hub.asked.append(self.path)
        if hub.trouble == "limit":
            return self.reply({"message": "API rate limit exceeded"}, 403)
        try:
            if self.path == "/api/commits/main":
                return self.reply(hub.commit("main"))
            if found := re.fullmatch(r"/api/compare/(\w+)\.\.\.(\w+)", self.path):
                return self.reply(hub.compare(*found.groups()))
            if found := re.fullmatch(r"/api/git/trees/(\w+)\?recursive=1", self.path):
                return self.reply(hub.tree(found[1]))
            if found := re.fullmatch(r"/zip/(\w+)", self.path):
                return self.reply(hub.zip(found[1]))
        except subprocess.CalledProcessError:
            pass
        self.reply({"message": "Not Found"}, 404)

    def reply(self, data, status=200):
        data = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        self.end_headers()  # without a length, as GitHub's ZIPs
        self.wfile.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("repository")
    parser.add_argument("--port", type=int, default=7880)
    options = parser.parse_args()
    server = GitHub(options.repository, options.port)
    print(f"{options.repository} at {server.url}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        sys.exit()
