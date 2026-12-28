"""Text handling around the engine: [tags], splitting long text, and lining the engine's words up with it.

The engine speaks at most 30 seconds a call, so long text is cut at sentence ends. It reports word
times in the form it reads (numbers written out, Chinese as pinyin, Japanese as kana), so those
times are mapped back onto the text as it was typed.
"""

import re
import unicodedata
from difflib import SequenceMatcher
from typing import NamedTuple

from expression import PAUSES

# Characters per call that stay comfortably under 30 seconds of speech.
_ROOM = {"ja": 90, "zh": 80, "ko": 120}
_ROOM_DEFAULT = 260
_DIGIT_COST = 5  # "7" is read as a whole word

_CJK = r"\u3040-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f"
_SENTENCE_END = re.compile(r"[.!?…]+[\"'”’»)\]]*(?=\s)|[。！？]+[」』”’）]*|\n+")
_SOFT_BREAK = re.compile(r"[,;:](?=\s)|[，、；：]|\s[–—-](?=\s)")
_CLAUSE_END = re.compile(r"[,.;:!?…，。；：！？、]\s*$")
_HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff々〇]\Z")
_ABBREVIATION = re.compile(
    r"(?:^|[\s(])(?:\w|Mr|Mrs|Ms|Dr|Dra|Sr|Sra|Srta|Prof|Ing|Lic|St|No|Núm|núm|Art|art|vs|etc|Nr|bzw|"
    r"Mme|Mlle|Sig|Dott|Av|pág|p\.\s?ej|e\.g|i\.e|z\.\s?B)\.$"
)


class Segment(NamedTuple):
    start: int
    end: int
    pause: float  # seconds of silence after it
    mood: str = "natural"
    say: str = ""  # what to say instead of the text, for a laugh


class Sound(NamedTuple):
    kind: str  # pause, sigh or breath
    seconds: float


class Token(NamedTuple):
    start: int
    end: int
    key: str  # what it is compared by
    weight: float  # how long it probably takes to say
    stop: bool = False  # whether a comma, full stop or the like follows it


def clean(text):
    """The text with control characters as spaces, so no offset moves."""
    return "".join(
        c if c == "\n" or unicodedata.category(c) not in ("Cc", "Cs") else " " for c in text
    )


def speakable(text):
    return any(c.isalnum() for c in text)


def _cost(text):
    return len(text) + _DIGIT_COST * sum(c.isdigit() for c in text)


def _sentences(text):
    """(start, end, ends a paragraph) of each sentence."""
    start = 0
    for match in _SENTENCE_END.finditer(text):
        newline = match.group().startswith("\n")
        if match.group() == "." and _ABBREVIATION.search(text[max(0, match.end() - 12) : match.end()]):
            continue
        yield start, match.end(), newline
        start = match.end()
    if start < len(text):
        yield start, len(text), False


def _halves(text, start, end, room):
    """Cut an over-long sentence at a comma, else at a space, else anywhere."""
    while _cost(text[start:end]) > room:
        reach = start
        spent = 0
        while reach < end and spent <= room:
            spent += _cost(text[reach])
            reach += 1
        reach = max(reach - 1, start + 1)
        window = text[start:reach]
        breaks = [m.end() for m in _SOFT_BREAK.finditer(window)]
        cut = next((b for b in reversed(breaks) if b > len(window) * 0.35), None)
        if cut is None:
            space = window.rfind(" ")
            cut = space + 1 if space > len(window) * 0.35 else len(window)
        yield start, start + cut
        start += cut
    if start < end:
        yield start, end


# [Tags] in the text, in English and Spanish. An unknown one is read aloud like any other text.
_TAG = re.compile(r"\[([^\[\]\n]{1,30})\]")
_MOODS = {
    "natural": "natural normal neutral neutro",
    "happy": "happy cheerful joyful feliz alegre contento contenta",
    "excited": "excited emocionado emocionada entusiasmado entusiasmada",
    "tender": "tender warm loving tierno tierna carinoso carinosa dulce",
    "calm": "calm relaxed calmado calmada tranquilo tranquila sereno serena",
    "sad": "sad triste",
    "angry": "angry enojado enojada enfadado enfadada molesto molesta",
    "surprised": "surprised sorprendido sorprendida",
    "whisper": "whisper whispers whispering susurro susurra susurrando",
}
_MOOD_WORDS = {word: mood for mood, words in _MOODS.items() for word in words.split()}
_SOUNDS = {"sigh": "sigh sighs suspiro suspira", "breath": "breath breathes inhales respiro respira"}
_SOUND_WORDS = {word: kind for kind, words in _SOUNDS.items() for word in words.split()}
_LAUGHS = set("laugh laughs laughing risa risas rie riendo".split())
_PAUSE = re.compile(r"(short |long )?(?:pause|pausa)(?: (corta|larga))?(?: (\d{1,2}(?:[.,]\d{1,2})?) ?s?)?\Z")
_LAUGH = {"es": "¡Ja, ja, ja!", "it": "Ah ah ah!", "ja": "あはは！", "ko": "하하하!", "zh": "哈哈哈！"}
_LAUGHING = {"natural": "happy", "plain": "happy", "calm": "happy", "sad": "tender"}
MAX_PAUSE = 10.0


