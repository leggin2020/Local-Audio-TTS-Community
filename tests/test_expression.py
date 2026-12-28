"""Tags, moods, pauses and breaths, with made-up sound: no server or model needed.

    .venv\\Scripts\\python.exe tests\\test_expression.py
"""

import base64
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "tests"))

import numpy as np

import catalog
import engine
import expression
import textwork
from expression import MOODS, PAUSES, RATE, Pacing
import mock_server
from mock_server import MockEngine
from textwork import Segment, Sound


def voice(seconds, hertz=200, movement=0.0):
    """A buzz with a throat's harmonics, whose pitch may move."""
    time = np.arange(int(seconds * RATE)) / RATE
    curve = hertz * 2 ** (movement * np.sin(2 * np.pi * 1.5 * time) / 12)
    phase = 2 * np.pi * np.cumsum(curve) / RATE
    return 0.1 * sum(np.sin(k * phase) / k for k in range(1, 12))


class Tags(unittest.TestCase):
    def plan(self, text, language="es", mood="natural"):
        shown = []
        for part in textwork.plan(text, language, mood):
            if isinstance(part, Sound):
                shown.append((part.kind, part.seconds))
            else:
                shown.append((part.mood, part.say or text[part.start : part.end]))
        return shown

    def test_moods(self):
        self.assertEqual(
            self.plan("Hola. [feliz] ¡Gané! [sad]Pero no.[/sad] Fin."),
            [("natural", "Hola."), ("happy", "¡Gané!"), ("sad", "Pero no."), ("natural", "Fin.")],
        )
        self.assertEqual(self.plan("[triste]Uno.[/triste] Dos.", mood="calm"), [("sad", "Uno."), ("calm", "Dos.")])
        self.assertEqual(self.plan("[natural]Uno.", mood="calm"), [("natural", "Uno.")])

    def test_every_button_of_the_page_is_understood(self):
        script = (ROOT / "app/web/i18n.js").read_text(encoding="utf-8")
        rows = [line for line in script.splitlines() if line.startswith("    tags: {")]
        self.assertEqual(len(rows), 2)
        for row in rows:
            pairs = dict(pair.split(": ") for pair in row.strip()[len("tags: { ") : -len(" },")].split(", "))
            for name, word in pairs.items():
                asked = textwork.tag(word.strip("'"))
                if name in MOODS:
                    self.assertEqual(asked, ("mood", name))
                    self.assertEqual(textwork.tag("/" + word.strip("'")), ("mood", ""))
                else:
                    self.assertEqual(asked[0], name)

    def test_pauses(self):
        for text, seconds in (
            ("pausa", 1.0), ("pause 2s", 2.0), ("pausa 1,5 s", 1.5), ("PAUSE 0.3", 0.3), ("pausa larga", 1.6),
            ("short pause", 0.5), ("pausa 99s", textwork.MAX_PAUSE),
        ):  # fmt: skip
            with self.subTest(text):
                self.assertEqual(textwork.tag(text), Sound("pause", seconds))

    def test_sounds(self):
        self.assertEqual(self.plan("Ay. [suspiro] Bueno."), [("natural", "Ay."), ("sigh", 0.75), ("natural", "Bueno.")])
        self.assertEqual(self.plan("[risa] Sí."), [("happy", "¡Ja, ja, ja!"), ("natural", "Sí.")])
        self.assertEqual(self.plan("[laughs]", "en"), [("happy", "Ha ha ha!")])

    def test_other_brackets_are_text(self):
        for text in ("Dijo «haiga» [sic].", "Mira la nota [1].", "[pausado]", "array[i]", "[ ]x"):
            with self.subTest(text):
                self.assertEqual([part[1] for part in self.plan(text)], [text])

    def test_only_tags_is_nothing_to_say(self):
        self.assertEqual(textwork.plan("[feliz] [pausa] [suspiro]", "es"), [])

    def test_nothing_is_lost(self):
        text = "Uno, dos. [happy] ¿Tres? [pausa 1s] Cuatro... [sic] cinco\n\n[/happy]Seis [sigh] siete" * 20
        spoken = "".join(s for kind, s in self.plan(text) if kind in MOODS)
        for tag in ("[happy]", "[/happy]", "[pausa 1s]", "[sigh]"):
            text = text.replace(tag, "")
        self.assertEqual("".join(spoken.split()), "".join(text.split()))

    def test_tags_to_hide(self):
        text = "[feliz] Hola [suspiro] [/feliz]y adiós"
        for start, end in reversed(textwork.mood_tags(text)):
            text = text[:start] + text[end:]
        self.assertEqual(text, "Hola [suspiro] y adiós")

    def test_stops(self):
        for text, marks in (
            ("Hola, soy yo: el Dr. Paz; y... ¡tú! (¿Sí?)", [",", ":", ";", "…", "!", "?"]),
            ("Son 1,250.50 pesos.", ["."]),
            ("你好，你好吗？很好。", [",", "?", "."]),
        ):
            with self.subTest(text):
                self.assertEqual(textwork.stops(text, Segment(0, len(text), 0)), marks)


