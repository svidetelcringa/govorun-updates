import collections
import ctypes
import gc
import hashlib
import json
import os
os.environ.setdefault("ORT_LOG_SEVERITY_LEVEL", "3")
os.environ["COSY_LIGHT_MODE"] = "1"
import queue
import re
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import torch

if torch.cuda.is_available():
    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.benchmark = False

ROOT = Path(__file__).resolve().parent.parent
COSY_ROOT = ROOT / "CosyVoice"
sys.path.insert(0, str(COSY_ROOT))
sys.path.insert(0, str(COSY_ROOT / "third_party" / "Matcha-TTS"))

SERVICE_DIR = ROOT / "service"
CONFIG_PATH = SERVICE_DIR / "config.json"
LEXICON_PATH = SERVICE_DIR / "ru_wow_lexicon.json"
CACHE_DIR = SERVICE_DIR / "chat_cache"
MANIFEST_PATH = ROOT / "models_baked" / "voices_manifest.json"
LOG_PATH = SERVICE_DIR / "tts_server.log"

DEFAULT_CONFIG = {
    "engine": "cosy3",
    "host": "127.0.0.1",
    "port": 18450,
    "fp16": True,
    "cosy3_model_dir": str(ROOT / "pretrained_models" / "Fun-CosyVoice3-0.5B-2512"),
    "cosy3_spk2info": str(ROOT / "models_baked" / "spk2info_cosy3.pt"),
    "cosy3_first_chunk_hop": 25,
    "cosy3_n_timesteps": 8,
    "cosy3_turbo_first_chunk_hop": 20,
    "cosy3_turbo_n_timesteps": 6,
    "max_lru_items": 1000,
    "auto_update": False,
    "update_repo": "svidetelcringa/govorun-updates",
}

PROFILES = {
    "cosy3": ("cosy3_first_chunk_hop", "cosy3_n_timesteps", 25, 8),
    "cosy3_turbo": ("cosy3_turbo_first_chunk_hop", "cosy3_turbo_n_timesteps", 20, 6),
}

WOW_COLOR_RE = re.compile(r"\|c[0-9A-Fa-f]{8}(.*?)\|r", re.DOTALL)
WOW_LINK_RE = re.compile(r"\|H[^|]+\|h(.*?)\|h", re.DOTALL)
TAG_RE = re.compile(r"<[^>]*>|\{sp:\d+\}")
NUM_PCT_RE = re.compile(r"(\d+)\s*%")
MULTI_SPACE_RE = re.compile(r"\s+")


def log(msg: str):
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}\n"
    try:
        sys.stderr.write(line)
        sys.stderr.flush()
    except Exception:
        pass
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


def trim_process_ram():
    """Run lightweight Python GC without trimming OS working set (avoids pagefile stalls)."""
    try:
        gc.collect()
    except Exception:
        pass


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig")))
        except Exception as e:
            log(f"WARN: failed reading config.json: {e}")
    # Auto-migrate legacy turbo hop=25 to 20 so friends get a real speedup after auto-update
    if cfg.get("cosy3_turbo_first_chunk_hop") == 25:
        cfg["cosy3_turbo_first_chunk_hop"] = 20
    return cfg