def tag(words):
    """What a [tag] asks for: ("mood", name), ("laugh", ""), a Sound, or None if it isn't one of ours.
    A closing tag, such as [/happy], is ("mood", "")."""
    words = unicodedata.normalize("NFD", " ".join(words.split()).casefold())
    words = "".join(c for c in words if not unicodedata.combining(c)).rstrip(".")
    if words in _MOOD_WORDS:
        return "mood", _MOOD_WORDS[words]
    if words[:1] == "/" and words[1:].strip() in _MOOD_WORDS:
        return "mood", ""
    if words in _LAUGHS:
        return "laugh", ""
    if words in _SOUND_WORDS:
        return Sound(_SOUND_WORDS[words], 0.75 if _SOUND_WORDS[words] == "sigh" else 0.38)
    if found := _PAUSE.match(words):
        if found[3]:
            return Sound("pause", min(float(found[3].replace(",", ".")), MAX_PAUSE))
        short, long = found[1] == "short " or found[2] == "corta", found[1] == "long " or found[2] == "larga"
        return Sound("pause", 0.5 if short else 1.6 if long else 1.0)
    return None


def plan(text, language, mood="natural"):
    """The whole performance in order: Segments to speak and Sounds between them."""
    parts, at, now = [], 0, mood

    def speak_until(end):
        for segment in split(text[at:end], language):
            parts.append(segment._replace(start=segment.start + at, end=segment.end + at, mood=now))

    for found in _TAG.finditer(text):
        asked = tag(found[1])
        if asked is None:
            continue
        speak_until(found.start())
        at = found.end()
        if isinstance(asked, Sound):
            if parts and isinstance(parts[-1], Segment):  # it takes the place of the usual pause
                parts[-1] = parts[-1]._replace(pause=0.0 if asked.kind == "pause" else 0.15)
            parts.append(asked)
        elif asked[0] == "mood":
            now = asked[1] or mood
        else:
            laugh = _LAUGH.get(language, "Ha ha ha!")
            parts.append(Segment(found.start(), found.end(), 0.3, _LAUGHING.get(now, now), laugh))
    speak_until(len(text))
    return parts if any(isinstance(part, Segment) for part in parts) else []


def mood_tags(text):
    """Where the mood tags are, each with the space that would be left over without it."""
    found = []
    for mark in _TAG.finditer(text):
        asked = tag(mark[1])
        if asked and asked[0] == "mood":
            start, end = mark.span()
            if text[end : end + 1] == " " and (start == 0 or text[start - 1].isspace()):
                end += 1
            found.append((start, end))
    return found


def stops(text, segment):
    """The punctuation marks that ask for a pause, in order."""
    if segment.say:
        return []
    marks = []
    for word in text[segment.start : segment.end].split():
        for found in re.finditer(r"\.{2,}|[…—–;:,.!?，、；：。！？](?=[\"'”’»)\]」』）]*$)|[，、；：。！？]", word):
            mark = "…" if found[0].startswith("..") else found[0].translate(_PLAIN)
            if mark == "." and _ABBREVIATION.search(word):
                continue
            marks.append(mark)
    return marks


_PLAIN = str.maketrans("，、；：。！？–", ",,;:.!?—")


def _pause(kind, spoken):
    """How long to wait after a segment, by how it ends."""
    if kind == "paragraph":
        return PAUSES["\n"]
    last = re.sub(r"[\"'”’»)\]」』）\s]+$", "", spoken)
    last = "…" if last.endswith("..") else last[-1:].translate(_PLAIN)
    return PAUSES.get(last, PAUSES[","])


def split(text, language, room=None):
    """The text as Segments, each short enough for one engine call."""
    room = room or _ROOM.get(language, _ROOM_DEFAULT)
    pieces = []
    for start, end, newline in _sentences(text):
        parts = list(_halves(text, start, end, room))
        for i, (a, b) in enumerate(parts):
            last = i == len(parts) - 1
            pieces.append([a, b, "paragraph" if last and newline else "sentence" if last else "phrase"])
    merged = []
    for a, b, kind in pieces:
        before = merged[-1] if merged else None
        if before and before[2] != "paragraph" and _cost(text[before[0] : b]) <= room:
            before[1], before[2] = b, kind
        else:
            merged.append([a, b, kind])
    segments = []
    for a, b, kind in merged:
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if speakable(text[a:b]):
            segments.append(Segment(a, b, _pause(kind, text[a:b])))
        elif segments and kind == "paragraph":
            segments[-1] = segments[-1]._replace(pause=_pause(kind, ""))
    return segments