class Shape(unittest.TestCase):
    def middle(self, clip):
        hertz = expression.pitch(clip)
        return np.median(hertz[hertz > 0])

    def movement(self, clip):
        hertz = expression.pitch(clip)
        return np.std(12 * np.log2(hertz[hertz > 0]))

    def test_pitch_is_measured(self):
        for hertz in (90, 130, 210, 320):
            self.assertAlmostEqual(self.middle(voice(1, hertz)), hertz, delta=hertz * 0.03)

    def test_moods_change_what_they_say(self):
        clip = voice(3, 200, movement=2)
        for name, mood in MOODS.items():
            if mood.whisper:
                continue
            with self.subTest(name):
                made = expression.shape(clip, mood).astype(np.float64)
                rise = 12 * np.log2(self.middle(made) / self.middle(clip))
                self.assertAlmostEqual(rise, mood.shift, delta=0.8)
                self.assertAlmostEqual(self.movement(made) / self.movement(clip), mood.span, delta=0.3)
                self.assertAlmostEqual(len(made) / len(clip), 1 / mood.pace, delta=0.02)
                self.assertTrue(np.isfinite(made).all() and np.abs(made).max() < 1)

    def test_strength(self):
        clip = voice(2, 200, movement=2)
        soft, normal, strong = (self.middle(expression.shape(clip, MOODS["excited"], s).astype(np.float64)) for s in ("soft", "normal", "strong"))
        self.assertLess(soft, normal)
        self.assertLess(normal, strong)

    def test_whisper_has_no_voice(self):
        made = expression.shape(voice(2), MOODS["whisper"]).astype(np.float64)
        self.assertLess(np.mean(expression.pitch(made) > 0), 0.2)

    def test_silence_and_noise_do_no_harm(self):
        for clip in (np.zeros(RATE), np.random.default_rng(1).standard_normal(RATE) * 0.1):
            for mood in MOODS.values():
                self.assertTrue(np.isfinite(expression.shape(clip, mood)).all())


