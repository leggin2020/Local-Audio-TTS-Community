"""NeuTTS Mini 1's files in ./models: what is missing or damaged, and the download.

Only the files a Windows CPU needs are fetched (about 235 MB): the speech model, the audio
decoder, the voice-cloning encoder and the Japanese dictionary. Apple's Core ML files are skipped.
Install.bat does all of this; for developers, with a Hugging Face login of their own:

    python app/download_models.py            download what is missing, then verify
    python app/download_models.py --check    verify only, no network
"""

import hashlib
import os
import sys
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

REPO = "neuphonic/neutts-mini-1"
# The revision neutts 2.0.1 was released with, so the engine and the weights always match.
REVISION = "0d00c58515ae2063ef41a9781a64005a0bab6ed0"
# Of that revision's SHA256SUMS. Change both together: a PC with another model then fetches this one.
SUMS_SHA256 = "bb220e2abbee5c3aa02614b174b9989284e29f0146ffc053047a12144507b3c5"
MODELS = Path(__file__).resolve().parent.parent / "models"
DOWNLOAD_MB = 235
REQUIRED = [
    "neutts-backbone-q8_0.gguf",
    "neutts-decoder-q8_0.gguf",
    "neutts-voice-encoder-q8_0.gguf",
    "japanese/sys.dic",
    "japanese/matrix.bin",
    "japanese/char.bin",
    "japanese/unk.dic",
]
PATTERNS = [
    "*.gguf",
    "japanese/*",
    "licenses/*",
    "config.json",
    "SHA256SUMS",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
]


def problems(models=MODELS):
    """The needed files that are missing or don't match the publisher's checksums."""
    sums = models / "SHA256SUMS"
    if not sums.is_file() or hashlib.sha256(sums.read_bytes()).hexdigest() != SUMS_SHA256:
        return ["SHA256SUMS"]
    wanted = {}
    for line in sums.read_text(encoding="utf-8").splitlines():
        digest, _, name = line.partition(" ")
        name = name.strip().lstrip("*").removeprefix("./")
        if digest and (name.endswith(".gguf") or name.startswith("japanese/")):
            wanted[name] = digest.lower()
    found = [name for name in REQUIRED if name not in wanted]
    for name, digest in wanted.items():
        path = models / name
        if not path.is_file():
            found.append(name)
            continue
        with path.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != digest:
                found.append(name)
    return found


def download(token=None, models=MODELS):
    """Fetch what is missing. Files found damaged are fetched again."""
    from huggingface_hub import snapshot_download

    for name in problems(models):
        (models / name).unlink(missing_ok=True)
        (models / ".cache" / "huggingface" / "download" / f"{name}.metadata").unlink(missing_ok=True)
    snapshot_download(
        REPO, revision=REVISION, allow_patterns=PATTERNS, local_dir=models, token=token
    )


def megabytes(models=MODELS):
    """What is in the folder so far, a download under way included."""
    total = 0
    for folder, _, files in os.walk(models):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(folder, name))
            except OSError:
                pass  # moved to its place meanwhile
    return round(total / 1e6)


def main():
    if "--check" not in sys.argv:
        download()
    found = problems()
    print(f"Missing or damaged: {', '.join(found)}" if found else f"Verified: {megabytes()} MB in {MODELS}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