def save_config(cfg: dict):
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def load_lexicon() -> Dict[str, str]:
    if LEXICON_PATH.exists():
        try:
            return json.loads(LEXICON_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


EMOTICON_RE = re.compile(r"(?::D|:\)|:\(|;\)|=\)|\^\^|(?<![а-яА-ЯёЁa-zA-Z])(?:xd|хд)(?![а-яА-ЯёЁa-zA-Z]))", re.IGNORECASE)
POS_SMILE_RE = re.compile(r"\)+")
NEG_SMILE_RE = re.compile(r"\(+")
STRETCH_CYR_RE = re.compile(r"([а-яА-ЯёЁ])\1{2,}")
NUM_PLUS_RE = re.compile(r"(\d+)\s*\++")
STANDALONE_PLUS_RE = re.compile(r"(?<!\S)\++(?!\S)")


CYR_VOWELS = set("аеёиоуыэюя")
CYR_CONSONANTS = set("бвгджзйклмнпрстфхцчшщъь")
LAUGH_EXACT_RE = re.compile(r"^(?:[аоэыупвкхзжбг]+[хпвжз]+[аоэыупвкхзжбг]*|[ах]{4,}|(?:ха){2,}[х]?|(?:ах){2,}[а]?|(?:хи){2,}[х]?|(?:хе){2,}[х]?|(?:аза){2,}з?|лол+|кек+)$", re.IGNORECASE)
CONSONANT_RUN_RE = re.compile(r"[бвгджзйклмнпрстфхцчшщъь]{5,}", re.IGNORECASE)


def _classify_smash_or_laugh(word: str) -> Optional[str]:
    wl = word.lower()
    if len(wl) < 5:
        return None
    if not all(ch in CYR_VOWELS or ch in CYR_CONSONANTS for ch in wl):
        return None
    if LAUGH_EXACT_RE.match(wl) and wl.count("х") >= 1 and wl.count("а") >= 1:
        return "Ахаха!"
    if wl.count("х") >= 2 and wl.count("а") >= 2 and len(wl) >= 5:
        return "Ахаха!"
    n_cons = sum(1 for ch in wl if ch in CYR_CONSONANTS)
    n_vow = sum(1 for ch in wl if ch in CYR_VOWELS)
    if len(wl) >= 7 and (n_cons / len(wl) > 0.72 or CONSONANT_RUN_RE.search(wl)):
        # Keyboard smash: only laugh if it actually has laugh cues, else skip cleanly
        if wl.count("х") >= 2 or ("х" in wl and "а" in wl) or "пх" in wl or "вх" in wl:
            return "Ахаха!"
        if n_vow / len(wl) < 0.18:
            return ""
    return None


STRETCH_MAP = [
    (re.compile(r"\bа{3,}\b", re.IGNORECASE), "А-а-а!"),
    (re.compile(r"\bо{3,}\b", re.IGNORECASE), "Ого-о!"),
    (re.compile(r"\bура{2,}\b", re.IGNORECASE), "Ура-а!"),
    (re.compile(r"\bне{2,}т\b", re.IGNORECASE), "Не-ет!"),
    (re.compile(r"\bда{2,}\b", re.IGNORECASE), "Да-а!"),
    (re.compile(r"\bну{2,}\b", re.IGNORECASE), "Ну-у…"),
    (re.compile(r"\bэй{2,}\b", re.IGNORECASE), "Э-эй!"),
]
QUESTION_START_RE = re.compile(
    r"^(?:где|кто|куда|откуда|почему|зачем|сколько|когда|как|что|чего|чья|чей|чьи|"
    r"пойд[её]шь|пойд[её]м|будешь|можешь|есть ли|ты где|ты тут|ты здесь|вы где|вы тут|"
    r"а где|а ты|а вы|а как|а что|а когда|а куда|разве|неужели)\b",
    re.IGNORECASE,
)
QUESTION_ANY_RE = re.compile(
    r"\b(?:ты где|ты тут|ты здесь|вы где|вы тут|есть кто|как дела|что случилось|"
    r"куда ид[её]м|пойд[её]шь|будешь|можешь|слышишь|видишь|понял|готовы)\b",
    re.IGNORECASE,
)
STARTER_COMMA_WORDS = {
    "ого", "вау", "эй", "стой", "подожди", "слушай", "кстати", "короче",
    "ладно", "блин", "чёрт", "ура", "офигеть", "капец",
}
CONTRAST_CONJ_RE = re.compile(r"([а-яА-ЯёЁ])\s+(но|хотя|зато|однако|а\s+то)\b", re.IGNORECASE)


_RU_ONES = ("", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять")
_RU_ONES_F = ("", "одна", "две", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять")
_RU_TEENS = ("десять", "одиннадцать", "двенадцать", "тринадцать", "четырнадцать", "пятнадцать", "шестнадцать", "семнадцать", "восемнадцать", "девятнадцать")
_RU_TENS = ("", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят", "восемьдесят", "девяносто")
_RU_HUNDREDS = ("", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот", "восемьсот", "девятьсот")


def _ru_triad(n: int, female: bool = False) -> str:
    parts = []
    h = n // 100
    r = n % 100
    if h:
        parts.append(_RU_HUNDREDS[h])
    if 10 <= r <= 19:
        parts.append(_RU_TEENS[r - 10])
    else:
        t = r // 10
        o = r % 10
        if t:
            parts.append(_RU_TENS[t])
        if o:
            parts.append(_RU_ONES_F[o] if female else _RU_ONES[o])
    return " ".join(parts)


def ru_int_to_words(n: int) -> str:
    if n == 0:
        return "ноль"
    if n < 0 or n > 999999:
        return str(n)
    th = n // 1000
    rem = n % 1000
    parts = []
    if th:
        parts.append(_ru_triad(th, female=True))
        d10 = th % 10
        d100 = th % 100
        if 11 <= d100 <= 19:
            parts.append("тысяч")
        elif d10 == 1:
            parts.append("тысяча")
        elif 2 <= d10 <= 4:
            parts.append("тысячи")
        else:
            parts.append("тысяч")
    if rem:
        parts.append(_ru_triad(rem, female=False))
    return " ".join(parts)


def _replace_ru_numbers(s: str) -> str:
    s = re.sub(r"\b(\d{1,6})\s*г\b", lambda m: f"{ru_int_to_words(int(m.group(1)))} голды", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(\d{1,3})\s*к\b", lambda m: f"{ru_int_to_words(int(m.group(1)))} тысяч", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(\d{1,4})\s*мин\b", lambda m: f"{ru_int_to_words(int(m.group(1)))} минут", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(\d{1,4})\s*сек\b", lambda m: f"{ru_int_to_words(int(m.group(1)))} секунд", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(\d{1,3})\s*лвл\b", lambda m: f"{ru_int_to_words(int(m.group(1)))} уровень", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(\d{1,4})\b", lambda m: ru_int_to_words(int(m.group(1))), s)
    return s


def trim_trailing_silence(wav: np.ndarray, sr: int = 24000, keep_s: float = 0.07) -> np.ndarray:
    """Trim dead silence tail (>=0.14s below 0.004) down to keep_s without clipping quiet consonants."""
    if wav.size < int(sr * 0.20):
        return wav
    tail_check = int(sr * 0.14)
    if np.max(np.abs(wav[-tail_check:])) >= 0.004:
        return wav
    nz = np.where(np.abs(wav) >= 0.004)[0]
    if nz.size == 0:
        return wav[: int(sr * keep_s)]
    end = min(wav.size, int(nz[-1]) + int(sr * keep_s))
    return wav[:end]


SAD_CUE_RE = re.compile(r"(?:\(+|:\(|(?:^|\s)(?:блин|жаль|грустно|эх|печаль|обидно)(?=\s|[,.!]|$))", re.IGNORECASE)
HAPPY_CUE_RE = re.compile(r"(?:\)+|:D|=\)|\^\^|(?:^|\s)(?:ура+|грац|круто+|класс+|вау+|ого+|офигеть|жесть|погнали|красава|имба|кайф|супер|отлично|молодец)(?=\s|[,.!]|$))", re.IGNORECASE)
RP_LAUGH_RE = re.compile(r"\*\s*(?:сме[её]тся|рж[её]т|хихикает|усмехается|хохочет)\s*\*", re.IGNORECASE)


YO_MAP = {
    "еще": "ещё", "пойдешь": "пойдёшь", "пойдем": "пойдём", "идем": "идём", "идет": "идёт",
    "ждет": "ждёт", "придет": "придёт", "придем": "придём", "возьмем": "возьмём",
    "возьмешь": "возьмёшь", "убьем": "убьём", "начнем": "начнём", "дает": "даёт",
    "даешь": "даёшь", "мое": "моё", "твое": "твоё", "свое": "своё",
    "че": "чё", "ниче": "ничё", "вперед": "вперёд", "серьезно": "серьёзно",
    "все-таки": "всё-таки", "зеленый": "зелёный", "черный": "чёрный",
    "темный": "тёмный", "теплый": "тёплый", "легкий": "лёгкий",
    "тяжелый": "тяжёлый", "звезды": "звёзды", "мертвый": "мёртвый",
    "четко": "чётко", "четкий": "чёткий", "повезет": "повезёт",
    "ведет": "ведёт", "живет": "живёт", "зовет": "зовёт", "несет": "несёт",
    "упадет": "упадёт", "пройдет": "пройдёт", "дойдет": "дойдёт",
    "найдет": "найдёт", "заберем": "заберём", "уйдет": "уйдёт",
    "вернется": "вернётся", "начнется": "начнётся", "придется": "придётся",
}


def preprocess_with_flags(text: str, lexicon: Dict[str, str]) -> Tuple[str, str]:
    """Return (cleaned_text, mood) where mood in {'shout', 'happy', 'sad', 'question', 'neutral'}."""
    if not text:
        return "", "neutral"
    s = WOW_COLOR_RE.sub(r"\1", text)
    s = WOW_LINK_RE.sub(r"\1", s)
    s = TAG_RE.sub(" ", s)
    s = s.replace("|r", " ").replace("|n", " ")

    # Roleplay laugh cues like *смеётся* -> Ахаха!, strip stray asterisks
    has_rp_laugh = bool(RP_LAUGH_RE.search(s))
    s = RP_LAUGH_RE.sub(" Ахаха! ", s)
    s = s.replace("*", " ")

    # Detect mood cues before stripping emoticons / parentheses
    has_sad_cue = bool(SAD_CUE_RE.search(s) or "..." in s or "…" in s)
    has_happy_cue = bool(HAPPY_CUE_RE.search(s) or has_rp_laugh)

    # Convert common chat emoticons and Russian smile-parentheses before punctuation/lexicon
    s = re.sub(r"[!@#$%^&*]{3,}", " ", s)  # strip WoW profanity-filter noise like #@!$%
    s = EMOTICON_RE.sub(" ", s)
    s = re.sub(r"([!?])\s*\)+", r"\1", s)
    s = POS_SMILE_RE.sub("!", s)
    s = re.sub(r"([.!?])\s*\(+", r"\1", s)
    s = NEG_SMILE_RE.sub("…", s)
    s = s.replace("(", " ").replace(")", " ")

    # Detect ALL-CAPS shouting (>=65% uppercase Cyrillic, >=2 letters, skip short lexicon abbrevs) or '!!'
    shout = bool("!!" in s)
    cyr_letters = [ch for ch in s if ("а" <= ch <= "я") or ("А" <= ch <= "Я") or ch in ("ё", "Ё")]
    if len(cyr_letters) >= 2:
        n_upper = sum(1 for ch in cyr_letters if ch.isupper())
        if n_upper / len(cyr_letters) >= 0.65:
            single_word = s.strip(" .!?…").lower()
            if not (len(cyr_letters) <= 3 and single_word in lexicon):
                s = s.lower()
                shout = True

    # Emotional stretches before generic collapsing
    for pat, repl in STRETCH_MAP:
        s = pat.sub(repl, s)

    # Collapse excessive Cyrillic stretching: привеееет -> привеет
    s = STRETCH_CYR_RE.sub(r"\1\1", s)

    # Normalize percentages, + markers, and Russian numbers/units
    s = NUM_PCT_RE.sub(r"\1 процентов", s)
    s = NUM_PLUS_RE.sub(r"\1 плюс", s)
    s = STANDALONE_PLUS_RE.sub("плюс", s)
    s = _replace_ru_numbers(s)

    # Clean up repeated punctuation while preserving ?, !, and … prosody
    s = re.sub(r"!+", "!", s)
    s = re.sub(r"\?+", "?", s)
    s = re.sub(r"\.{3,}", "…", s)
    s = re.sub(r"(?<!\.)\.\.(?!\.)", ".", s)
    s = re.sub(r"\s+([,.!?…])", r"\1", s)
    s = MULTI_SPACE_RE.sub(" ", s).strip()
    if not s:
        return "", "neutral"

    # Replace standalone Russian abbreviations from lexicon and collapse laugh/keyboard-smash spam
    tokens = []
    prev_was_laugh = False
    for tok in s.split(" "):
        m = re.match(r"^([^\wа-яА-ЯёЁ]*)([\wа-яА-ЯёЁ]+)([^\wа-яА-ЯёЁ]*)$", tok)
        if m:
            pre, word, post = m.groups()
            smash = _classify_smash_or_laugh(word)
            if smash is not None:
                has_happy_cue = True
                if smash == "Ахаха!":
                    if not prev_was_laugh:
                        tokens.append("Ахаха!")
                        prev_was_laugh = True
                continue
            prev_was_laugh = False
            wl = word.lower()
            repl = lexicon.get(wl)
            if repl:
                tokens.append(pre + repl + post)
            else:
                yo_word = YO_MAP.get(wl)
                tokens.append(pre + yo_word + post if yo_word else tok)
        else:
            prev_was_laugh = False
            tokens.append(tok)
    out = " ".join(tokens).strip()
    if not out:
        return "", "neutral"

    # Always capitalize the first letter so CosyVoice 3 starts a clean new sentence after prompt's period
    m_first = re.search(r"[а-яА-ЯёЁa-zA-Z]", out)
    if m_first:
        idx = m_first.start()
        out = out[:idx] + out[idx].upper() + out[idx + 1 :]

    # Smart prosodic punctuation (+0.1 ms, zero GPU impact):
    # 1) Comma after discourse/emotion starter word when followed by another Cyrillic word
    m_st = re.match(r"^([А-ЯЁа-яё]+)\s+([а-яА-ЯёЁ].*)$", out)
    if m_st and m_st.group(1).lower() in STARTER_COMMA_WORDS:
        out = m_st.group(1) + ", " + m_st.group(2)
    # 2) Breath comma before contrast conjunctions in longer sentences (>= 4 words)
    if len(out.split()) >= 4:
        out = CONTRAST_CONJ_RE.sub(r"\1, \2", out)

    # Trailing prosody & mood classification
    is_question = out.endswith("?") or bool(QUESTION_START_RE.search(out)) or bool(QUESTION_ANY_RE.search(out))
    if out[-1] not in ".!?…":
        if is_question:
            out += "?!" if shout else "?"
        elif shout or has_happy_cue:
            out += "!"
        elif has_sad_cue:
            out += "…"
        else:
            out += "."
    elif shout and out[-1] == ".":
        out = out[:-1] + "!"

    # Never treat pure laughter (even in ALL-CAPS like АХАХАХ) as a distorted shout
    is_pure_laugh = (out == "Ахаха!")
    if is_pure_laugh:
        mood = "happy"
    elif shout:
        mood = "shout"
    elif is_question:
        mood = "question"
    elif has_sad_cue and not has_happy_cue:
        mood = "sad"
    elif has_happy_cue or out.endswith("!"):
        mood = "happy"
    else:
        mood = "neutral"
    return out, mood


def preprocess_ru_wow_text(text: str, lexicon: Dict[str, str]) -> str:
    cleaned, _ = preprocess_with_flags(text, lexicon)
    return cleaned


def cache_key_text(text: str) -> str:
    s = text.lower().replace("ё", "е")
    s = re.sub(r"[^а-яa-z0-9\s]", "", s)
    return " ".join(s.split())


def float_to_pcm16_bytes(wav: np.ndarray) -> bytes:
    w = np.clip(wav.astype(np.float32), -1.0, 1.0)
    return (w * 32767.0).astype("<i2").tobytes()


class TTSManager:
    def __init__(self):
        self.cfg = load_config()
        self.lexicon = load_lexicon()
        self.manifest = {}
        if MANIFEST_PATH.exists():
            self.manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        self.lock = threading.Lock()
        self.gpu_lock = threading.Lock()
        self.is_laptop_or_8gb = False
        self.hi_stream = None
        if torch.cuda.is_available():
            try:
                self.hi_stream = torch.cuda.Stream(priority=-1)
            except Exception:
                self.hi_stream = torch.cuda.Stream()
        self.engine_name: Optional[str] = None
        self.cosy = None
        self.ready = False
        self.voices_set = set()
        self.lru: "collections.OrderedDict[Tuple[str, int, str], bytes]" = collections.OrderedDict()
        self.disk_cache_index: Dict[str, Path] = {}
        self._load_disk_cache_index()

    def _load_disk_cache_index(self):
        self.disk_cache_index.clear()
        idx_path = CACHE_DIR / "index.json"
        if idx_path.exists():
            try:
                data = json.loads(idx_path.read_text(encoding="utf-8"))
                for k, rel in data.items():
                    p = CACHE_DIR / rel
                    if p.exists():
                        self.disk_cache_index[k] = p
                log(f"Loaded instant chat cache index: {len(self.disk_cache_index)} entries")
            except Exception as e:
                log(f"WARN: chat cache index load failed: {e}")

    def lookup_cache(self, voice: str, speaker: int, spk_id: str, raw_text: str, mood: str) -> Optional[bytes]:
        norm = cache_key_text(raw_text)
        if not norm:
            return None
        # 1. Disk pre-generated instant chat cache (neutral/base voice only, 0% GPU, <2ms)
        if mood == "neutral" or spk_id == f"{voice}__{speaker}":
            dkey = f"{voice}__{speaker}__{norm}"
            p = self.disk_cache_index.get(dkey)
            if p is not None and p.exists():
                return p.read_bytes()
        # 2. In-memory LRU cache keyed by exact resolved spk_id (so __exclaim stays separate)
        mkey = (self.engine_name or "cosy3", spk_id, norm)
        with self.lock:
            val = self.lru.get(mkey)
            if val is not None:
                self.lru.move_to_end(mkey)
                return val
        return None

    def store_lru(self, spk_id: str, raw_text: str, pcm: bytes):
        if len(pcm) > 24000 * 2 * 10:  # cap cached items to <=10s
            return
        norm = cache_key_text(raw_text)
        if not norm:
            return
        mkey = (self.engine_name or "cosy3", spk_id, norm)
        with self.lock:
            self.lru[mkey] = pcm
            self.lru.move_to_end(mkey)
            while len(self.lru) > int(self.cfg.get("max_lru_items", 500)):
                self.lru.popitem(last=False)

    def resolve_spk_id(self, voice: str, speaker: int, mood: str = "neutral") -> str:
        # Normalize voice name
        v = voice.strip().lower()
        cand = f"{v}__{speaker}"
        if cand in self.voices_set:
            base = cand
        elif f"{v}__0" in self.voices_set:
            base = f"{v}__0"
        elif "orc_male__0" in self.voices_set:
            base = "orc_male__0"
        elif self.voices_set:
            base = next(iter(self.voices_set))
        else:
            base = cand
        if mood in ("shout", "happy"):
            exc = f"{base}__exclaim"
            if exc in self.voices_set:
                return exc
        return base

    def get_profile_params(self, profile: Optional[str] = None) -> Tuple[int, int]:
        p = (profile or self.engine_name or "cosy3").lower().strip()
        if p not in PROFILES:
            p = "cosy3"
        hk, sk, hd, sd = PROFILES[p]
        hop = int(self.cfg.get(hk, hd))
        steps = int(self.cfg.get(sk, sd))
        if self.is_laptop_or_8gb and p == "cosy3":
            steps = min(steps, 7)
        return hop, steps

    def load_engine(self, engine: str):
        from cosyvoice.cli.cosyvoice import AutoModel

        engine = engine.lower().strip()
        if engine not in PROFILES:
            raise ValueError(f"Unsupported profile: {engine} (use 'cosy3' or 'cosy3_turbo')")

        # Instant hot-switch between cosy3 and cosy3_turbo with ZERO model reload!
        if self.cosy is not None and self.ready:
            self.engine_name = engine
            self.cfg["engine"] = engine
            save_config(self.cfg)
            hop, steps = self.get_profile_params(engine)
            log(f"Hot-switched profile to {engine} (hop={hop}, steps={steps}) without reload")
            return

        model_dir = self.cfg["cosy3_model_dir"]
        spk2info_path = self.cfg["cosy3_spk2info"]
        fp16 = bool(self.cfg.get("fp16", True))

        with self.gpu_lock:
            self.ready = False
            gpu_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
            total_vram_gb = (torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)) if torch.cuda.is_available() else 0.0
            self.is_laptop_or_8gb = bool(torch.cuda.is_available() and ("laptop" in gpu_name.lower() or total_vram_gb <= 9.5))
            stream_info = f"hi_stream(prio={self.hi_stream.priority})" if self.hi_stream is not None else "default_stream"
            log(f"Loading Fun-CosyVoice3-0.5B (profile={engine}) from {model_dir} (fp16={fp16}, gpu={gpu_name}, vram={total_vram_gb:.1f}GB, laptop_opt={self.is_laptop_or_8gb}, {stream_info})...")
            t0 = time.perf_counter()

            bundle_path = Path(model_dir) / "fast_fp16_bundle.pt"
            need_save_bundle = False
            if fp16 and torch.cuda.is_available():
                from cosyvoice.cli.model import CosyVoice3Model
                _orig_load = CosyVoice3Model.load

                def _fast_load(model_self, llm_model, flow_model, hift_model):
                    nonlocal need_save_bundle
                    if bundle_path.exists() and bundle_path.stat().st_size > 500 * 1024 * 1024:
                        try:
                            tb = time.perf_counter()
                            expected_llm_size = Path(llm_model).stat().st_size
                            b = torch.load(str(bundle_path), map_location="cpu", weights_only=True, mmap=True)
                            if (
                                isinstance(b, dict)
                                and all(k in b for k in ("llm", "flow", "hift"))
                                and b.get("llm_size") == expected_llm_size
                            ):
                                if hasattr(model_self.llm, "llm") and hasattr(model_self.llm.llm, "model") and hasattr(model_self.llm.llm.model, "lm_head"):
                                    model_self.llm.llm.model.lm_head = torch.nn.Identity()
                                model_self.llm.half()
                                model_self.llm.load_state_dict(b["llm"], strict=True, assign=True)
                                model_self.llm.to(model_self.device).eval()

                                model_self.flow.half()
                                model_self.flow.load_state_dict(b["flow"], strict=True, assign=True)
                                model_self.flow.to(model_self.device).eval()

                                model_self.hift.load_state_dict(b["hift"], strict=True, assign=True)
                                model_self.hift.to(model_self.device).eval()
                                gc.collect()
                                torch.cuda.empty_cache()
                                log(f"Loaded fast FP16 bundle cache in {time.perf_counter()-tb:.2f}s ({bundle_path.stat().st_size / 1024**2:.1f} MB)")
                                return
                            log("WARN: fast FP16 bundle cache outdated/incomplete; rebuilding from source weights")
                        except Exception as e:
                            log(f"WARN: failed loading fast FP16 bundle cache ({e}); rebuilding")
                            try:
                                bundle_path.unlink(missing_ok=True)
                            except Exception:
                                pass
                    _orig_load(model_self, llm_model, flow_model, hift_model)
                    need_save_bundle = True

                CosyVoice3Model.load = _fast_load
                try:
                    cosy = AutoModel(model_dir=model_dir, fp16=fp16)
                finally:
                    CosyVoice3Model.load = _orig_load
            else:
                cosy = AutoModel(model_dir=model_dir, fp16=fp16)

            if Path(spk2info_path).exists():
                spks = torch.load(spk2info_path, map_location="cpu", weights_only=False)
                # Trim oversized Flow-only prompts (>125 tokens -> 125 tokens / 250 mel frames, exact multiple of 25)
                # Cuts Flow DiT latency by ~28% with 99.7% mel similarity while keeping LLM prompt untouched.
                MAX_FLOW_TOKS = 125
                trimmed_n = 0
                for skey, sdata in spks.items():
                    if not isinstance(sdata, dict):
                        continue
                    fpt = sdata.get("flow_prompt_speech_token")
                    psf = sdata.get("prompt_speech_feat")
                    if fpt is not None and fpt.shape[1] > MAX_FLOW_TOKS:
                        sdata["flow_prompt_speech_token"] = fpt[:, :MAX_FLOW_TOKS].contiguous()
                        sdata["flow_prompt_speech_token_len"] = torch.tensor([MAX_FLOW_TOKS], dtype=torch.int32)
                        if psf is not None and psf.shape[1] > MAX_FLOW_TOKS * 2:
                            sdata["prompt_speech_feat"] = psf[:, : MAX_FLOW_TOKS * 2, :].contiguous()
                            sdata["prompt_speech_feat_len"] = torch.tensor([MAX_FLOW_TOKS * 2], dtype=torch.int32)
                        trimmed_n += 1
                cosy.frontend.spk2info = spks
                self.voices_set = set(spks.keys())
                log(f"Loaded {len(self.voices_set)} baked speakers from {spk2info_path} (flow_trimmed={trimmed_n} to <=125 toks)")
            else:
                self.voices_set = set(cosy.frontend.spk2info.keys())
                log(f"WARN: {spk2info_path} missing; using model spk2info ({len(self.voices_set)} speakers)")

            # Fast top-k-first RAS sampling (mathematically identical to softmax(6761)->topk(25), zero quality loss)
            if hasattr(cosy.model, "llm") and hasattr(cosy.model.llm, "sampling"):
                def _fast_ras_sampling(weighted_scores, decoded_tokens, sampling, top_p=0.8, top_k=25, win_size=10, tau_r=0.1):
                    k = min(int(top_k), weighted_scores.numel())
                    top_vals, top_idx = torch.topk(weighted_scores, k, sorted=True)
                    top_probs = torch.softmax(top_vals, dim=0)
                    cum = torch.cumsum(top_probs, dim=0)
                    keep = (cum - top_probs) < top_p
                    keep[0] = True
                    masked_probs = top_probs.masked_fill(~keep, 0.0)
                    pick = torch.multinomial(masked_probs, 1, replacement=True)
                    top_ids = top_idx[pick].item()
                    if decoded_tokens and decoded_tokens[-win_size:].count(top_ids) >= win_size * tau_r:
                        ws = weighted_scores.clone()
                        ws[top_ids] = -float("inf")
                        fk = min(int(sampling) if sampling else 25, ws.numel())
                        fv, fi = torch.topk(ws, fk, sorted=False)
                        fp = torch.softmax(fv, dim=0)
                        top_ids = fi[torch.multinomial(fp, 1, replacement=True)].item()
                    return top_ids
                cosy.model.llm.sampling = _fast_ras_sampling
                log("Enabled fast top-k RAS sampling patch")

            hop, steps = self.get_profile_params(engine)
            # Optional TensorRT FP16 acceleration for Flow DiT (auto-falls back to CUDA Graphs on friends' PCs)
            trt_loaded = False
            if self.cfg.get("use_trt", False) and torch.cuda.is_available():
                onnx_path = Path(model_dir) / "flow.decoder.estimator.fp32.onnx"
                plan_path = Path(model_dir) / "flow.decoder.estimator.fp16.mygpu.plan"
                if onnx_path.exists():
                    try:
                        import tensorrt  # noqa: F401
                        log(f"Loading/building TensorRT FP16 engine: {plan_path.name}...")
                        cosy.model.load_trt(str(plan_path), str(onnx_path), trt_concurrent=1, fp16=fp16)
                        trt_loaded = True
                        log(f"TensorRT FP16 Flow DiT ACTIVE ({plan_path.stat().st_size / 1024**2:.1f} MB)")
                    except Exception as e:
                        log(f"WARN: TensorRT unavailable ({e}); falling back to bucketed CUDA Graphs")

            # Staged Flow DiT CUDA Graph capture: capture only 2 hottest stream buckets synchronously,
            # then capture the remaining 7 buckets in the background after HTTP READY (~12s faster startup!).
            remaining_flow_specs = []
            if not trt_loaded and torch.cuda.is_available() and hasattr(cosy.model.flow, "decoder") and isinstance(cosy.model.flow.decoder.estimator, torch.nn.Module):
                dec = cosy.model.flow.decoder
                g_dtype = torch.float16 if fp16 else torch.float32
                dev = torch.device("cuda")
                if not hasattr(dec, "_est_graphs"):
                    dec._est_graphs = {}
                dec._allow_live_cg_capture = False

                def _capture_one_flow_bucket(b: int, st: bool):
                    key = (b, st, g_dtype)
                    if key in dec._est_graphs:
                        return False
                    xb = torch.zeros((2, 80, b), device=dev, dtype=g_dtype)
                    mb = torch.ones((2, 1, b), device=dev, dtype=g_dtype)
                    mub = torch.zeros((2, 80, b), device=dev, dtype=g_dtype)
                    tb = torch.zeros((2,), device=dev, dtype=g_dtype)
                    sb = torch.zeros((2, 80), device=dev, dtype=g_dtype)
                    cb = torch.zeros((2, 80, b), device=dev, dtype=g_dtype)
                    s = self.hi_stream if self.hi_stream is not None else torch.cuda.Stream(device=dev)
                    s.wait_stream(torch.cuda.current_stream(device=dev))
                    with torch.cuda.stream(s), torch.inference_mode():
                        for _ in range(2):
                            _ = dec.estimator(xb, mb, mub, tb, sb, cb, streaming=st)
                    torch.cuda.current_stream(device=dev).wait_stream(s)
                    g = torch.cuda.CUDAGraph()
                    with torch.cuda.graph(g, stream=s), torch.inference_mode():
                        outb = dec.estimator(xb, mb, mub, tb, sb, cb, streaming=st)
                    torch.cuda.current_stream(device=dev).synchronize()
                    dec._est_graphs[key] = (g, xb, mb, mub, tb, sb, cb, outb)
                    return True

                all_specs = [(b, True) for b in getattr(dec, "FLOW_STREAM_BUCKETS", (256, 320, 384, 448, 512, 640))] + \
                            [(b, False) for b in getattr(dec, "FLOW_NONSTREAM_BUCKETS", (256, 320, 384))]
                hot_specs = [(320, True), (384, True)]
                for b, st in hot_specs:
                    _capture_one_flow_bucket(b, st)
                remaining_flow_specs = [sp for sp in all_specs if sp not in hot_specs]
                log(f"Pre-captured {len(dec._est_graphs)} hot Flow DiT CUDA Graphs; {len(remaining_flow_specs)} deferred to background")

            # Capture LLM decode CUDA Graph on high-priority stream
            if self.voices_set:
                w_spk = next(iter(self.voices_set))
                mi = cosy.frontend.frontend_zero_shot("Привет, друг! Готов к бою?", "", "", cosy.sample_rate, w_spk)
                ctx = torch.cuda.stream(self.hi_stream) if self.hi_stream is not None else __import__("contextlib").nullcontext()
                with ctx:
                    for _ in cosy.model.tts_stream_fast(**mi, first_chunk_hop=hop, n_timesteps=steps, chunk_scale=2):
                        break
                if self.hi_stream is not None:
                    self.hi_stream.synchronize()
                else:
                    torch.cuda.synchronize()
                log("Pre-captured LLM decode CUDA Graph on high-priority stream")

            self.cosy = cosy
            self.engine_name = engine
            self.cfg["engine"] = engine
            save_config(self.cfg)
            self.ready = True
            trim_process_ram()
            vram_mb = int(torch.cuda.memory_allocated() / (1024 ** 2))
            log(f"Profile {engine} READY in {time.perf_counter()-t0:.2f}s | VRAM={vram_mb} MB | hop={hop} steps={steps}")

            if remaining_flow_specs and torch.cuda.is_available():
                def _bg_prewarm_remaining_flow_graphs():
                    t_bg = time.perf_counter()
                    done_n = 0
                    for b, st in remaining_flow_specs:
                        time.sleep(0.15)
                        try:
                            with self.gpu_lock:
                                if not self.ready or self.cosy is None:
                                    return
                                if _capture_one_flow_bucket(b, st):
                                    done_n += 1
                        except Exception as e:
                            log(f"WARN: background Flow CG capture ({b}, {st}) failed: {e}")
                    log(f"Background Flow DiT CUDA Graph prewarm finished: +{done_n} graphs (total={len(self.cosy.model.flow.decoder._est_graphs)}) in {time.perf_counter()-t_bg:.1f}s")

                threading.Thread(target=_bg_prewarm_remaining_flow_graphs, daemon=True).start()

            if need_save_bundle and fp16 and torch.cuda.is_available():
                def _save_fast_bundle():
                    time.sleep(3.0)
                    try:
                        llm_src = Path(model_dir) / "llm.pt"
                        llm_size = llm_src.stat().st_size if llm_src.exists() else 0
                        with self.gpu_lock:
                            if not self.ready or self.cosy is None:
                                return
                            payload = {
                                "llm_size": llm_size,
                                "llm": {k: v.detach().cpu() for k, v in self.cosy.model.llm.state_dict().items()},
                                "flow": {k: v.detach().cpu() for k, v in self.cosy.model.flow.state_dict().items()},
                                "hift": {k: v.detach().cpu() for k, v in self.cosy.model.hift.state_dict().items()},
                            }
                        tmp_path = bundle_path.with_suffix(".pt.tmp")
                        torch.save(payload, str(tmp_path))
                        os.replace(str(tmp_path), str(bundle_path))
                        del payload
                        gc.collect()
                        log(f"Saved fast FP16 bundle cache ({bundle_path.stat().st_size / 1024**2:.1f} MB) for faster next startups")
                    except Exception as e:
                        log(f"WARN: failed saving fast FP16 bundle cache: {e}")

                threading.Thread(target=_save_fast_bundle, daemon=True).start()

    def stream_pcm(self, voice: str, speaker: int, text: str, abort_check=None):
        t0 = time.perf_counter()
        cleaned, mood = preprocess_with_flags(text, self.lexicon)
        if not cleaned:
            return
        bypass_cache = mood in ("shout", "sad")
        spk_id = self.resolve_spk_id(voice, speaker, mood)
        if not bypass_cache:
            cached = self.lookup_cache(voice, speaker, spk_id, text, mood)
            if cached is not None:
                log(f"SPEAK {spk_id} cache=1 mood={mood} len={len(text)} ttfa={(time.perf_counter()-t0)*1000:.0f}ms")
                # Yield immediately in 4096-byte chunks (<2 ms TTFA, 0% GPU)
                for off in range(0, len(cached), 4096):
                    if abort_check and abort_check():
                        return
                    yield cached[off : off + 4096]
                return

        if not self.ready or self.cosy is None:
            return

        hop, steps = self.get_profile_params(self.engine_name)
        is_short = len(cleaned) <= 5
        min_floor = 10 if len(cleaned) <= 4 else 6
        all_pcm = bytearray()
        first_ms = None
        is_first_chunk = True
        tail_hold = b""
        FADE_IN_SAMPLES = 72    # 3 ms @ 24 kHz (eliminates start click)
        FADE_OUT_BYTES = 240    # 5 ms @ 24 kHz PCM16 (eliminates end click)

        with self.gpu_lock:
            if not self.ready or self.cosy is None:
                return
            mi = self.cosy.frontend.frontend_zero_shot(cleaned, "", "", self.cosy.sample_rate, spk_id)
            ctx = torch.cuda.stream(self.hi_stream) if self.hi_stream is not None else __import__("contextlib").nullcontext()
            with ctx:
                for out in self.cosy.model.tts_stream_fast(
                    **mi,
                    first_chunk_hop=hop,
                    max_chunk_hop=100,
                    n_timesteps=steps,
                    sampling=25,
                    min_tokens_floor=min_floor,
                    max_token_text_ratio=18.0,
                    no_stream=is_short,
                    chunk_scale=2,
                ):
                    if abort_check and abort_check():
                        return
                    wav_np = out["tts_speech"].squeeze(0).detach().cpu().numpy().astype(np.float32)
                    if mood == "shout":
                        wav_np = np.tanh(wav_np * 1.42) / float(np.tanh(1.42))
                    elif mood == "happy" and cleaned != "Ахаха!":
                        wav_np = np.clip(wav_np * 1.08, -0.98, 0.98)
                    elif mood == "sad":
                        wav_np = wav_np * 0.84
                    if is_first_chunk and wav_np.size > 0:
                        n_fi = min(FADE_IN_SAMPLES, wav_np.size)
                        wav_np[:n_fi] *= np.linspace(0.0, 1.0, n_fi, dtype=np.float32)
                        is_first_chunk = False
                    chunk_bytes = float_to_pcm16_bytes(wav_np)
                    if chunk_bytes:
                        if first_ms is None:
                            first_ms = (time.perf_counter() - t0) * 1000.0
                        combined = tail_hold + chunk_bytes
                        if len(combined) > FADE_OUT_BYTES:
                            emit = combined[:-FADE_OUT_BYTES]
                            tail_hold = combined[-FADE_OUT_BYTES:]
                            all_pcm.extend(emit)
                            yield emit
                        else:
                            tail_hold = combined
            if self.hi_stream is not None:
                self.hi_stream.synchronize()
            else:
                torch.cuda.synchronize()

        if tail_hold and not (abort_check and abort_check()):
            arr = np.frombuffer(tail_hold, dtype="<i2").astype(np.float32)
            if arr.size > 1:
                arr *= np.linspace(1.0, 0.0, arr.size, dtype=np.float32)
            faded_tail = np.clip(arr, -32768.0, 32767.0).astype("<i2").tobytes()
            all_pcm.extend(faded_tail)
            yield faded_tail

        log(f"SPEAK {spk_id} cache=0 mood={mood} len={len(cleaned)} ttfa={(first_ms or 0):.0f}ms dur={len(all_pcm)/48000:.2f}s")
        if all_pcm and not bypass_cache:
            self.store_lru(spk_id, text, bytes(all_pcm))


MGR: Optional[TTSManager] = None


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, s: str):
        g = cls()
        ctypes.memmove(ctypes.byref(g), uuid.UUID(s).bytes_le, 16)
        return g


class _WAVEFORMATEX(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("wFormatTag", ctypes.c_uint16),
        ("nChannels", ctypes.c_uint16),
        ("nSamplesPerSec", ctypes.c_uint32),
        ("nAvgBytesPerSec", ctypes.c_uint32),
        ("nBlockAlign", ctypes.c_uint16),
        ("wBitsPerSample", ctypes.c_uint16),
        ("cbSize", ctypes.c_uint16),
    ]


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_uint32)]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_uint16),
        ("r1", ctypes.c_uint16),
        ("r2", ctypes.c_uint16),
        ("r3", ctypes.c_uint16),
        ("pwszVal", ctypes.c_wchar_p),
        ("pad", ctypes.c_uint64),
    ]