class Pauses(unittest.TestCase):
    WORDS = [("Uno,", 0.0, 0.5), ("dos.", 0.7, 1.2), ("Tres", 1.4, 1.9), ("cuatro.", 1.9, 2.5)]

    def speech(self):
        sound = np.zeros(int(2.7 * RATE))
        for _, start, end in self.WORDS:
            sound[int(start * RATE) : int(end * RATE)] = voice(end - start, 180)[: int(end * RATE) - int(start * RATE)]
        return sound

    def run_it(self, step, pause=1.0, breaths=False, after=0.0, stops=(",", ".", ".")):
        """The speech in chunks of `step` samples, each word given with the chunk in which it ends."""
        sound, pace = self.speech(), Pacing(stops, pause, breaths, np.random.default_rng(3), 0.1)
        audio, words, given = [], [], 0
        for at in range(0, len(sound), step):
            new = [w for w in self.WORDS[given:] if w[2] * RATE <= at + step]
            given += len(new)
            chunk, moved = pace.feed(sound[at : at + step], new)
            audio.append(chunk)
            words += moved
        return np.concatenate([*audio, pace.finish(after)]), words

    def test_pauses_grow_and_words_keep_their_sound(self):
        audio, words = self.run_it(4000)
        gaps = [b[1] - a[2] for a, b in zip(words, words[1:])]
        self.assertAlmostEqual(gaps[0], 0.2, delta=0.05)
        self.assertGreater(gaps[1], PAUSES["."] * 0.8)
        self.assertLess(gaps[1], PAUSES["."] * 1.25)
        self.assertAlmostEqual(gaps[2], 0, delta=0.01)
        sound = self.speech()
        for (_, start, end), (_, a, b) in zip(self.WORDS, words):
            self.assertAlmostEqual(b - a, end - start, places=6)
            edge = 480
            before = sound[int(start * RATE) + edge : int(end * RATE) - edge]
            now = audio[round(a * RATE) + edge :][: len(before)]
            self.assertLess(np.abs(before - now).max(), 1e-3)

    def test_chunks_make_no_difference(self):
        whole, words = self.run_it(10**6)
        for step in (700, 3840, 15360):
            audio, again = self.run_it(step)
            self.assertEqual(len(audio), len(whole))
            self.assertEqual(words, again)

    def test_none_wanted(self):
        audio, words = self.run_it(4000, pause=0)
        self.assertEqual(words, self.WORDS)
        self.assertAlmostEqual(len(audio) / RATE, 2.65, delta=0.01)

    def test_an_ellipsis_the_engine_reads_as_a_comma(self):
        _, words = self.run_it(4000, stops=("…", ".", "."))
        self.assertGreater(words[1][1] - words[0][2], 0.5)

    def test_words_that_run_together_are_not_cut(self):
        self.WORDS = [("Uno,", 0.0, 1.0), ("dos.", 1.0, 2.0)]
        self.speech = lambda: voice(2.2, 180)
        _, words = self.run_it(4000)
        self.assertEqual(words, self.WORDS)

    def test_breaths_are_soft_and_inside_pauses(self):
        self.WORDS = [("Largo.", 0.0, 3.0), ("Fin.", 3.2, 4.0)]
        self.speech = lambda: np.concatenate([voice(3, 180), np.zeros(int(0.2 * RATE)), voice(0.8, 180), np.zeros(4800)])
        with_air, words = self.run_it(4000, breaths=True)
        without, _ = self.run_it(4000)
        gap = slice(int(words[0][2] * RATE) + 3000, int(words[1][1] * RATE) - 1300)
        loud = lambda x: np.sqrt(np.mean(x**2))
        self.assertGreater(loud(with_air[gap]), 5 * loud(without[gap]))
        self.assertLess(loud(with_air[gap]), 0.1 * loud(with_air[: 2 * RATE]))


