"""Transcript cleanup: remove fillers, stutters and clear self-corrections without changing meaning.

Plan / spec rules: keep names, quantities, negation, language and intent; keep the raw transcript so the user can
restore it; never decide anything destructive from it. Two layers:

1. ``clean()``: deterministic rules (always available, no network):
   * fillers: um, uh, er, erm, hmm, ... (standalone only; meaningful words such as "like" are left alone)
   * stutters: "I I want" -> "I want"; partial words "w- want" -> "want"
   * self-corrections of the SAME kind of value, joined by a correction cue:
     "Tuesday, no, Wednesday" -> "Wednesday"; "5000, sorry, 12000" -> "12000"; "5 baje, nahi nahi, 6 baje" -> "6 baje";
     "Ravi, I mean Priya" -> "Priya". Kinds: weekday, month, number (with an optional unit word), clock time, name.
   A cue with nothing of the same kind on both sides is left alone, so "No, do not send it" keeps its "No".
2. ``check_preserved(raw, cleaned, corrected_away)``: the invariant check any other cleanup (e.g. a model
   rewrite) must pass: every number, negation and capitalised name in the raw text is still there, except values
   that a self-correction replaced, and nothing new of those kinds was added.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

FILLERS = {"um", "umm", "ummm", "uh", "uhh", "uhm", "er", "err", "erm", "hmm", "hmmm", "mm", "mmm", "ah", "ahh", "eh"}
NEGATIONS = {"not", "no", "never", "don't", "dont", "doesn't", "doesnt", "didn't", "didnt", "won't", "wont", "can't",
             "cant", "cannot", "isn't", "isnt", "aren't", "arent", "wasn't", "wasnt", "shouldn't", "shouldnt",
             "nahi", "nahin", "mat", "na"}
WEEKDAYS = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
            "somvar", "mangalvar", "budhvar", "guruvar", "shukravar", "shanivar", "ravivar"}
MONTHS = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"}
NUMBER_WORDS = {"zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
                "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty", "thirty",
                "forty", "fifty", "sixty", "seventy", "eighty", "ninety", "hundred", "thousand", "lakh", "lakhs", "crore"}
# Words that may follow a number and belong to it ("5 baje", "12000 rupees", "3 pm").
UNIT_WORDS = {"baje", "pm", "am", "rupees", "rs", "dollars", "percent", "kg", "km", "hours", "minutes", "days", "o'clock"}
# Correction cues between the wrong and the right value. Order matters: longest first.
CUES = ["no wait", "i mean", "sorry", "actually", "or rather", "make that", "rather", "wait", "no no", "nahi nahi",
        "nahin nahin", "matlab", "no", "nahi", "nahin"]
STOP_CAPS = {"I", "I'm", "I'll", "I've", "I'd", "OK", "Okay", "Raven"}

_NUM = r"(?:\d[\d,]*(?:\.\d+)?)"


@dataclass
class Cleaned:
    raw: str
    text: str
    changes: list[str] = field(default_factory=list)
    corrected_away: list[str] = field(default_factory=list)  # values replaced by a self-correction
    method: str = "rules"
    problems: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return self.text != self.raw


def _norm_space(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s+([,.!?;:])", r"\1", s)
    s = re.sub(r"([,;:])(?:\s*[,;:])+", r"\1", s)  # ", ," -> ","
    s = re.sub(r"^[,;:\s]+", "", s)
    return s


def _kind(phrase: str) -> str | None:
    """Classify a short value phrase (the thing being corrected)."""
    p = phrase.strip(" ,.-—").lower()
    if not p:
        return None
    words = p.split()
    if words[0] in WEEKDAYS and len(words) <= 2:
        return "weekday"
    if words[0] in MONTHS and len(words) <= 2:
        return "month"
    if re.fullmatch(rf"{_NUM}(?:\s*(?:{'|'.join(map(re.escape, UNIT_WORDS))}))?", p):
        return "number"
    if re.fullmatch(r"\d{1,2}(?::\d{2})?\s*(?:am|pm|baje|o'clock)?", p):
        return "number"
    if all(w in NUMBER_WORDS for w in words) and len(words) <= 4:
        return "number"
    return None


def _is_name(token: str) -> bool:
    return bool(re.fullmatch(r"[A-Z][a-z]+(?:[A-Z][a-z]+)?", token)) and token not in STOP_CAPS \
        and token.lower() not in WEEKDAYS and token.lower() not in MONTHS


def _remove_fillers(text: str, changes: list[str]) -> str:
    def repl(m: re.Match) -> str:
        changes.append(f"removed filler '{m.group(1)}'")
        return " "
    return re.sub(r"(?i)(?<![\w'])(" + "|".join(sorted(FILLERS, key=len, reverse=True)) + r")(?![\w'])[,.]?", repl, text)


def _remove_stutters(text: str, changes: list[str]) -> str:
    # Partial word then the word: "w- want", "wa-want" -> "want"
    def partial(m: re.Match) -> str:
        changes.append(f"removed false start '{m.group(1)}-'")
        return m.group(2)
    text = re.sub(r"(?i)\b(\w{1,4})-\s*((\1)\w*)", partial, text)

    # Immediate repetition of a word (case-insensitive), not numbers ("the the" -> "the"; "1 1" is kept).
    def rep(m: re.Match) -> str:
        changes.append(f"removed repeated '{m.group(1)}'")
        return m.group(1)
    prev = None
    while prev != text:
        prev = text
        text = re.sub(r"(?i)\b([a-z']+)(?:[\s,]+\1\b)+", rep, text)
    return text


_VALUE_RE = re.compile(
    rf"(?i)(?:{_NUM}(?:\s*(?:{'|'.join(map(re.escape, UNIT_WORDS))})(?![\w']))?|\d{{1,2}}(?::\d{{2}})?\s*(?:am|pm|baje)(?![\w'])|[A-Za-z]+)")
_CUE_RE = re.compile(
    r"(?i)\s*(?:,|—|–|-|\.\.\.|\.|\?)?\s*\b(?:" + "|".join(re.escape(c) for c in CUES) + r")\b"
    r"(?:\s*(?:,|—|–|-)?\s*\b(?:" + "|".join(re.escape(c) for c in CUES) + r")\b)?\s*(?:,|—|–|-|\.\.\.)?\s*"
    r"(?:(?:it'?s|to|on|at)\s+)?")


def _value_at(text: str, pos: int) -> tuple[int, int] | None:
    m = _VALUE_RE.match(text, pos)
    return (m.start(), m.end()) if m else None


def _same(wrong: str, right: str) -> bool:
    kw, kr = _kind(wrong), _kind(right)
    if kw is not None and kw == kr:
        return True
    return kw is None and kr is None and _is_name(wrong.strip()) and _is_name(right.strip())


def _self_corrections(text: str, changes: list[str], corrected: list[str]) -> str:
    """For each correction cue, take the value right after it (Y) and look back up to 4 words before it for the
    nearest value of the same kind (X). Replace X with Y and drop the cue and Y; words between X and the cue are
    kept ("5 baje rakho, nahi, 6 baje" -> "6 baje rakho") unless Y repeats them ("3 decimal places, no, 2 decimal
    places" -> "2 decimal places")."""
    pos = 0
    while True:
        m = _CUE_RE.search(text, pos)
        if m is None:
            return text
        y = _value_at(text, m.end())
        if y is None or m.start() == 0:
            pos = m.end()
            continue
        right = text[y[0]:y[1]]
        before = text[:m.start()]
        words = list(re.finditer(r"[\w',]+", before))[-5:]
        best = None
        for i in range(len(words) - 1, -1, -1):  # nearest first
            for span in (2, 1):
                if i - span + 1 < 0:
                    continue
                st, en = words[i - span + 1].start(), words[i].end()
                cand = before[st:en].rstrip(",")
                if _VALUE_RE.fullmatch(cand) and _same(cand, right) and cand.lower() != right.lower():
                    best = (st, st + len(cand))
                    break
            if best:
                break
        if best is None:
            pos = m.end()
            continue
        wrong = text[best[0]:best[1]]
        mid = text[best[1]:m.start()]
        after = text[y[1]:]
        if not re.search(r"\w", mid):
            mid = ""  # only punctuation between the wrong value and the cue ("Tuesday. No, Wednesday")
        mid_words = re.findall(r"[\w']+", mid)
        after_words = re.findall(r"[\w']+", after)[:len(mid_words)]
        if mid_words and [w.lower() for w in mid_words] == [w.lower() for w in after_words]:
            mid = ""  # Y repeats the words that followed X
        new = text[:best[0]] + right + mid + after
        changes.append(f"self-correction: '{wrong}' -> '{right}'")
        corrected.append(wrong)
        pos = best[0] + len(right)
        text = new


def clean(raw: str) -> Cleaned:
    changes: list[str] = []
    corrected: list[str] = []
    text = raw
    text = _remove_fillers(text, changes)
    text = _self_corrections(text, changes, corrected)  # before stutters, so "nahi nahi" is read as one cue
    text = _remove_stutters(text, changes)
    text = _norm_space(text)
    if text and raw.strip() and raw.strip()[0].isupper() and text[0].islower():
        text = text[0].upper() + text[1:]
    result = Cleaned(raw=raw, text=text, changes=changes, corrected_away=corrected)
    result.problems = check_preserved(raw, text, corrected)
    return result


# ---- invariants -----------------------------------------------------------------------------------------------

def numbers(text: str) -> list[str]:
    return [n.replace(",", "") for n in re.findall(_NUM, text)] + \
        [w.lower() for w in re.findall(r"[A-Za-z]+", text) if w.lower() in NUMBER_WORDS]


def negations(text: str) -> int:
    words = re.findall(r"[A-Za-z']+", text.lower())
    # An immediately repeated word is a stutter, not a second negation ("don't don't submit").
    words = [w for i, w in enumerate(words) if i == 0 or w != words[i - 1]]
    return sum(1 for w in words if w in NEGATIONS)


def names(text: str) -> set[str]:
    toks = re.findall(r"[A-Za-z][\w']*", text)
    out = set()
    for i, t in enumerate(toks):
        # Sentence-initial capitals are ambiguous; count a capitalised token only after the first word.
        if i > 0 and _is_name(t):
            out.add(t)
    return out


def _cue_negations(raw: str, cleaned: str) -> int:
    """Negation words that were correction cues ("Tuesday, no, Wednesday") and legitimately disappeared."""
    removed = 0
    for cue in ("no", "nahi", "nahin"):
        removed += max(0, len(re.findall(rf"(?i)\b{cue}\b", raw)) - len(re.findall(rf"(?i)\b{cue}\b", cleaned)))
    return removed


def check_preserved(raw: str, cleaned: str, corrected_away: list[str] | tuple[str, ...] = ()) -> list[str]:
    """Problems found (empty list = meaning-critical content preserved)."""
    problems = []
    away = [n.replace(",", "") for c in corrected_away for n in numbers(c)]
    want = numbers(raw)
    for a in away:
        if a in want:
            want.remove(a)
    have = numbers(cleaned)
    for n in want:
        if n in have:
            have.remove(n)
        else:
            problems.append(f"number '{n}' was lost")
    for n in have:
        problems.append(f"number '{n}' was added")
    lost_neg = negations(raw) - negations(cleaned) - _cue_negations(raw, cleaned)
    if lost_neg > 0:
        problems.append(f"{lost_neg} negation word(s) were lost")
    if negations(cleaned) > negations(raw):
        problems.append("a negation was added")
    raw_names = names(raw) - set(corrected_away)
    clean_names = set(re.findall(r"[A-Za-z][\w']*", cleaned))
    for n in sorted(raw_names):
        if n not in clean_names:
            problems.append(f"name '{n}' was lost")
    return problems


MODEL_PROMPT = (
    "You clean up a speech transcript. Remove filler words, stutters and false starts, and apply clear "
    "self-corrections (keep only the corrected value). Do NOT change names, numbers, units, negations "
    "(not, no, never, don't, nahi, mat), the language (keep Hindi words in Hindi), the request or its tone. Do not "
    "answer, summarise or add anything. Reply with the cleaned transcript only."
)


async def clean_with_model(raw: str, provider) -> Cleaned:
    """Rules first, then an optional model pass. The model's text is accepted only if it passes the same
    preservation check against the raw transcript (allowing only the corrections the rules recognised);
    otherwise the rules result is used and the reason is recorded."""
    from ..providers.base import Message, ProviderError, ProviderRequest

    base = clean(raw)
    try:
        r = await provider.generate(ProviderRequest(system=MODEL_PROMPT, messages=[Message("user", raw)],
                                                    max_output_tokens=1024, timeout_s=30, temperature=0))
    except ProviderError as exc:
        base.problems = base.problems + [f"model cleanup unavailable ({exc.code}); rules only"]
        return base
    text = _norm_space(r.text.strip().strip('"'))
    problems = check_preserved(raw, text, base.corrected_away) if text else ["model returned nothing"]
    if problems:
        base.changes.append("model cleanup rejected: " + "; ".join(problems))
        return base
    return Cleaned(raw=raw, text=text, changes=base.changes + ["model cleanup accepted"],
                   corrected_away=base.corrected_away, method="rules+model", problems=[])