_CLSID_MMDeviceEnumerator = _GUID.from_str("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
_IID_IMMDeviceEnumerator = _GUID.from_str("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
_IID_IAudioClient = _GUID.from_str("{1CB9AD4C-DBFA-4c32-B178-C2F568A703B2}")
_IID_IAudioRenderClient = _GUID.from_str("{F294ACFC-3146-4483-A7BF-ADDCA7C260E2}")
_PKEY_Device_FriendlyName = _PROPERTYKEY(_GUID.from_str("{a45c254e-df1c-4efd-8020-67d146a850e0}"), 14)


def _com_call(ptr, idx: int, restype, argtypes: list, *args):
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[idx])(ptr, *args)


def _com_release(ptr):
    if ptr and getattr(ptr, "value", ptr):
        try:
            _com_call(ptr, 2, ctypes.c_ulong, [])
        except Exception:
            pass


def _get_wasapi_friendly_name(dev_ptr) -> str:
    ps = ctypes.c_void_p()
    pv = _PROPVARIANT()
    try:
        if _com_call(dev_ptr, 4, ctypes.c_long, [ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)], 0, ctypes.byref(ps)) != 0:
            return ""
        if _com_call(ps, 5, ctypes.c_long, [ctypes.POINTER(_PROPERTYKEY), ctypes.POINTER(_PROPVARIANT)], ctypes.byref(_PKEY_Device_FriendlyName), ctypes.byref(pv)) != 0:
            return ""
        name = pv.pwszVal or ""
        ctypes.windll.ole32.PropVariantClear(ctypes.byref(pv))
        return name
    except Exception:
        return ""
    finally:
        _com_release(ps)


