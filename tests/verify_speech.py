"""Proves that the studio says the right words: every voice speaks a sentence in its own language, and a
local speech recogniser (Whisper base) writes down what it hears. Nothing leaves this computer.

    python tests\\verify_speech.py --out result.json
    ... --only lucia,wei,clone     some voices ("clone" is the cloning round trip)
    ... --shard 1/3                the first of three parts
    ... --moods                    instead, one voice of each language in every mood
    ... --selftest                 only check the scoring, without a server or a recogniser

First all the audio is made, then it is transcribed, so that the two never compete for the processor.
The clips are kept next to the JSON file, in <out>_clips, to listen to.
"""

import argparse
import json
import math
import os
import re
import sys
import time
import unicodedata
import wave
from pathlib import Path

os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
sys.dont_write_bytecode = True
from client import RATE, Api, ApiError  # noqa: E402

# The voices of one language share out its sentences. No digits or names: those have several right spellings.
SENTENCES = {
    "en": ["The old bridge was closed this morning because of the heavy rain.",
           "My sister bought fresh apples and warm bread at the market.",
           "We can meet after lunch and walk along the beach together."],
    "es": ["Mi hermana prepara café todas las mañanas antes de ir al trabajo.",
           "El tren llega tarde porque anoche cayó mucha nieve en las montañas.",
           "Los niños juegan en el parque mientras sus padres hablan tranquilamente."],
    "fr": ["Nous avons mangé une bonne soupe avant de partir à la montagne.",
           "Ma voisine cultive des tomates et des fleurs dans son petit jardin.",
           "Le musée est fermé ce matin, mais la bibliothèque reste ouverte."],
    "de": ["Meine Schwester kauft jeden Samstag frisches Brot und Käse auf dem Markt.",
           "Der Zug hat Verspätung, weil es gestern Abend stark geschneit hat.",
           "Die Kinder spielen im Garten, während wir zusammen das Abendessen kochen."],
    "it": ["Questa mattina ho comprato il pane fresco e una bottiglia di latte.",
           "Mia sorella lavora in una piccola scuola vicino alla stazione.",
           "Dopo cena facciamo sempre una passeggiata lungo il fiume con il cane."],
    "pt": ["A minha irmã gosta de tomar café com leite todas as manhãs.",
           "O mercado fica perto da praia e abre muito cedo no verão.",
           "As crianças brincam no jardim enquanto nós preparamos o jantar."],
    "ja": ["今日は天気がいいので、友達と一緒に公園を散歩しました。",
           "駅の近くに新しい本屋ができたので、明日行ってみます。",
           "母は毎朝早く起きて、家族のために朝ごはんを作ります。"],
    "ko": ["오늘은 날씨가 좋아서 친구와 함께 공원에서 천천히 산책했습니다.",
           "어머니는 매일 아침 일찍 일어나서 가족을 위해 아침을 준비합니다.",
           "역 근처에 새로운 서점이 생겨서 내일 한번 가 보려고 합니다."],
    "zh": ["今天天气很好，我和朋友一起去公园散步。",
           "我姐姐每天早上都喝一杯热茶，然后坐地铁去上班。",
           "这家书店离车站很近，晚上也有很多人来看书。"],
}
MOODS = ("happy", "excited", "tender", "calm", "sad", "angry", "surprised", "whisper")
CLONE_SENTENCE = "Tomorrow we will paint the kitchen and open all the windows."

# The highest error rate that passes: word errors, or character errors for ja, ko and zh.
# Whisper base mishears clear human speech too, so 0 would only measure the recogniser. The sentences
# have about 12 words (one wrong word = 0.08) or 18 to 27 characters (one wrong = 0.04 to 0.06).
#   en, es          the languages it knows best: 2 wrong words
#   fr, de, it, pt  silent endings, compounds and joined words cost it more: 3 wrong words
#   ko, zh          same-sounding syllables and characters: about 5 characters
#   ja              also writes the same word in kanji or in kana, and each such word costs 1 to 3 characters
# The limits still tell right from wrong: --selftest checks that a different sentence of the same
# language scores at least 0.15 above its limit.
LIMITS = {"en": 0.20, "es": 0.20, "fr": 0.25, "de": 0.25, "it": 0.25, "pt": 0.25,
          "ko": 0.25, "zh": 0.25, "ja": 0.35}
