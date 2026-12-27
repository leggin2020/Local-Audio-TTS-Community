"""The real server with a stand-in for the model, which makes tones: for work on the interface and
the API without the model files.

    .venv\\Scripts\\python.exe tests\\mock_server.py [--port 7871]
"""

import argparse
import sys
import tempfile
import time
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import numpy as np

import server
from engine import SAMPLE_RATE, Engine


class Tones:
    """The part of NeuTTSMini's interface that the studio uses."""

    def __init__(self):
        self._seed, self._added = 42, {}

    def warmup(self):
        time.sleep(1.5)

    def infer_stream_with_words(self, text, speaker, language):
        from neutts.neutts_mini import Word

        random = np.random.default_rng([self._seed, len(speaker)])
        pitch = 110 + 12 * (sum(map(ord, speaker)) % 14)
        words = text.split() if language not in ("zh", "ja") else [c for c in text if c.isalnum()]
        at = 0.0
        for word in words:
            seconds = 0.12 + 0.055 * min(len(word), 14)
            t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
            note = pitch * 2 ** (random.integers(-3, 4) / 12)
            shape = np.sin(np.pi * t / seconds) ** 0.6
            tone = 0.25 * shape * (np.sin(2 * np.pi * note * t) + 0.3 * np.sin(4 * np.pi * note * t))
            time.sleep(seconds * 0.2)
            yield tone.astype(np.float32), [Word(word, at, at + seconds)]
            at += len(t) / SAMPLE_RATE

    def add_voice(self, name, audio, transcript, language=None, save_as=None):
        if save_as:
            time.sleep(0.8)
            Path(save_as).write_bytes(b"mock")
            if len(audio[0]) < 3 * SAMPLE_RATE:
                warnings.warn(
                    "A recording under 3 seconds clones the voice less closely; "
                    "5 to 8 seconds works best."
                )
        self._added[name] = language

    def remove_voice(self, name):
        del self._added[name]


class MockEngine(Engine):
    def load(self):
        self.has_encoder = self.has_japanese = True
        self._tts = Tones()
        self.builtin = server.engine_module.catalog.builtin_voices(self._voice_list())
        self._read_clones()
        self._tts.warmup()
        self.state = "ready"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=7871)
    port = parser.parse_args().port
    with tempfile.TemporaryDirectory(prefix="neutts-mock-") as folder:
        sys.exit(server.serve(MockEngine(voices=folder), port))