class Speaking(unittest.TestCase):
    """The whole engine with the stand-in for the model."""

    @classmethod
    def setUpClass(cls):
        mock_server.time = types.SimpleNamespace(sleep=lambda seconds: None)  # no need to look real
        cls.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.studio = MockEngine(voices=cls.folder.name)
        cls.studio.load()

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def speak(self, text, language="es", voice="lucia", **options):
        events = list(self.studio.speak(*self.studio.check(text, voice, language, 1, **options)))
        self.assertFalse(self.studio.busy)
        return events

    def test_tags_and_marks(self):
        text = "[sorprendida] ¿Qué? 😀 [suspiro] [feliz]Ya, vale.[/feliz] [risa]"
        events = self.speak(text)
        start, done = events[0], events[-1]
        self.assertEqual(start["segments"], 3)
        code = text.encode("utf-16-le")
        self.assertEqual([code[2 * a : 2 * b].decode("utf-16-le") for a, b in start["tags"]], ["[sorprendida] ", "[feliz]", "[/feliz]"])
        finals = [e for e in events if e["type"] == "marks" and e["final"]]
        self.assertEqual([e["segment"] for e in finals], [0, 1, 2])
        words = [code[2 * m[0] : 2 * m[1]].decode("utf-16-le") for e in finals for m in e["marks"]]
        self.assertEqual(words, ["¿Qué?", "Ya,", "vale.", "[risa]"])
        times = [m[2:] for e in finals for m in e["marks"]]
        self.assertEqual(times, sorted(times))
        self.assertLessEqual(times[-1][1], done["duration"] + 0.02)
        size = sum(len(base64.b64decode(e["pcm"])) for e in events if e["type"] == "audio")
        self.assertEqual(size, len(done["_pcm"]))

    def test_moods_are_made_once(self):
        first = self.speak("Hola.", voice="diego", mood="sad")
        self.assertEqual([e["mood"] for e in first if e["type"] == "preparing"], ["sad"])
        again = self.speak("Hola.", voice="diego", mood="sad")
        self.assertFalse([e for e in again if e["type"] == "preparing"])
        self.assertEqual(first[-1]["_pcm"], again[-1]["_pcm"])
        self.assertTrue(list(self.studio.moods.glob("diego_sad_normal.*.mtv")))

    def test_prepare(self):
        self.studio.prepare("carmen", "calm", "soft")
        self.assertFalse([e for e in self.speak("Hola.", voice="carmen", mood="calm", strength="soft") if e["type"] == "preparing"])

    def test_memory_has_a_limit(self):
        for mood in MOODS:
            for strength in expression.STRENGTHS:
                self.studio.prepare("oscar", mood, strength)
        self.assertLessEqual(len(self.studio._open_moods), engine.OPEN_MOODS)
        self.assertTrue(set(self.studio._open_moods) <= set(self.studio._tts._added))
        self.speak("Hola.", voice="oscar", mood="happy")

    def test_a_mood_that_fails_still_speaks(self):
        real = self.studio._tts.add_voice
        self.studio._tts.add_voice = lambda *a, **k: (_ for _ in ()).throw(ValueError("no"))
        try:
            done = self.speak("Hola.", voice="amelia", mood="angry")[-1]
        finally:
            self.studio._tts.add_voice = real
        self.assertEqual(done["notices"], [engine.NO_MOOD])
        self.assertGreater(done["duration"], 0.1)

    def test_deleting_a_voice_deletes_its_moods(self):
        clip = voice(4).astype(np.float32)
        info, _, _ = self.studio.clone("Prueba", "es", "Hola a todos", clip, True)
        other, _, _ = self.studio.clone("Otra", "es", "Hola a todos", clip, True)
        for name in (info["id"], other["id"]):
            self.speak("Hola.", voice=name, mood="happy")
        self.studio.delete(info["id"])
        self.assertFalse(list(self.studio.moods.glob(f"{info['id']}*")))
        self.assertTrue(list(self.studio.moods.glob(f"{other['id']}*")))
        self.studio.delete(other["id"])

    def test_bad_options(self):
        for options in ({"mood": "x"}, {"mood": None}, {"mood": ["happy"]}, {"strength": 2}, {"pauses": "none"}, {"breaths": "yes"}):
            with self.subTest(options), self.assertRaises(engine.UserError):
                self.studio.check("Hola", "lucia", "es", 1, **options)

    def test_every_language_can_make_moods(self):
        self.assertEqual(set(catalog.MOOD_TEXT), set(catalog.CODES))


if __name__ == "__main__":
    unittest.main()