def tokens(text, segment, language):
    """What gets highlighted: words, or single characters in Chinese and Japanese."""
    pattern = rf"[{_CJK}]|[^\s{_CJK}]+" if language in ("zh", "ja") else r"\S+"
    found = []
    for match in re.finditer(pattern, text[segment.start : segment.end]):
        start, end = segment.start + match.start(), segment.start + match.end()
        key = _key(match.group())
        if key:
            stop = bool(_CLAUSE_END.search(match.group()))
            found.append(Token(start, end, key, _weight(key, language), stop))
        elif found and _CLAUSE_END.search(match.group()):
            found[-1] = found[-1]._replace(stop=True)
    return found


def _weight(key, language):
    digits = sum(c.isdigit() for c in key)
    if language in ("zh", "ja"):  # in syllables: a kanji is read as about two
        if digits:
            return len(key) - digits + 2.5 * digits
        return 1.8 if language == "ja" and _HAN.match(key) else 1.0 * len(key)
    return len(key) + _DIGIT_COST * digits


def _key(word):
    return "".join(c for c in unicodedata.normalize("NFKC", word).casefold() if c.isalnum())


def align(marked, words, final, language="en"):
    """Times for the tokens: [(token, start, end)], from the engine's words [(text, start, end)].

    Words that read the same are matched; what lies between two matches (a number, a date) shares
    the time between them. Before the end of a segment (final=False) only the sure part is given.
    """
    if not marked or not words:
        return []
    if language in ("zh", "ja"):
        return _align_by_clause(marked, words, final, language)
    keys = [_key(text) for text, _, _ in words]
    matcher = SequenceMatcher(None, [t.key for t in marked], keys, autojunk=False)
    blocks = [tuple(block) for block in matcher.get_matching_blocks() if block.size]
    timed = []
    i = j = 0
    for a, b, size in [*blocks, (len(marked), len(words), 0)]:
        tail = size == 0
        if tail and not final:
            break
        timed += _share(marked[i:a], words[j:b], timed[-1][2] if timed else words[0][1])
        timed += [(marked[a + k], words[b + k][1], words[b + k][2]) for k in range(size)]
        i, j = a + size, b + size
    return timed


def _align_by_clause(marked, words, final, language):
    """Chinese and Japanese: pinyin and kana can't be matched with the characters, but the engine
    keeps the punctuation, so the clauses are matched and the characters shared out inside them."""
    written = _clauses(marked, lambda token: token.stop)
    spoken = _clauses(words, lambda word: _CLAUSE_END.search(word[0]))
    if not final:
        if not _CLAUSE_END.search(words[-1][0]):
            spoken.pop()
    elif len(written) != len(spoken):
        written, spoken = [marked], [words]
    timed = []
    for tokens_, said in zip(written, spoken):
        if language == "zh":
            timed += _by_syllable(tokens_, said)
        else:
            timed += _spread(tokens_, said)
    return timed


def _clauses(items, ends):
    clauses, clause = [], []
    for item in items:
        clause.append(item)
        if ends(item):
            clauses.append(clause)
            clause = []
    return [*clauses, clause] if clause else clauses


def _by_syllable(marked, words):
    """One syllable for each Chinese character; the rest are for the numbers and foreign words."""
    fixed = sum(1 for token in marked if _HAN.match(token.key))
    flexible = sum(token.weight for token in marked if not _HAN.match(token.key))
    spare = len(words) - fixed
    if spare < 0 or (flexible == 0) != (spare == 0):
        return _spread(marked, words)
    times = [start for _, start, _ in words] + [words[-1][2]]

    def at(position):
        whole = min(int(position + 1e-6), len(words) - 1)
        return times[whole] + (times[whole + 1] - times[whole]) * max(0.0, position - whole)

    shared, spent = [], 0.0
    for token in marked:
        size = 1.0 if _HAN.match(token.key) else token.weight * spare / flexible
        shared.append((token, at(spent), at(spent + size)))
        spent += size
    return shared


def _share(between, words, now):
    """Spread some words' time over the tokens they were read from."""
    if not between:
        return []
    if not words:
        return [(token, now, now) for token in between]
    if len(between) == len(words):
        return [(token, start, end) for token, (_, start, end) in zip(between, words)]
    return _spread(between, words)


def _spread(marked, words):
    """Share the words' whole time out by how long each token probably takes to say."""
    start, end = words[0][1], words[-1][2]
    total = sum(token.weight for token in marked)
    shared, spent = [], 0.0
    for token in marked:
        a = start + (end - start) * spent / total
        spent += token.weight
        shared.append((token, a, start + (end - start) * spent / total))
    return shared


def utf16_index(text):
    """Python offset -> UTF-16 offset, which JavaScript uses. None when they are the same."""
    if all(ord(c) < 0x10000 for c in text):
        return None
    index, at = [], 0
    for c in text:
        index.append(at)
        at += 2 if ord(c) >= 0x10000 else 1
    index.append(at)
    return index
