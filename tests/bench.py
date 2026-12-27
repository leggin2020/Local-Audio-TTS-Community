"""Measures the running studio: time to first audio, speed and memory. Standard library only.

    .venv\\Scripts\\python.exe tests\\bench.py --base http://127.0.0.1:7869 [--voice amelia] [--out bench.json]

Speed is seconds of audio per second of waiting. Times are measured here, so they include the web server.
The rounds stop when --budget seconds are used up. Close other programs first for steady numbers.
"""

import argparse
import json
import sys
import threading
import time
from statistics import median

sys.dont_write_bytecode = True
from client import Api  # noqa: E402

MEDIUM = ("The little harbour wakes up slowly in the winter. First the baker opens his door, and the smell "
          "of fresh bread drifts along the empty street.")
TEXTS = {
    "short": "The kettle is on and the bread is warm.",
    "medium": MEDIUM,
    "long": MEDIUM + " Then the fishing boats come home, one after another, with their lamps still burning. "
            "The gulls follow them and complain about everything. By nine the market is full of voices, "
            "and somebody is always laughing near the coffee stand.",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://127.0.0.1:7869")
    parser.add_argument("--voice", help="a voice id (default: the first English one)")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--budget", type=float, default=50, help="seconds; no new request starts after this")
    parser.add_argument("--out", help="also write the numbers to this JSON file")
    args = parser.parse_args()

    api = Api(args.base)
    status = api.wait_ready()
    voice = args.voice or next(v["id"] for v in api.voices()["builtin"] if v["language"] == "en")
    memory, finished = [status["memoryMB"]], threading.Event()

    def watch():
        while not finished.wait(0.5):
            memory.append(api.status()["memoryMB"])

    threading.Thread(target=watch, daemon=True).start()
    began = time.perf_counter()
    api.speak("Ready.", voice, "en")  # the first request after a pause is slower
    runs = {name: [] for name in TEXTS}
    for n in range(args.rounds):
        for name, text in TEXTS.items():
            if time.perf_counter() - began < args.budget:
                c = api.speak(text, voice, "en", seed=n)
                runs[name].append((c.first_audio, c.seconds / c.wall, c.seconds, c.wall, c.done["firstAudio"]))
    finished.set()
    memory.append(api.status()["memoryMB"])

    print(f"{status['model']} on {status['cpu']}, {status['threads']} threads, voice {voice}")
    print(f"{'text':<8}{'chars':>6}{'runs':>6}{'first audio':>13}{'speed':>8}{'slowest':>9}{'audio':>9}{'wait':>8}")
    result = {"cpu": status["cpu"], "threads": status["threads"], "voice": voice, "texts": {}}
    for name, rows in runs.items():
        if not rows:
            print(f"{name:<8}{len(TEXTS[name]):>6}{0:>6}  no time left: raise --budget")
            continue
        first, speed, seconds, wall, first_server = (median(x) for x in zip(*rows))
        slowest = min(r[1] for r in rows)
        print(f"{name:<8}{len(TEXTS[name]):>6}{len(rows):>6}{first * 1000:>10.0f} ms{speed:>7.1f}x{slowest:>8.1f}x"
              f"{seconds:>7.1f} s{wall:>6.1f} s")
        result["texts"][name] = dict(
            characters=len(TEXTS[name]), runs=len(rows), firstAudio=round(first, 3), speed=round(speed, 2),
            slowestSpeed=round(slowest, 2), seconds=round(seconds, 2), wait=round(wall, 2),
            firstAudioOnServer=first_server)
    result["memoryMB"] = {"before": memory[0], "highest": max(memory), "after": memory[-1]}
    print(f"server memory: {memory[0]} MB before, {max(memory)} MB at most, {memory[-1]} MB after")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=1)


if __name__ == "__main__":
    main()