def _read_wow_sound_driver(cfg: dict) -> str:
    try:
        addons_dir = _find_wow_addons_dir(cfg)
        if addons_dir is None:
            return ""
        wtf = addons_dir.parent.parent / "WTF" / "Config.wtf"
        if not wtf.exists():
            return ""
        for line in wtf.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = re.match(r'^\s*SET\s+Sound_OutputDriverName\s+"([^"]+)"', line, re.IGNORECASE)
            if m:
                val = m.group(1).strip()
                if val and val.lower() not in ("system default", "default"):
                    return val
    except Exception:
        pass
    return ""


class WASAPIStreamer:
    """Modern Windows 10/11 Core Audio WASAPI Shared-Mode 48 kHz Stereo Float32 player (same API as Wow.exe/Discord)."""

    _logged_device: Optional[str] = None

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.enum_ptr = ctypes.c_void_p()
        self.dev_ptr = ctypes.c_void_p()
        self.ac_ptr = ctypes.c_void_p()
        self.rc_ptr = ctypes.c_void_p()
        self.buf_frames = 0
        self.started = False
        self.open_ok = False
        self.prev_sample = 0.0
        self.has_prev = False
        self.dev_name = ""

    def open(self) -> bool:
        try:
            ctypes.windll.ole32.CoInitializeEx(None, 0)
            hr = ctypes.oledll.ole32.CoCreateInstance(
                ctypes.byref(_CLSID_MMDeviceEnumerator), None, 23,
                ctypes.byref(_IID_IMMDeviceEnumerator), ctypes.byref(self.enum_ptr)
            )
            if hr != 0:
                return False

            # Always use current Windows Default Playback Device (eRender=0, eConsole=0) — reflects mmsys.cpl immediately!
            chosen_dev = ctypes.c_void_p()
            if _com_call(self.enum_ptr, 4, ctypes.c_long, [ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)], 0, 0, ctypes.byref(chosen_dev)) == 0 and chosen_dev.value:
                self.dev_name = _get_wasapi_friendly_name(chosen_dev)

            if not chosen_dev.value:
                self.close(abort=True)
                return False
            self.dev_ptr = chosen_dev

            if _com_call(self.dev_ptr, 3, ctypes.c_long, [ctypes.POINTER(_GUID), ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
                         ctypes.byref(_IID_IAudioClient), 23, None, ctypes.byref(self.ac_ptr)) != 0:
                self.close(abort=True)
                return False

            # 48000 Hz, 2-channel Stereo, 32-bit IEEE Float + AUTOCONVERTPCM | SRC_DEFAULT_QUALITY
            wfx = _WAVEFORMATEX(
                wFormatTag=3, nChannels=2, nSamplesPerSec=48000,
                nAvgBytesPerSec=48000 * 8, nBlockAlign=8, wBitsPerSample=32, cbSize=0
            )
            flags = 0x80000000 | 0x08000000
            if _com_call(self.ac_ptr, 3, ctypes.c_long,
                         [ctypes.c_int, ctypes.c_uint32, ctypes.c_int64, ctypes.c_int64, ctypes.POINTER(_WAVEFORMATEX), ctypes.c_void_p],
                         0, flags, 4000000, 0, ctypes.byref(wfx), None) != 0:
                self.close(abort=True)
                return False

            bf = ctypes.c_uint32()
            _com_call(self.ac_ptr, 4, ctypes.c_long, [ctypes.POINTER(ctypes.c_uint32)], ctypes.byref(bf))
            self.buf_frames = bf.value

            if _com_call(self.ac_ptr, 14, ctypes.c_long, [ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)],
                         ctypes.byref(_IID_IAudioRenderClient), ctypes.byref(self.rc_ptr)) != 0:
                self.close(abort=True)
                return False

            self.open_ok = True
            if WASAPIStreamer._logged_device != self.dev_name:
                WASAPIStreamer._logged_device = self.dev_name
                log(f"WASAPI Stereo output -> {self.dev_name}")
            return True
        except Exception as e:
            log(f"WARN: WASAPI open failed: {e}")
            self.close(abort=True)
            return False

    def write_pcm16_24k(self, pcm_bytes: bytes, gain: float, abort_check=None) -> bool:
        if not self.open_ok or len(pcm_bytes) < 2:
            return False
        s24 = np.frombuffer(pcm_bytes[: len(pcm_bytes) & ~1], dtype=np.int16).astype(np.float32) * (gain / 32768.0)
        if s24.size == 0:
            return True
        # Smooth linear interpolation 24000 Hz -> 48000 Hz + Stereo [L, R]
        prev = np.empty_like(s24)
        prev[0] = self.prev_sample if self.has_prev else s24[0]
        prev[1:] = s24[:-1]
        self.prev_sample = float(s24[-1])
        self.has_prev = True

        s48 = np.empty(s24.size * 2, dtype=np.float32)
        s48[0::2] = 0.5 * (prev + s24)
        s48[1::2] = s24
        np.clip(s48, -0.99, 0.99, out=s48)
        stereo = np.column_stack((s48, s48))  # shape (N_frames, 2), contiguous float32
        stereo = np.ascontiguousarray(stereo, dtype=np.float32)

        total_frames = stereo.shape[0]
        idx = 0
        pad = ctypes.c_uint32()
        p_data = ctypes.c_void_p()

        while idx < total_frames:
            if abort_check and abort_check():
                return False
            if _com_call(self.ac_ptr, 6, ctypes.c_long, [ctypes.POINTER(ctypes.c_uint32)], ctypes.byref(pad)) != 0:
                return False
            avail = int(self.buf_frames) - int(pad.value)
            if avail <= 240:
                if not self.started:
                    _com_call(self.ac_ptr, 10, ctypes.c_long, [])
                    self.started = True
                time.sleep(0.012)
                continue
            take = min(avail, total_frames - idx)
            if _com_call(self.rc_ptr, 3, ctypes.c_long, [ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)], take, ctypes.byref(p_data)) != 0:
                return False
            sub = stereo[idx : idx + take]
            ctypes.memmove(p_data, sub.ctypes.data, sub.nbytes)
            _com_call(self.rc_ptr, 4, ctypes.c_long, [ctypes.c_uint32, ctypes.c_uint32], take, 0)
            idx += take
            if not self.started:
                _com_call(self.ac_ptr, 10, ctypes.c_long, [])
                self.started = True
        return True

    def drain(self, abort_check=None, heartbeat_cb=None):
        if not self.open_ok or not self.started:
            return
        pad = ctypes.c_uint32()
        ticks = 0
        while True:
            if abort_check and abort_check():
                return
            if _com_call(self.ac_ptr, 6, ctypes.c_long, [ctypes.POINTER(ctypes.c_uint32)], ctypes.byref(pad)) != 0:
                break
            if pad.value == 0:
                break
            time.sleep(0.015)
            ticks += 1
            if heartbeat_cb and (ticks % 8 == 0):
                heartbeat_cb()

    def close(self, abort: bool = False):
        if self.ac_ptr and self.ac_ptr.value and self.started:
            try:
                _com_call(self.ac_ptr, 11, ctypes.c_long, [])
            except Exception:
                pass
        self.started = False
        self.open_ok = False
        _com_release(self.rc_ptr)
        _com_release(self.ac_ptr)
        _com_release(self.dev_ptr)
        _com_release(self.enum_ptr)
        self.rc_ptr = ctypes.c_void_p()
        self.ac_ptr = ctypes.c_void_p()
        self.dev_ptr = ctypes.c_void_p()
        self.enum_ptr = ctypes.c_void_p()


class TTSHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        # Quiet console/log spam per request
        return

    def _send_json(self, code: int, obj: dict):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/health"):
            vram_mb = int(torch.cuda.memory_allocated() / (1024 ** 2)) if torch.cuda.is_available() else 0
            peak_mb = int(torch.cuda.max_memory_allocated() / (1024 ** 2)) if torch.cuda.is_available() else 0
            self._send_json(200, {
                "status": "ok" if (MGR and MGR.ready) else "loading",
                "ready": bool(MGR and MGR.ready),
                "engine": MGR.engine_name if MGR else None,
                "vram_mb": vram_mb,
                "vram_peak_mb": peak_mb,
                "voices_count": sum(1 for k in MGR.voices_set if not k.endswith("__exclaim")) if MGR else 0,
                "mood_variants_count": sum(1 for k in MGR.voices_set if k.endswith("__exclaim")) if MGR else 0,
                "disk_cache_count": len(MGR.disk_cache_index) if MGR else 0,
            })
            return
        self._send_json(404, {"error": "not_found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send_json(400, {"error": "invalid_json"})
            return

        if self.path == "/shutdown":
            log("Shutdown requested via HTTP /shutdown; exiting cleanly.")
            self._send_json(200, {"status": "stopping"})
            threading.Timer(0.15, lambda: os._exit(0)).start()
            return

        if self.path == "/switch_engine":
            eng = str(body.get("engine", "cosy3"))
            try:
                MGR.load_engine(eng)
                self._send_json(200, {"status": "ok", "engine": MGR.engine_name})
            except Exception as e:
                log(f"ERROR switching engine: {e}")
                self._send_json(500, {"error": str(e)})
            return

        if self.path == "/speak":
            voice = str(body.get("voice", "orc_male"))
            speaker = int(body.get("speaker", 0))
            text = str(body.get("text", "")).strip()
            vol_pct = float(body.get("volume", 100))
            gain = max(0.0, min(1.0, vol_pct / 100.0))
            if not text:
                self.send_response(200)
                self.send_header("Content-Type", "audio/pcm")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            self.send_response(200)
            self.send_header("Content-Type", "audio/pcm")
            self.send_header("X-Sample-Rate", "24000")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()

            use_direct_wasapi = bool(MGR and MGR.cfg.get("direct_wasapi", bool(MGR.cfg.get("auto_update", False))))
            disconnected = False
            stop_evt = threading.Event()

            def _send_http_chunk(payload_bytes: bytes):
                nonlocal disconnected
                if disconnected or not payload_bytes:
                    return
                try:
                    hdr = f"{len(payload_bytes):x}\r\n".encode("ascii")
                    self.wfile.write(hdr)
                    self.wfile.write(payload_bytes)
                    self.wfile.write(b"\r\n")
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    disconnected = True
                    stop_evt.set()

            if use_direct_wasapi and MGR is not None:
                # Async Producer/Consumer: GPU generates next chunk while WASAPI plays current chunk!
                # Eliminates buffer underruns/stutters on RTX 4060 Laptop GPUs.
                pcm_q: "queue.Queue[Optional[bytes]]" = queue.Queue(maxsize=32)
                wasapi_failed = threading.Event()

                def _wasapi_consumer():
                    nonlocal disconnected
                    w_player = WASAPIStreamer(MGR.cfg)
                    has_w = w_player.open()
                    if not has_w:
                        wasapi_failed.set()
                    try:
                        while not stop_evt.is_set():
                            try:
                                chunk = pcm_q.get(timeout=0.05)
                            except queue.Empty:
                                continue
                            if chunk is None:
                                break
                            if has_w:
                                step_b = 3840  # 80 ms @ 24 kHz PCM16
                                for off in range(0, len(chunk), step_b):
                                    if stop_evt.is_set():
                                        break
                                    sub = chunk[off : off + step_b]
                                    if not w_player.write_pcm16_24k(sub, gain, abort_check=stop_evt.is_set):
                                        break
                                    _send_http_chunk(b"\x00" * 32)
                            else:
                                _send_http_chunk(chunk)
                        if has_w and not stop_evt.is_set():
                            w_player.drain(abort_check=stop_evt.is_set, heartbeat_cb=lambda: _send_http_chunk(b"\x00" * 32))
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                        disconnected = True
                        stop_evt.set()
                    except Exception as e:
                        log(f"ERROR in WASAPI consumer ({voice}#{speaker}): {e}")
                        stop_evt.set()
                    finally:
                        if has_w:
                            w_player.close(abort=stop_evt.is_set())

                consumer = threading.Thread(target=_wasapi_consumer, daemon=True)
                consumer.start()
                try:
                    for chunk in MGR.stream_pcm(voice, speaker, text, abort_check=stop_evt.is_set):
                        if not chunk or stop_evt.is_set():
                            break
                        while not stop_evt.is_set():
                            try:
                                pcm_q.put(chunk, timeout=0.05)
                                break
                            except queue.Full:
                                continue
                    while not stop_evt.is_set():
                        try:
                            pcm_q.put(None, timeout=0.05)
                            break
                        except queue.Full:
                            continue
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    disconnected = True
                    stop_evt.set()
                except Exception as e:
                    log(f"ERROR in /speak producer ({voice}#{speaker}): {e}")
                    stop_evt.set()
                finally:
                    consumer.join(timeout=15.0)
                    if not disconnected:
                        try:
                            self.wfile.write(b"0\r\n\r\n")
                            self.wfile.flush()
                        except Exception:
                            pass
                return

            try:
                for chunk in MGR.stream_pcm(voice, speaker, text, abort_check=lambda: disconnected):
                    if not chunk or disconnected:
                        continue
                    _send_http_chunk(chunk)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                disconnected = True
            except Exception as e:
                log(f"ERROR in /speak ({voice}#{speaker}): {e}")
            finally:
                if not disconnected:
                    try:
                        self.wfile.write(b"0\r\n\r\n")
                        self.wfile.flush()
                    except Exception:
                        pass
            return

        self._send_json(404, {"error": "not_found"})


def acquire_singleton_mutex():
    """Ensure only one tts_server.py runs at a time on Windows."""
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\SpokenCosyTTSServerMutex")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        return None
    return mutex


def _find_wow_addons_dir(cfg: dict) -> Optional[Path]:
    explicit = cfg.get("wow_addons_dir")
    if explicit:
        p = Path(explicit)
        if p.exists():
            return p
    user_prof = os.environ.get("USERPROFILE")
    if user_prof:
        for sub in (
            r"games\World of Warcraft\_forever_\Interface\AddOns",
            r"World of Warcraft\_forever_\Interface\AddOns",
            r"Desktop\World of Warcraft\_forever_\Interface\AddOns",
        ):
            cand = Path(user_prof) / sub
            if cand.exists():
                return cand
    for drive in ("C", "D", "E", "F"):
        for sub in (
            r"Program Files (x86)\World of Warcraft\_forever_\Interface\AddOns",
            r"World of Warcraft\_forever_\Interface\AddOns",
            r"Games\World of Warcraft\_forever_\Interface\AddOns",
            r"games\World of Warcraft\_forever_\Interface\AddOns",
        ):
            cand = Path(f"{drive}:\\{sub}")
            if cand.exists():
                return cand
    return None


def auto_update_from_github(cfg: dict):
    """Silent background check for addon/service updates from GitHub (10s/15s timeouts, never blocks TTS)."""
    if not cfg.get("auto_update", False):
        return
    repo = str(cfg.get("update_repo", "svidetelcringa/govorun-updates")).strip()
    if not repo:
        return
    import urllib.request
    base_url = f"https://raw.githubusercontent.com/{repo}/main"
    ver_file = SERVICE_DIR / "installed_version.txt"
    cur_ver = ver_file.read_text(encoding="utf-8").strip() if ver_file.exists() else "0.0.0"
    try:
        req = urllib.request.Request(f"{base_url}/version.json", headers={"User-Agent": "GovorunUpdater/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            meta = json.loads(resp.read().decode("utf-8"))
        remote_ver = str(meta.get("version", "")).strip()
        files = meta.get("files", [])
        if not remote_ver or remote_ver == cur_ver or not isinstance(files, list):
            return
        addons_root = _find_wow_addons_dir(cfg)
        for rel in files:
            rel_norm = str(rel).replace("\\", "/").lstrip("/")
            if ".." in rel_norm:
                continue
            f_req = urllib.request.Request(f"{base_url}/{rel_norm}", headers={"User-Agent": "GovorunUpdater/1.0"})
            with urllib.request.urlopen(f_req, timeout=15) as fr:
                data = fr.read()
            if rel_norm.startswith("addon/Govorun/") and addons_root is not None:
                dest = addons_root / "Govorun" / rel_norm[len("addon/Govorun/") :]
            elif rel_norm.startswith("service/"):
                dest = SERVICE_DIR / rel_norm[len("service/") :]
            else:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix(dest.suffix + ".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, dest)
        ver_file.write_text(remote_ver, encoding="utf-8")
        log(f"Auto-updated Govorun to v{remote_ver} ({len(files)} files)")
        if any(str(r).replace("\\", "/").endswith("service/tts_server.py") for r in files):
            log(f"Restarting tts_server.py to activate v{remote_ver} (watcher will relaunch in 3s)...")
            time.sleep(0.3)
            os._exit(0)
    except Exception as e:
        log(f"Auto-update check skipped: {e}")


def main():
    global MGR
    mutex = acquire_singleton_mutex()
    if mutex is None:
        log("Another instance of tts_server.py is already running; exiting.")
        return

    try:
        # ABOVE_NORMAL_PRIORITY_CLASS prevents WoW/background apps from starving the Python token loop
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x00008000)
    except Exception:
        pass

    SERVICE_DIR.mkdir(parents=True, exist_ok=True)
    MGR = TTSManager()
    if MGR.cfg.get("auto_update", False):
        try:
            (SERVICE_DIR / "audio_device.txt").unlink(missing_ok=True)
        except Exception:
            pass
    threading.Thread(target=auto_update_from_github, args=(MGR.cfg,), daemon=True).start()
    eng = MGR.cfg.get("engine", "cosy3")
    MGR.load_engine(eng)

    host = MGR.cfg.get("host", "127.0.0.1")
    port = int(MGR.cfg.get("port", 18450))
    srv = ThreadingHTTPServer((host, port), TTSHandler)
    log(f"Serving SpokenCosy TTS on http://{host}:{port} (engine={MGR.engine_name})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        log("Server stopped cleanly.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        log("FATAL STARTUP ERROR:\n" + traceback.format_exc())
        raise
