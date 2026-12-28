"""Moods, natural pauses and breaths around the engine, with numpy alone.

The engine copies the way of speaking of the clip a voice was made from. So a mood is a clip: the
voice says one sentence, `shape` changes its melody, pace and brightness, and the engine makes a
voice from the result, once. After that a mood costs nothing. `Pacing` then gives each punctuation
mark in the finished speech the pause a person would make, and now and then a breath.
"""

import numpy as np

RATE = 24_000
VERSION = 1  # of the clips: raise it when shape() or MOODS change, and the saved ones are made again


# Moods: semitones up, times the movement of the melody, times the pace, decibels brighter, and how
# long its pauses are. "plain" is the voice's own clip.
class Mood:
    def __init__(self, shift=0.0, span=1.0, pace=1.0, bright=0.0, pause=1.0, whisper=False):
        self.shift, self.span, self.pace, self.bright = shift, span, pace, bright
        self.pause, self.whisper = pause, whisper


MOODS = {
    "natural": Mood(0.4, 1.35, 0.98, 1),
    "happy": Mood(2.5, 1.6, 1.08, 3, pause=0.9),
    "excited": Mood(4.0, 1.9, 1.16, 4, pause=0.8),
    "tender": Mood(0.8, 1.2, 0.88, -4, pause=1.15),
    "calm": Mood(-1.0, 0.9, 0.88, -3, pause=1.25),
    "sad": Mood(-1.8, 0.6, 0.84, -5, pause=1.35),
    "angry": Mood(1.2, 1.5, 1.12, 6, pause=0.85),
    "surprised": Mood(3.0, 2.0, 1.0, 2),
    "whisper": Mood(pace=0.94, pause=1.1, whisper=True),
    "plain": Mood(),
}
STRENGTHS = {"soft": 0.6, "normal": 1.0, "strong": 1.35}
LEVEL = 0.085  # loudness of every clip, so that no mood is louder than another


def shape(clip, mood, strength="normal"):
    """The clip spoken in another mood."""
    much = STRENGTHS[strength]
    scaled = [1 + (value - 1) * much for value in (mood.span, mood.pace)]
    clip = _brighten(_reshape(clip, mood.shift * much, *scaled), mood.bright * much)
    if mood.whisper:
        clip = _whisper(clip)
    top = np.abs(clip).max()
    if top:
        clip = clip * LEVEL / np.sqrt(np.mean(clip[np.abs(clip) > 0.01 * top] ** 2))
    return np.clip(clip, -0.98, 0.98).astype(np.float32)


# The melody: pitch, and speech put together again one pitch period at a time (TD-PSOLA)

_HOP = 0.01


