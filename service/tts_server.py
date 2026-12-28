import collections
import ctypes
import gc
import hashlib
import json
import os
os.environ.setdefault("ORT_LOG_SEVERITY_LEVEL", "3")
os.environ["COSY_LIGHT_MODE"] = "1"
import re
import sys
import threading
import time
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
    "cosy3_turbo_first_chunk_hop": 25,
    "cosy3_turbo_n_timesteps": 6,
    "max_lru_items": 1000,
    "auto_update": False,
    "update_repo": "svidetelcringa/govorun-updates",
}

PROFILES = {
    "cosy3": ("cosy3_first_chunk_hop", "cosy3_n_timesteps", 25, 8),
    "cosy3_turbo": ("cosy3_turbo_first_chunk_hop", "cosy3_turbo_n_timesteps", 25, 6),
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
    """Release unused CPU load buffers back to Windows so background RAM stays low."""
    try:
        gc.collect()
        k32 = ctypes.windll.kernel32
        psapi = ctypes.windll.psapi
        h = k32.GetCurrentProcess()
        psapi.EmptyWorkingSet(h)
        k32.SetProcessWorkingSetSize(h, ctypes.c_size_t(-1), ctypes.c_size_t(-1))
    except Exception:
        pass


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig")))
        except Exception as e:
            log(f"WARN: failed reading config.json: {e}")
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
        self.hi_stream = None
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
        return int(self.cfg.get(hk, hd)), int(self.cfg.get(sk, sd))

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
            log(f"Loading Fun-CosyVoice3-0.5B (profile={engine}) from {model_dir} (fp16={fp16})...")
            t0 = time.perf_counter()
            cosy = AutoModel(model_dir=model_dir, fp16=fp16)

            if Path(spk2info_path).exists():
                spks = torch.load(spk2info_path, map_location="cpu", weights_only=False)
                cosy.frontend.spk2info = spks
                self.voices_set = set(spks.keys())
                log(f"Loaded {len(self.voices_set)} baked speakers from {spk2info_path}")
            else:
                self.voices_set = set(cosy.frontend.spk2info.keys())
                log(f"WARN: {spk2info_path} missing; using model spk2info ({len(self.voices_set)} speakers)")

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

            # Pre-capture ALL fixed bucketed Flow DiT CUDA Graphs once at startup (if not using TensorRT)
            if not trt_loaded and torch.cuda.is_available() and hasattr(cosy.model.flow, "decoder") and hasattr(cosy.model.flow.decoder, "prewarm_cuda_graphs"):
                g_dtype = torch.float16 if fp16 else torch.float32
                n_flow_graphs = cosy.model.flow.decoder.prewarm_cuda_graphs(torch.device("cuda"), g_dtype)
                log(f"Pre-captured {n_flow_graphs} bucketed Flow DiT CUDA Graphs (no live captures)")

            # Capture LLM decode CUDA Graph on high-priority stream
            if self.voices_set:
                w_spk = next(iter(self.voices_set))
                mi = cosy.frontend.frontend_zero_shot("Привет, друг! Готов к бою?", "", "", cosy.sample_rate, w_spk)
                ctx = torch.cuda.stream(self.hi_stream) if self.hi_stream is not None else __import__("contextlib").nullcontext()
                with ctx:
                    for _ in cosy.model.tts_stream_fast(**mi, first_chunk_hop=hop, n_timesteps=steps, chunk_scale=1):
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
                    chunk_scale=1,
                ):
                    if abort_check and abort_check():
                        return
                    wav_np = out["tts_speech"].squeeze(0).detach().cpu().numpy()
                    if mood == "shout":
                        wav_np = np.tanh(wav_np.astype(np.float32) * 1.42) / float(np.tanh(1.42))
                    elif mood == "happy" and cleaned != "Ахаха!":
                        wav_np = np.clip(wav_np.astype(np.float32) * 1.08, -0.98, 0.98)
                    elif mood == "sad":
                        wav_np = wav_np.astype(np.float32) * 0.84
                    chunk_bytes = float_to_pcm16_bytes(wav_np)
                    if chunk_bytes:
                        if first_ms is None:
                            first_ms = (time.perf_counter() - t0) * 1000.0
                        all_pcm.extend(chunk_bytes)
                        yield chunk_bytes
            if self.hi_stream is not None:
                self.hi_stream.synchronize()
            else:
                torch.cuda.synchronize()

        log(f"SPEAK {spk_id} cache=0 mood={mood} len={len(cleaned)} ttfa={(first_ms or 0):.0f}ms dur={len(all_pcm)/48000:.2f}s")
        if all_pcm and not bypass_cache:
            self.store_lru(spk_id, text, bytes(all_pcm))


MGR: Optional[TTSManager] = None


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

            disconnected = False
            try:
                for chunk in MGR.stream_pcm(voice, speaker, text):
                    if not chunk:
                        continue
                    hdr = f"{len(chunk):x}\r\n".encode("ascii")
                    self.wfile.write(hdr)
                    self.wfile.write(chunk)
                    self.wfile.write(b"\r\n")
                    self.wfile.flush()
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
    """Silent background check for addon/service updates from GitHub (3s timeout, never blocks TTS)."""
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
        with urllib.request.urlopen(req, timeout=3) as resp:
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
            with urllib.request.urlopen(f_req, timeout=5) as fr:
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
    except Exception as e:
        log(f"Auto-update check skipped: {e}")


def main():
    global MGR
    mutex = acquire_singleton_mutex()
    if mutex is None:
        log("Another instance of tts_server.py is already running; exiting.")
        return

    SERVICE_DIR.mkdir(parents=True, exist_ok=True)
    MGR = TTSManager()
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