BY_CHARACTER = ("ja", "ko", "zh")

# Whisper writes Chinese in either script. These are the characters of our sentences that differ.
SIMPLIFIED = str.maketrans("氣園熱後鐵這書離車來個們時還說會點過",
                           "气园热后铁这书离车来个们时还说会点过")


def normalise(text, language):
    """Lower case, one width, no punctuation. Accents stay: a wrong one can be a wrong sound."""
    text = unicodedata.normalize("NFKC", text).casefold()
    if language == "zh":
        text = text.translate(SIMPLIFIED)
    text = "".join(c if unicodedata.category(c)[0] in "LMN" or c == "ー" else " " for c in text)
    return "".join(text.split()) if language in BY_CHARACTER else " ".join(text.split())


def distance(a, b):
    """Edit distance between two sequences."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1]


def error_rate(expected, heard, language):
    a, b = normalise(expected, language), normalise(heard, language)
    if language not in BY_CHARACTER:
        a, b = a.split(), b.split()
    return distance(a, b) / len(a)


def selftest():
    def near(value, wanted):
        assert abs(value - wanted) < 1e-9, (value, wanted)

    assert distance("kitten", "sitting") == 3 and distance("", "ab") == 2 and distance("ab", "") == 2
    near(error_rate("The old bridge.", "the OLD bridge", "en"), 0)
    near(error_rate("one two three four", "one too three", "en"), 0.5)
    near(error_rate("one", "one two three", "en"), 2)  # extra words count as well
    near(error_rate("one two", "", "en"), 1)
    near(error_rate("jusqu'au soir", "jusqu’au soir !", "fr"), 0)
    near(error_rate("Die Straße", "die strasse", "de"), 0)
    near(error_rate("¿Qué tal, niño?", "que tal nin\u0303o", "es"), 1 / 3)  # a lost accent is an error
    near(error_rate("今日は、天気。", "今日 は 天気", "ja"), 0)
    near(error_rate("コーヒー", "ｺｰﾋｰ", "ja"), 0)
    near(error_rate("今天天气很好。", "今天天氣很好", "zh"), 0)
    near(error_rate("今天天气很好", "今天天气好", "zh"), 1 / 6)
    near(error_rate("오늘은 좋아요.", "오늘 은 좋아요", "ko"), 0)
    for language, sentences in SENTENCES.items():
        for s in sentences:
            size = len(normalise(s, language)) if language in BY_CHARACTER else len(s.split())
            assert (17 <= size <= 28) if language in BY_CHARACTER else (8 <= size <= 14), (size, s)
            near(error_rate(s, s, language), 0)
            for other in sentences:
                if other != s:
                    rate = error_rate(s, other, language)
                    assert rate >= LIMITS[language] + 0.15, f"{language}: a wrong sentence scores only {rate:.2f}"
    print("Scoring: all checks passed")


def measure(pcm):
    """Level, clipping and pitch of 16-bit audio."""
    import numpy as np

    x = np.frombuffer(pcm, dtype="<i2").astype(np.float64)
    level = 20 * math.log10(max(np.sqrt(np.mean(x * x)), 1e-3) / 32768)
    clipped = float(np.mean(np.abs(x) >= 32767))
    size, pitches = 1200, []  # 50 ms
    for i in range(0, len(x) - size, size):
        frame = x[i:i + size] - x[i:i + size].mean()
        if np.sqrt(np.mean(frame * frame)) < 500:
            continue
        spectrum = np.fft.rfft(frame, 2 * size)
        same = np.fft.irfft(np.abs(spectrum) ** 2)[:size]
        lags = np.arange(RATE // 400, RATE // 60)
        scores = same[lags] / same[0] * size / (size - lags)
        if scores.max() > 0.6:
            # The first lag nearly as good as the best one: the best may be two periods long.
            pitches.append(RATE / lags[np.argmax(scores > 0.9 * scores.max())])
    return dict(rmsDb=round(level, 1), peak=int(np.abs(x).max()), clipped=round(clipped, 6),
                pitchHz=round(float(np.median(pitches))) if pitches else None)


def make(api, folder, name, voice, language, text, **options):
    """Speak one sentence and keep it as a WAV file."""
    clip = api.speak(text, voice, language, seed=1, **options)
    path = folder / f"{name}.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(clip.pcm)
    return clip, dict(wav=str(path), seconds=round(clip.seconds, 2), speed=round(clip.seconds / clip.wall, 2),
                      firstAudio=round(clip.first_audio, 3), notices=clip.done["notices"], **measure(clip.pcm))


def clone_round_trip(api, folder, voices, source):
    """Record a built-in voice, clone it, say another sentence with the clone, delete the clone."""
    language = source["language"]
    prompt = next(x["readingPrompt"] for x in voices["languages"] if x["code"] == language)
    recording, original = make(api, folder, "clone_recording", source["id"], language, prompt)
    try:
        t0 = time.perf_counter()
        status, answer = api.clone(recording.samples(), prompt, language, f"copy of {source['name']}")
        if status != 200:
            raise RuntimeError(f"Cloning failed: HTTP {status}: {answer.get('error')}")
        took = time.perf_counter() - t0
        _, row = make(api, folder, "clone", answer["voice"]["id"], language, CLONE_SENTENCE)
    finally:
        api.clean_up()
    row.update(cloneOf=source["id"], cloneSeconds=round(took, 2), cloneNotices=answer["notices"],
               sourcePitchHz=original["pitchHz"])
    return row


def for_whisper(path):
    """A WAV file as 16 kHz floats. Done here because faster_whisper's own reader fails with the PyAV on this PC."""
    import numpy as np

    with wave.open(str(path)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2") / 32768
        size = round(len(x) * 16000 / w.getframerate())
    spectrum = np.fft.rfft(x)[:size // 2 + 1]
    return (np.fft.irfft(spectrum, size) * size / len(x)).astype(np.float32)


def recognise(rows):
    from faster_whisper import WhisperModel

    model = WhisperModel("Systran/faster-whisper-base", device="cpu", compute_type="int8", cpu_threads=4,
                         local_files_only=True)
    for row in rows:
        if "wav" not in row:
            continue
        language, audio = row["language"], for_whisper(row["wav"])
        options = dict(beam_size=5, temperature=0, condition_on_previous_text=False, without_timestamps=True,
                       # Asks for simplified characters and punctuation; it holds no words of our sentences.
                       initial_prompt="以下是普通话的句子。" if language == "zh" else None)
        segments, found = model.transcribe(audio, **options)
        row["detected"], row["probability"] = found.language, round(found.language_probability, 3)
        if found.language != language:  # still worth knowing which words it hears
            segments, _ = model.transcribe(audio, language=language, **options)
        row["transcript"] = "".join(s.text for s in segments).strip()
        row["errorRate"] = round(error_rate(row["text"], row["transcript"], language), 3)


def judge(row):
    """Fill in the reasons to fail, and the remarks that do not fail but deserve a listen."""
    fail, look = [], []
    if "error" in row:
        fail.append(row["error"])
    else:
        if row["detected"] != row["language"]:
            fail.append(f"sounds like {row['detected']}")
        if row["errorRate"] > row["limit"]:
            fail.append(f"{row['measure']} {row['errorRate']:.2f} is over {row['limit']:.2f}")
        if row["clipped"] > 0.0001:
            look.append("clipped")
        if row["rmsDb"] < -35:
            look.append("quiet")
        a, b = row["pitchHz"], row.get("sourcePitchHz")
        if a and b and not 0.75 < a / b < 1.33:
            look.append(f"the clone's pitch is {a} Hz, the recording's {b} Hz")
    row.update(passed=not fail, reasons=fail, remarks=look)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://127.0.0.1:7869")
    parser.add_argument("--only", help="voice ids separated by commas; 'clone' is the cloning round trip")
    parser.add_argument("--shard", default="1/1", help="i/n: part i of n, counted from 1")
    parser.add_argument("--out", type=Path, default=Path("verify_speech.json"))
    parser.add_argument("--moods", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    selftest()
    if args.selftest:
        return 0

    api = Api(args.base)
    api.wait_ready()
    voices = api.voices()
    used, jobs = {}, []
    for v in voices["builtin"]:
        n = used[v["language"]] = used.get(v["language"], -1) + 1
        choices = SENTENCES[v["language"]]
        jobs.append(dict(voice=v["id"], language=v["language"], text=choices[n % len(choices)]))
    source = [v for v in voices["builtin"] if v["language"] == "en"][-1]
    jobs.append(dict(voice="clone", language="en", text=CLONE_SENTENCE))
    if args.moods:
        first = {v["language"]: v["id"] for v in reversed(voices["builtin"])}
        jobs = [dict(voice=voice, language=code, text=SENTENCES[code][0], mood=mood)
                for code, voice in first.items() for mood in MOODS]
    if args.only:
        wanted = args.only.split(",")
        if unknown := set(wanted) - {j["voice"] for j in jobs}:
            parser.error(f"unknown voice: {', '.join(sorted(unknown))}")
        jobs = [j for j in jobs if j["voice"] in wanted]
    i, n = map(int, args.shard.split("/"))
    if not 1 <= i <= n:
        parser.error("--shard is i/n with i from 1 to n")
    jobs = jobs[i - 1::n]

    folder = args.out.with_name(args.out.stem + "_clips").resolve()
    folder.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    for job in jobs:
        job["measure"] = "CER" if job["language"] in BY_CHARACTER else "WER"
        job["limit"] = LIMITS[job["language"]]
        try:
            if job["voice"] == "clone":
                job.update(clone_round_trip(api, folder, voices, source))
            else:
                name = "_".join(filter(None, (job["voice"], job.get("mood"))))
                mood = {"mood": job["mood"]} if "mood" in job else {}
                job.update(make(api, folder, name, job["voice"], job["language"], job["text"], **mood)[1])
        except (ApiError, RuntimeError, OSError) as e:
            job["error"] = str(e)
    t1 = time.perf_counter()
    print(f"{len(jobs)} clips made in {t1 - t0:.0f} s, now listening to them")
    recognise(jobs)
    t2 = time.perf_counter()

    print(f"\n{'voice':<9}{'lang':<5}{'heard as':<10}{'errors':<17}{'level':>9}{'clipped':>9}{'pitch':>8}"
          f"{'length':>8}{'speed':>7}  result  transcript")
    for r in jobs:
        judge(r)
        if "error" in r:
            print(f"{r['voice']:<9}{r['language']:<5}no audio: {r['error']}")
            continue
        errors = f"{r['measure']} {r['errorRate']:.2f} (<={r['limit']:.2f})"
        print(f"{r['voice']:<9}{r['language']:<5}{r['detected']} {r['probability']:<7.2f}{errors:<17}{r.get('mood', ''):<10}"
              f"{r['rmsDb']:>6.1f} dB{r['clipped']:>9.3%}{str(r['pitchHz'] or '-'):>5} Hz{r['seconds']:>6.1f} s"
              f"{r['speed']:>6.1f}x  {'ok    ' if r['passed'] else 'FAIL  '}  {r['transcript']}")
    failed = [r for r in jobs if not r["passed"]]
    noted = [r for r in jobs if r["remarks"]]
    print(f"\n{len(jobs) - len(failed)} of {len(jobs)} passed. "
          f"Making the audio took {t1 - t0:.0f} s, listening {t2 - t1:.0f} s.")
    if failed:
        print("For a person to listen to (the recogniser may be the one that is wrong):")
        for r in failed:
            print(f"  {r['voice']}: {'; '.join(r['reasons'])}\n    said  {r['text']}\n    heard {r.get('transcript', '-')}"
                  f"\n    file  {r.get('wav', '-')}")
    for r in noted:
        print(f"  Remark on {r['voice']}: {'; '.join(r['remarks'])}")
    args.out.write_text(json.dumps(dict(
        base=args.base, recogniser="Systran/faster-whisper-base int8", passed=len(jobs) - len(failed),
        total=len(jobs), failed=[r["voice"] for r in failed], limits=LIMITS, results=jobs,
    ), ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Details: {args.out.resolve()}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
