"""NeuTTS Mini 1 on the CPU: loading, streaming speech, and the saved cloned voices.

One request runs at a time, because a single one already uses the processor's cores well.
"""

import base64
import json
import os
import re
import secrets
import threading
import time
import warnings
from pathlib import Path

# Before neutts is imported: no usage report, and never the network once the models are here.
os.environ.update(
    NEUTTS_TELEMETRY="0", DO_NOT_TRACK="1", HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1"
)

import numpy as np

import catalog
import textwork
from download_models import REQUIRED

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_RATE = 24_000
MAX_TEXT = 5_000
MAX_TRANSCRIPT = 600
MIN_REFERENCE, MAX_REFERENCE = 1.0, 20.0
MAX_CLONES = 200
NOTHING_TO_SAY = "There is nothing to say in that text: add some words."
SKIPPED = "Part of the text was skipped, because this language has no reading for it."
_CLONE_ID = re.compile(r"c_[0-9a-f]{8}\Z")


class UserError(ValueError):
    """A problem to show to the person as it is."""


class NotReady(RuntimeError):
    """The model is still loading, or could not load."""


def default_threads():
    """One thread per physical core, up to 4. On a 4-core laptop, more made no measurable
    difference and 2 kept about 90% of the speed."""
    chosen = os.environ.get("LOCAL_AUDIO_TTS_THREADS", "")
    if chosen.isdigit() and 0 < int(chosen) <= 64:
        return int(chosen)
    return max(1, min(4, (os.cpu_count() or 4) // 2))


class Engine:
    def __init__(self, models=ROOT / "models", voices=ROOT / "data" / "voices", threads=None):
        self.models, self.folder = Path(models), Path(voices)
        self.threads = threads or default_threads()
        self.state, self.error = "loading", None
        self.builtin = []
        self.clones = {}
        self.has_encoder = self.has_japanese = False
        self._tts = None
        self._gate = threading.Lock()
        self.busy = False

    # Loading

    def load(self):
        try:
            missing = [name for name in REQUIRED if not (self.models / name).is_file()]
            if any(name.endswith(("backbone-q8_0.gguf", "decoder-q8_0.gguf")) for name in missing):
                raise FileNotFoundError(
                    "The voice model is not installed yet. Close this window and run Install.bat."
                )
            self.has_encoder = "neutts-voice-encoder-q8_0.gguf" not in missing
            self.has_japanese = not any(name.startswith("japanese/") for name in missing)
            self._tts = self._open()
            self.builtin = catalog.builtin_voices(self._voice_list())
            self._read_clones()
            self._tts.warmup()
            self.state = "ready"
        except Exception as error:
            self.state, self.error = "error", str(error)
            print(f"The model could not load: {error}", flush=True)

    def _open(self):
        from neutts import NeuTTSMini

        folder = self.models.resolve()
        if not str(folder).isascii():
            # The Japanese reader can't open a path with accents, such as C:\\Users\\José. Seen
            # from the folder above, the path has none.
            os.chdir(folder.parent)
            folder = folder.name
        return NeuTTSMini(
            str(folder), seed=42, n_threads=self.threads, neural_engine="off", telemetry=False
        )

    def _voice_list(self):
        from neutts.neutts_mini import _VOICES

        return _VOICES

    def _need_ready(self):
        if self.state != "ready":
            raise NotReady(self.error or "The voice model is still loading. Try again in a moment.")

    # Speech

    def check(self, text, voice, language, seed):
        """Validate a request before anything is sent. Returns what speak() needs."""
        self._need_ready()
        if not isinstance(text, str) or not text.strip():
            raise UserError("Enter some text to speak.")
        if len(text) > MAX_TEXT:
            raise UserError(f"The text is too long: use up to {MAX_TEXT:,} characters.")
        if language not in catalog.CODES:
            raise UserError("Choose one of the nine languages.")
        if not isinstance(voice, str) or not (
            voice in self.clones or any(v["id"] == voice for v in self.builtin)
        ):
            raise UserError("That voice is not available. Choose another one.")
        spoken_as = self.clones[voice]["language"] if voice in self.clones else None
        if not self.has_japanese and "ja" in (language, spoken_as):
            raise UserError("Japanese needs its dictionary. Run Install.bat again to download it.")
        if seed is None:
            seed = secrets.randbelow(2**32)
        if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2**53:
            raise UserError("The seed must be a whole number, 0 or more.")
        text = textwork.clean(text)
        segments = textwork.split(text, language)
        if not segments:
            raise UserError(NOTHING_TO_SAY)
        return text, voice, language, seed, segments

    def speak(self, text, voice, language, seed, segments):
        """Yield the events of one request. Closing the generator stops the engine."""
        clip = secrets.token_hex(4)
        pieces, notices = [], []
        with self._gate:
            self.busy = True
            try:
                began = time.perf_counter()
                first = None
                if voice in self.clones:
                    self._open_clone(voice)
                self._tts._seed = seed  # the same seed gives the same audio
                yield {
                    "type": "start",
                    "id": clip,
                    "sampleRate": SAMPLE_RATE,
                    "segments": len(segments),
                    "seed": seed,
                }
                index = textwork.utf16_index(text)
                samples = 0
                for number, segment in enumerate(segments):
                    marked = textwork.tokens(text, segment, language)
                    base, words, sent = samples / SAMPLE_RATE, [], 0
                    try:
                        for chunk, new in self._stream(text, segment, voice, language, notices):
                            if len(chunk):
                                pcm = _pcm16(chunk)
                                pieces.append(pcm)
                                samples += len(chunk)
                                first = first or time.perf_counter() - began
                                yield {"type": "audio", "pcm": base64.b64encode(pcm).decode()}
                            if new:
                                words += [(w.text, base + w.start, base + w.end) for w in new]
                                timed = textwork.align(marked, words, False, language)
                                if len(timed) > sent:
                                    sent = len(timed)
                                    yield _marks(number, timed, index, samples, final=False)
                    except ValueError as error:
                        if "nothing to say" not in str(error):
                            raise
                        notices.append(SKIPPED)  # another script: go on with the rest of the text
                        continue
                    timed = textwork.align(marked, words, True, language)
                    yield _marks(number, timed, index, samples, final=True)
                    if number < len(segments) - 1:
                        silence = bytes(2 * int(segment.pause * SAMPLE_RATE))
                        pieces.append(silence)
                        samples += len(silence) // 2
                        yield {"type": "audio", "pcm": base64.b64encode(silence).decode()}
                if not samples:
                    raise UserError(NOTHING_TO_SAY)
                elapsed = time.perf_counter() - began
            finally:
                self.busy = False
        duration = samples / SAMPLE_RATE
        yield {
            "type": "done",
            "id": clip,
            "duration": round(duration, 3),
            "elapsed": round(elapsed, 3),
            "firstAudio": round(first or elapsed, 3),
            "speed": round(duration / elapsed, 2) if elapsed else 0,
            "notices": list(dict.fromkeys(notices)),
            "_pcm": b"".join(pieces),
        }

    def _stream(self, text, segment, voice, language, notices):
        """One engine call, with its warnings collected."""
        line = " ".join(text[segment.start : segment.end].split())
        stream = self._tts.infer_stream_with_words(line, speaker=voice, language=language)
        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                yield from stream
            if any("30 s limit" in str(w.message) for w in caught):
                notices.append(
                    "Part of the text was cut at the 30 second limit. Add a full stop or a line "
                    "break inside the longest sentence."
                )
        finally:
            stream.close()

    # Cloned voices

    def _read_clones(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        for path in sorted(self.folder.glob("c_*.json")):
            try:
                voice = json.loads(path.read_text(encoding="utf-8"))
                if _CLONE_ID.match(voice["id"]) and path.with_suffix(".mtv").is_file():
                    self.clones[voice["id"]] = voice
            except (OSError, ValueError, KeyError, TypeError) as error:
                print(f"Skipped a saved voice, {path.name}: {error}", flush=True)

    def _open_clone(self, voice):
        if voice not in self._tts._added:
            info = self.clones[voice]
            self._tts.add_voice(
                voice, str(self.folder / f"{voice}.mtv"), info["transcript"], info["language"]
            )

    def clone(self, name, language, transcript, samples, consent):
        self._need_ready()
        if consent is not True:
            raise UserError("Confirm that this is your voice, or that you have permission to use it.")
        if not self.has_encoder:
            raise UserError("Voice cloning needs its encoder. Run Install.bat again to download it.")
        name = " ".join(name.split()) if isinstance(name, str) else ""
        if not 0 < len(name) <= 40:
            raise UserError("Give the voice a name of up to 40 characters.")
        if language not in catalog.CODES:
            raise UserError("Choose the language of the recording.")
        transcript = " ".join(textwork.clean(transcript).split()) if isinstance(transcript, str) else ""
        if not textwork.speakable(transcript):
            raise UserError("Enter the exact words spoken in the recording.")
        if len(transcript) > MAX_TRANSCRIPT:
            raise UserError(f"The transcript is too long: use up to {MAX_TRANSCRIPT} characters.")
        seconds = len(samples) / SAMPLE_RATE
        if not MIN_REFERENCE <= seconds <= MAX_REFERENCE:
            raise UserError("Use a recording of 1 to 20 seconds. 5 to 8 seconds works best.")
        if not np.isfinite(samples).all():
            raise UserError("The recording is damaged. Record it again.")
        if np.abs(samples).max() < 0.005:
            raise UserError("The recording is silent. Check your microphone and try again.")
        if len(self.clones) >= MAX_CLONES:
            raise UserError("The voice library is full. Delete a voice you no longer use.")
        voice = f"c_{secrets.token_hex(4)}"
        path = self.folder / f"{voice}.mtv"
        with self._gate:
            self.busy = True
            try:
                began = time.perf_counter()
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    self._tts.add_voice(
                        voice, (samples, SAMPLE_RATE), transcript, language=language, save_as=str(path)
                    )
                notices = [str(w.message) for w in caught if issubclass(w.category, UserWarning)]
                info = {
                    "id": voice,
                    "name": name,
                    "language": language,
                    "transcript": transcript,
                    "created": int(time.time()),
                    "seconds": round(seconds, 1),
                    "notices": notices,
                }
                record = path.with_suffix(".json")
                record.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
                self.clones[voice] = info
                return info, notices, time.perf_counter() - began
            except ValueError as error:
                path.unlink(missing_ok=True)
                raise UserError(str(error)) from None
            except BaseException:
                path.unlink(missing_ok=True)
                raise
            finally:
                self.busy = False

    def delete(self, voice):
        self._need_ready()
        if voice not in self.clones:
            raise KeyError(voice)
        with self._gate:
            if self.clones.pop(voice, None) is None:
                raise KeyError(voice)
            if voice in self._tts._added:
                self._tts.remove_voice(voice)
            for suffix in (".json", ".mtv"):
                (self.folder / f"{voice}{suffix}").unlink(missing_ok=True)


def _pcm16(samples):
    return (np.clip(samples, -1.0, 1.0) * 32767.0).round().astype("<i2").tobytes()


def _marks(number, timed, index, samples, final):
    end = samples / SAMPLE_RATE
    marks = []
    for token, a, b in timed:
        start, stop = (index[token.start], index[token.end]) if index else (token.start, token.end)
        a, b = (min(a, end), min(b, end)) if final else (a, b)
        marks.append([start, stop, round(a, 3), round(max(a, b), 3)])
    return {"type": "marks", "segment": number, "final": final, "marks": marks}
