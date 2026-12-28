"""Splitting long text and lining word times up with it. No server or model needed.

    .venv\\Scripts\\python.exe tests\\test_text.py
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import numpy as np

import engine
import textwork


class Split(unittest.TestCase):
    def parts(self, text, language="es", **options):
        return [text[s.start : s.end] for s in textwork.split(text, language, **options)]

    def test_nothing_is_lost_or_repeated(self):
        text = "Uno, dos y tres. ¿Cuatro? ¡Cinco!\n\nSeis: siete; ocho — nueve... diez " * 30
        for room in (12, 40, 260):
            squeezed = "".join("".join(self.parts(text, room=room)).split())
            self.assertEqual(squeezed, "".join(text.split()))

    def test_parts_fit(self):
        for text in ("palabra " * 400, "a" * 900, "1234 5678, " * 90, "天气很好" * 100):
            for part in self.parts(text, room=100):
                self.assertLessEqual(textwork._cost(part), 100)

    def test_short_sentences_stay_together(self):
        self.assertEqual(self.parts("Hola. ¿Qué tal? Bien."), ["Hola. ¿Qué tal? Bien."])

    def test_abbreviations_and_decimals_do_not_end_a_sentence(self):
        text = "El Dr. Pérez pagó 1,250.50 pesos. Luego salió."
        self.assertEqual(self.parts(text, room=70)[0], "El Dr. Pérez pagó 1,250.50 pesos.")

    def test_paragraphs_pause_longer(self):
        first, second = textwork.split("Hola.\n\nAdiós.", "es")
        self.assertGreater(first.pause, second.pause)

    def test_nothing_to_say(self):
        self.assertEqual(textwork.split(" ... !!! \n —", "es"), [])


class Align(unittest.TestCase):
    def marks(self, text, language, words, final=True):
        segment = textwork.split(text, language)[0]
        marked = textwork.tokens(text, segment, language)
        words = [(w, i * 1.0, i + 1.0) for i, w in enumerate(words)]
        return {text[t.start : t.end]: (a, b) for t, a, b in textwork.align(marked, words, final, language)}

    def test_numbers_share_their_spoken_words(self):
        marks = self.marks("It costs $5 now.", "en", ["it", "costs", "five", "dollars", "now."])
        self.assertEqual(marks["$5"], (2.0, 4.0))
        self.assertEqual(marks["now."], (4.0, 5.0))

    def test_only_sure_words_before_the_end(self):
        marks = self.marks("It costs $5 now.", "en", ["it", "costs", "five"], final=False)
        self.assertEqual(list(marks), ["It", "costs"])

    def test_chinese_one_syllable_a_character(self):
        marks = self.marks("火车8点，票12块。", "zh", "huo3 che1 ba1 dian3, piao4 shi2 er4 kuai4.".split())
        self.assertEqual(marks["点"], (3.0, 4.0))
        self.assertEqual(marks["票"], (4.0, 5.0))
        self.assertEqual(marks["12"], (5.0, 7.0))

    def test_japanese_stays_inside_its_clause(self):
        marks = self.marks("朝です。夜だ。", "ja", ["あさ", "です 。", "よる", "だ 。"])
        self.assertAlmostEqual(marks["す"][1], 2.0)
        self.assertAlmostEqual(marks["夜"][0], 2.0)

    def test_utf16(self):
        self.assertIsNone(textwork.utf16_index("abc"))
        self.assertEqual(textwork.utf16_index("a😀b"), [0, 1, 3, 4])


class Skipping(unittest.TestCase):
    """Text in a script the language can't read is skipped, not the end of the request."""

    class Reader:
        _added = {}

        def infer_stream_with_words(self, text, speaker, language):
            def chunks():
                if not re.search("[a-z]", text):
                    raise ValueError("nothing to say in the text")
                yield np.ones(2400, dtype=np.float32), []

            return chunks()

    def speak(self, text):
        studio = engine.Engine()
        studio._tts, studio.state = self.Reader(), "ready"
        studio.builtin = [{"id": "lucia"}]
        events = list(studio.speak(*studio.check(text, "lucia", "es", 1, mood="plain")))
        self.assertFalse(studio.busy)
        return events

    def test_the_rest_is_spoken(self):
        done = self.speak("hola\n\nمرحبا بالعالم\n\nadiós")[-1]
        self.assertEqual(done["notices"], [engine.SKIPPED])
        self.assertGreater(done["duration"], 0.2)

    def test_all_of_it(self):
        with self.assertRaisesRegex(engine.UserError, "nothing to say"):
            self.speak("مرحبا بالعالم")


if __name__ == "__main__":
    unittest.main()