def pitch(clip, low=65, high=450):
    """Hertz every 10 ms, and 0 where there is no voice."""
    fewer = 3
    x = clip[: len(clip) // fewer * fewer].reshape(-1, fewer).mean(axis=1)
    rate = RATE / fewer
    window, hop = int(0.045 * rate), int(_HOP * rate)
    shortest, longest = int(rate / high), int(rate / low)
    quiet = 0.12 * (np.sqrt(np.mean(x**2)) + 1e-9)
    found = []
    for at in range(0, len(x) - window - longest, hop):
        frame = x[at : at + window] - x[at : at + window].mean()
        if np.sqrt(np.mean(frame**2)) < quiet:
            found.append(0.0)
            continue
        ahead = x[at : at + window + longest]
        ahead = ahead - ahead.mean()
        energy = np.concatenate([[0], np.cumsum(ahead**2)])
        energy = energy[window : window + longest + 1] - energy[: longest + 1]
        alike = np.correlate(ahead, frame, "valid")[: longest + 1]
        alike /= np.sqrt(energy * np.sum(frame**2)) + 1e-9
        lag = shortest + int(np.argmax(alike[shortest:longest]))
        best = alike[lag]
        for part in (2, 3):  # a half or a third of the lag that fits almost as well is the true one
            near = max(shortest, lag // part - 1)
            if lag // part >= shortest and alike[near : near + 3].max() > 0.92 * best:
                lag = near + int(np.argmax(alike[near : near + 3]))
                break
        found.append(rate / lag if best > 0.55 else 0.0)
    found = np.array(found)
    if np.any(found):
        middle = np.median(found[found > 0])
        found[(found > 2.2 * middle) | (found < 0.42 * middle)] = 0
    return found


def _periods(clip, hertz):
    """(sample, period) one pitch period apart where there is voice, 8 ms apart and 0 elsewhere."""
    clip = clip if clip.max() >= -clip.min() else -clip
    places, periods, at, voiced = [], [], 0, False
    while at < len(clip):
        now = hertz[min(int(at / RATE / _HOP), len(hertz) - 1)]
        if not now:
            places.append(at)
            periods.append(0)
            voiced, at = False, at + int(0.008 * RATE)
            continue
        period = int(RATE / now)
        first, last = at, at + period
        if voiced and at - places[-1] < 2 * period:
            first, last = places[-1] + int(0.75 * period), places[-1] + int(1.3 * period)
        if first >= len(clip):
            break
        peak = first + int(np.argmax(clip[first:last]))
        places.append(peak)
        periods.append(period)
        voiced, at = True, peak + int(0.75 * period)
    return np.array(places), np.array(periods)


def _reshape(clip, shift, span, pace):
    hertz = pitch(clip)
    if not np.any(hertz) or (shift, span, pace) == (0, 1, 1):
        return clip
    middle = np.median(hertz[hertz > 0])
    places, periods = _periods(clip, hertz)
    length = int(len(clip) / pace)
    out, weight = np.zeros(length + RATE), np.zeros(length + RATE)
    at = float(places[0])
    while at < length:
        k = min(int(np.searchsorted(places, at * pace)), len(places) - 1)
        if k and abs(places[k - 1] - at * pace) < abs(places[k] - at * pace):
            k -= 1
        half = int(periods[k]) or int(0.008 * RATE)
        first, last = max(places[k] - half, 0), min(places[k] + half, len(clip))
        curve = np.hanning(2 * half + 1)[first - places[k] + half : last - places[k] + half]
        to = int(at) - (places[k] - first)
        if to >= 0:
            out[to : to + len(curve)] += clip[first:last] * curve
            weight[to : to + len(curve)] += curve
        if periods[k]:
            height = 12 * np.log2(RATE / half / middle) * span + shift
            at += RATE / (middle * 2 ** (height / 12))
        else:
            at += half
    return out[:length] / np.maximum(weight[:length], 0.35)


def _brighten(clip, decibels):
    """A gentle slope around 1 kHz: up sounds tense or joyful, down sounds soft or tired."""
    if not decibels:
        return clip
    hertz = np.fft.rfftfreq(len(clip), 1 / RATE)
    slope = np.clip(np.log2(np.maximum(hertz, 125) / 1000), -3, 3) / 3
    return np.fft.irfft(np.fft.rfft(clip) * 10 ** (decibels * slope / 20), len(clip))


def _whisper(clip, order=26):
    """The same words with air instead of voice: the shape of the mouth, by linear prediction, on noise."""
    noise = np.random.default_rng(0)
    size, hop, points = 720, 180, 2048
    window = np.hanning(size)
    out, weight = np.zeros(len(clip) + size), np.zeros(len(clip) + size)
    sharp = np.append(clip[0], clip[1:] - 0.95 * clip[:-1])
    distance = np.abs(np.subtract.outer(np.arange(order), np.arange(order)))
    for at in range(0, len(clip) - size, hop):
        frame = sharp[at : at + size] * window
        alike = np.correlate(frame, frame, "full")[size - 1 : size + order]
        if alike[0] < 1e-7:
            continue
        mouth = np.linalg.solve(alike[distance] + np.eye(order) * alike[0] * 1e-3, alike[1:])
        air = np.sqrt(max(alike[0] - mouth @ alike[1:], 0) / np.sum(window**2))
        sound = np.fft.rfft(noise.standard_normal(size) * air, points)
        sound = np.fft.irfft(sound / np.fft.rfft(np.concatenate([[1], -mouth]), points), points)
        out[at : at + size] += sound[:size] * window
        weight[at : at + size] += window**2
    out = out[: len(clip)] / np.maximum(weight[: len(clip)], 0.3)
    thin = np.clip(np.fft.rfftfreq(len(out), 1 / RATE) / 500, 0.05, 1)
    return np.fft.irfft(np.fft.rfft(out) * thin, len(out))


# Air: breaths in, and sighs out

_AIR = {  # where the mouth lets air sound: hertz, width, how strong
    "breath": ((900, 350, 1.0), (1800, 500, 0.8), (3100, 800, 0.55), (5200, 1500, 0.3)),
    "sigh": ((600, 300, 1.0), (1400, 450, 0.6), (2700, 800, 0.3)),
}


def air(kind, seconds, loud, random):
    size = int(seconds * RATE)
    hertz = np.fft.rfftfreq(size, 1 / RATE)
    mouth = sum(much * np.exp(-(((hertz - at) / width) ** 2)) for at, width, much in _AIR[kind])
    sound = np.fft.irfft(np.fft.rfft(random.standard_normal(size)) * mouth * np.clip(hertz / 300, 0, 1), size)
    time = np.linspace(0, 1, size)
    if kind == "breath":
        swell = time**1.3 * np.clip((1 - time) / 0.12, 0, 1)
    else:
        swell = np.clip(time / 0.08, 0, 1) * (1 - time) ** 1.5
    sound *= swell * (1 + 0.12 * np.interp(time, np.linspace(0, 1, 9), random.standard_normal(9)))
    return sound * loud / (np.sqrt(np.mean(sound**2)) + 1e-9)


# Pauses

# Seconds after each mark, from studies of how people read aloud.
PAUSES = {",": 0.2, "—": 0.3, ":": 0.38, ";": 0.42, "!": 0.6, ".": 0.64, "…": 0.65, "?": 0.68, "\n": 1.1}
_SAME = str.maketrans("，、；：。！？", ",,;:.!?")
_ENDS = ".!?"
BREATH, SIGH = 0.05, 0.10  # loudness against the voice: about 26 and 20 dB below it
_FADE = 240


class Pacing:
    """The speech of one engine call as it arrives, with its pauses made natural.

    The engine says when each word starts and ends. After a word that carries a punctuation mark,
    sound is held back until the next word is known, and the silence between them is filled up to
    the length wanted. Speech itself is never cut or stretched.
    """

    def __init__(self, stops, pause, breaths, random, voice=0.0):
        self.stops = list(stops)  # the marks as the person wrote them: the engine reads "..." as ","
        self.pause, self.breaths, self.random = pause, breaths, random
        self.loud = voice  # the voice's own loudness, from the calls before
        self._held = np.zeros(0)
        self._from = 0  # samples of the engine's audio already given
        self._added = 0  # samples of silence put in
        self._last = None
        self._spoken_from = 0.0

    def feed(self, chunk, words):
        """(audio, words) that are ready, the words' times moved by the pauses before them."""
        self._held = np.concatenate([self._held, chunk])
        ready, moved = [], []
        for text, start, end in words:
            if self._last and (mark := self._mark(self._last[0])):
                ready += self._gap(mark, self._last[1], start)
            shift = self._added / RATE
            moved.append((text, start + shift, end + shift))
            self._last = (text, end)
        # The news of a word may come just after its sound, except at the start, where no word has ended.
        sure = self._from + len(self._held)
        sure = sure if sure < 0.1 * RATE else sure - int(0.08 * RATE)
        if self._last and self._last[0].rstrip()[-1:].translate(_SAME) in PAUSES:
            sure = min(sure, int(self._last[1] * RATE))
        ready.append(self._give(sure))
        return np.concatenate(ready), moved

    def finish(self, pause):
        """The rest, without the engine's silence at the end, and the pause wanted after it."""
        end = self._from + len(self._held)
        if self._last:
            end = min(end, int((self._last[1] + 0.15) * RATE))
        rest = self._give(end)
        fade = min(480, len(rest))
        rest[len(rest) - fade :] *= np.linspace(1, 0, fade)
        return np.concatenate([rest, self._silence(pause)]) if pause else rest

    def _give(self, until):
        """The held audio up to a sample of the engine's."""
        count = max(0, min(until - self._from, len(self._held)))
        given, self._held = self._held[:count].copy(), self._held[count:]
        self._from += count
        if count:
            now = np.sqrt(np.mean(given**2))
            if now > 0.01:
                self.loud = 0.8 * self.loud + 0.2 * now if self.loud else now
        return given

    def _mark(self, word):
        said = word.rstrip()[-1:].translate(_SAME)
        if said not in PAUSES:
            return None
        for k, written in enumerate(self.stops[:4]):
            if written == "…" or (written in _ENDS) == (said in _ENDS):
                del self.stops[: k + 1]
                return written
        return said

    def _gap(self, mark, end, start):
        wanted = PAUSES[mark] * self.pause * self.random.uniform(0.85, 1.2)
        missing = wanted - max(start - end, 0)
        if missing < 0.03:
            return []
        # the quietest place between the two words
        first = max(int((end - 0.04) * RATE) - self._from, 0)
        last = min(int((start + 0.04) * RATE) - self._from, len(self._held))
        size = 120
        levels = [np.abs(self._held[k : k + size]).mean() for k in range(first, last - size, size)]
        if not levels or min(levels) > 0.25 * (self.loud or 1):
            return []  # the words run together: a pause here would cut one
        before = self._give(self._from + first + size * int(np.argmin(levels)) + size // 2)
        fade = min(_FADE, len(before))
        before[len(before) - fade :] *= np.linspace(1, 0, fade)
        fade = min(_FADE, len(self._held))
        self._held[:fade] *= np.linspace(0, 1, fade)
        silence = self._silence(missing, since=end)
        self._added += len(silence)
        return [before, silence]

    def _silence(self, seconds, since=None):
        silence = self.random.standard_normal(int(seconds * RATE)) * 1e-4
        end = self._last[1] if self._last and since is None else since or 0
        if self.breaths and seconds > 0.33 and end - self._spoken_from > 2.2:
            breath = air("breath", min(0.42, seconds * 0.62), self.loud * BREATH, self.random)
            at = max(len(silence) - len(breath) - int(0.05 * RATE), 0)
            silence[at : at + len(breath)] += breath[: len(silence) - at]
            self._spoken_from = end
        return silence
