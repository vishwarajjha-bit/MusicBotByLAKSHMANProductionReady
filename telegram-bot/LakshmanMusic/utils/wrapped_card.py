"""
High-Quality Group Music Wrapped Photo Card Renderer, Top 10 Tagged Caption Builder,
& Weekly Auto-Wrapped IST Scheduler Helpers.

- Pure scheduling, Top 10 HTML caption formatting, and Unicode/Indic normalization work
  with ZERO external deps (import-safe without Pillow so unit tests run anywhere).
- `render_wrapped_card_png(...)` lazily imports Pillow (`PIL`) and renders a crisp 1280×760
  Liquid-Glass HD PNG card showing Group Stats, Top Listeners (DJs), and Top Songs.
- Eliminates tofu boxes (□) via:
  1. Broad fancy-Unicode normalization (Math Bold/Italic/Script/Fraktur, Small Caps,
     Circled/Squared/Fullwidth, Tai Viet, Cyrillic/Greek/Cherokee/Canadian lookalikes,
     superscripts/subscripts, ornamental brackets).
  2. Automatic Devanagari & Bengali -> Latin transliteration fallback when the server
     does not have Indic TTF fonts installed (preserving native Indic scripts whenever
     an Indic font IS present).
  3. Per-character Pillow glyph-coverage verification against `.notdef` before drawing.
"""

from __future__ import annotations

import datetime
import html
import io
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

WEEKDAY_NAMES: Tuple[str, ...] = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)

WEEKDAY_SHORT: Tuple[str, ...] = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

IST_OFFSET = datetime.timedelta(hours=5, minutes=30)
IST_TZ = datetime.timezone(IST_OFFSET, name="IST")

# Preset IST times offered in the Owner Weekly Auto-Wrapped panel: (hour_24, minute)
WRAPPED_TIME_PRESETS_IST: Tuple[Tuple[int, int], ...] = (
    (9, 0),    # 09:00 AM
    (12, 0),   # 12:00 PM
    (18, 0),   # 06:00 PM
    (20, 0),   # 08:00 PM
    (20, 30),  # 08:30 PM
    (21, 0),   # 09:00 PM
    (22, 0),   # 10:00 PM
    (23, 0),   # 11:00 PM
)

_FANCY_CHAR_MAP: Dict[str, str] = {
    # Small Caps & Latin Extended small-caps
    "ᴀ": "A", "ʙ": "B", "ᴄ": "C", "ᴅ": "D", "ᴇ": "E", "ғ": "F", "ꜰ": "F",
    "ɢ": "G", "ʜ": "H", "ɪ": "I", "ᴊ": "J", "ᴋ": "K", "ʟ": "L", "ᴍ": "M",
    "ɴ": "N", "ᴏ": "O", "ᴘ": "P", "ǫ": "Q", "ꞯ": "Q", "ʀ": "R", "ꜱ": "S",
    "ᴛ": "T", "ᴜ": "U", "ᴠ": "V", "ᴡ": "W", "ʏ": "Y", "ᴢ": "Z",
    "ᴁ": "AE", "ᴃ": "B", "ᴆ": "D", "ᴌ": "L", "ᴎ": "N", "ᴐ": "O", "ᴚ": "R",
    "Ɪ": "I", "Ʞ": "K", "Ʇ": "T", "Ʝ": "J", "Ꭓ": "X", "ꝺ": "d", "ꝼ": "f",
    # Superscript / Subscript / IPA / Phonetic lookalikes
    "ᵃ": "a", "ᵇ": "b", "ᶜ": "c", "ᵈ": "d", "ᵉ": "e", "ᶠ": "f", "ᵍ": "g",
    "ʰ": "h", "ⁱ": "i", "ʲ": "j", "ᵏ": "k", "ˡ": "l", "ᵐ": "m", "ⁿ": "n",
    "ᵒ": "o", "ᵖ": "p", "ʳ": "r", "ˢ": "s", "ᵗ": "t", "ᵘ": "u", "ᵛ": "v",
    "ʷ": "w", "ˣ": "x", "ʸ": "y", "ᶻ": "z",
    "ᴬ": "A", "ᴮ": "B", "ᴰ": "D", "ᴱ": "E", "ᴳ": "G", "ᴴ": "H", "ᴵ": "I",
    "ᴶ": "J", "ᴷ": "K", "ᴸ": "L", "ᴹ": "M", "ᴺ": "N", "ᴼ": "O", "ᴾ": "P",
    "ᴿ": "R", "ᵀ": "T", "ᵁ": "U", "ⱽ": "V", "ᵂ": "W",
    "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5", "⁶": "6",
    "⁷": "7", "⁸": "8", "⁹": "9",
    "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4", "₅": "5", "₆": "6",
    "₇": "7", "₈": "8", "₉": "9",
    "ɐ": "a", "ɓ": "b", "ɔ": "c", "ɖ": "d", "ɘ": "e", "ə": "e", "ɛ": "e",
    "ɟ": "f", "ɠ": "g", "ɦ": "h", "ɨ": "i", "ʝ": "j", "ʞ": "k", "ɭ": "l",
    "ɱ": "m", "ɲ": "n", "ɵ": "o", "ɾ": "r", "ʂ": "s", "ʈ": "t", "ʉ": "u",
    "ʋ": "v", "ʍ": "w", "ʎ": "y", "ʐ": "z", "ℎ": "h",
    # Stylized Greek & Latin lookalikes
    "Α": "A", "Β": "B", "Ε": "E", "Ζ": "Z", "Η": "H", "Ι": "I", "Κ": "K",
    "Μ": "M", "Ν": "N", "Ο": "O", "Ρ": "P", "Τ": "T", "Υ": "Y", "Χ": "X",
    "Δ": "A", "Λ": "A", "Π": "N", "Σ": "E", "Φ": "O", "Ω": "O",
    "α": "a", "β": "B", "γ": "y", "δ": "d", "ε": "e", "ζ": "z", "η": "n",
    "θ": "o", "ι": "i", "κ": "k", "λ": "l", "μ": "u", "ν": "v", "ο": "o",
    "π": "n", "ρ": "p", "σ": "o", "ς": "c", "τ": "t", "υ": "u", "φ": "o",
    "χ": "x", "ψ": "y", "ω": "w",
    # Cyrillic lookalikes (common in Telegram stylish name generators)
    "А": "A", "В": "B", "С": "C", "Е": "E", "Ё": "E", "Н": "H", "І": "I",
    "Ј": "J", "К": "K", "М": "M", "О": "O", "Р": "P", "Ѕ": "S", "Т": "T",
    "Х": "X", "У": "Y", "З": "3", "Б": "B", "Г": "G", "Д": "D", "Ж": "J",
    "И": "N", "Й": "N", "Л": "L", "П": "P", "Ф": "F", "Ц": "C", "Ч": "4",
    "Ш": "W", "Щ": "W", "Ь": "b", "Ы": "bI", "Э": "E", "Ю": "O", "Я": "R",
    "а": "a", "в": "b", "с": "c", "е": "e", "ё": "e", "є": "e", "н": "h",
    "і": "i", "ј": "j", "к": "k", "м": "m", "о": "o", "р": "p", "ѕ": "s",
    "т": "t", "х": "x", "у": "y", "з": "3", "б": "b", "г": "r", "д": "d",
    "ж": "j", "и": "n", "й": "n", "л": "l", "п": "n", "ф": "o", "ц": "u",
    "ч": "y", "ш": "w", "щ": "w", "ь": "b", "ы": "bi", "э": "e", "ю": "o",
    "я": "r", "ң": "n", "ҡ": "k", "ө": "o", "ү": "y", "һ": "h", "җ": "j",
    # Tai Viet & companion stylish font letters (viral in Telegram names: ꪹꪖꫝꪊꪶ -> rahul, ꪖꪜꪱ -> avi)
    "ꪖ": "a", "ꪉ": "g", "ꪊ": "u", "ꪋ": "c", "ꪌ": "c", "ꪍ": "c", "ꪎ": "s",
    "ꪏ": "s", "ꪐ": "n", "ꪑ": "m", "ꪒ": "d", "ꪓ": "d", "ꪔ": "t", "ꪕ": "t",
    "ꪗ": "y", "ꪘ": "n", "ꪙ": "n", "ꪚ": "b", "ꪛ": "b", "ꪜ": "v", "ꪝ": "v",
    "ꪞ": "f", "ꪟ": "f", "ꪠ": "p", "ꪡ": "p", "ꪢ": "m", "ꪣ": "m", "ꪤ": "y",
    "ꪥ": "y", "ꪦ": "r", "ꪧ": "r", "ꪨ": "l", "ꪩ": "l", "ꪪ": "w", "ꪫ": "v",
    "ꪬ": "h", "ꪭ": "h", "ꪮ": "o", "ꪯ": "o", "ꪰ": "a", "ꪱ": "i", "ꪲ": "i",
    "ꪳ": "u", "ꪴ": "u", "ꪵ": "e", "ꪶ": "l", "ꪷ": "o", "ꪸ": "i", "ꪹ": "r",
    "ꪺ": "u", "ꪻ": "t", "ꪼ": "a", "ꪽ": "n", "ꪾ": "a", "꪿": "", "ꫀ": "e",
    "ꪀ": "n", "꫁": "", "ꫂ": "", "ꫛ": "k", "ꫜ": "n", "ꫝ": "h", "꫞": "", "꫟": "",
    "ᦔ": "d", "ᠻ": "f", "ᧁ": "g", "᭙": "w", "᥊": "x", "ᥴ": "c", "꠹": "j",
    "ƙ": "k", "క": "s", "ƺ": "z", "ꪇ": "q", "ꪂ": "k", "ꪃ": "k",
    # Cherokee lookalike alphabet (popular in fancy font generators)
    "Ꭺ": "A", "Ᏼ": "B", "Ꮯ": "C", "Ꭰ": "D", "Ꭼ": "E", "Ꮐ": "G", "Ꮋ": "H",
    "Ꭵ": "i", "Ꮰ": "J", "Ꮶ": "K", "Ꮮ": "L", "Ꮇ": "M", "Ꮑ": "N", "Ꮻ": "O",
    "Ꮲ": "P", "Ꮔ": "Q", "Ꭱ": "R", "Ꮪ": "S", "Ꭲ": "T", "Ꮜ": "U", "Ꮩ": "V",
    "Ꮤ": "W", "Ꮭ": "L", "Ꭹ": "Y", "Ꮓ": "Z", "Ꮷ": "J", "Ꮟ": "S", "Ꮦ": "T",
    "Ꮺ": "W", "Ᏸ": "B", "Ᏺ": "Y", "ᏸ": "E",
    # Canadian Aboriginal Syllabics lookalikes
    "ᗩ": "A", "ᗷ": "B", "ᑕ": "C", "ᗪ": "D", "ᗴ": "E", "ᖴ": "F", "ᘜ": "G",
    "ᕼ": "H", "ᒍ": "J", "ᛕ": "K", "ᒪ": "L", "ᗰ": "M", "ᑎ": "N", "ᑭ": "P",
    "ᑫ": "Q", "ᖇ": "R", "Տ": "S", "ᑌ": "U", "ᐯ": "V", "ᗯ": "W", "᙭": "X",
    "ᘔ": "Z", "ᕮ": "E", "ᕷ": "V", "ᕽ": "X", "ᖯ": "b", "ᘐ": "D", "ᘓ": "S",
    "ᘗ": "N", "ᘘ": "M", "ᘙ": "W", "ᘛ": "E", "ᘝ": "O", "ᘞ": "C", "ᘟ": "R",
    "ᖽ": "X", "ᖾ": "D", "ᖿ": "R", "ᕈ": "P", "ᕉ": "P", "ᕊ": "B", "ᕋ": "R",
    # Other special Latin / Script / Blackboard / Fraktur letters
    "ƶ": "z", "ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "ß": "ss", "đ": "d",
    "Đ": "D", "ħ": "h", "Ħ": "H", "ı": "i", "İ": "I", "ŋ": "n", "œ": "oe",
    "Œ": "OE", "æ": "ae", "Æ": "AE", "ƒ": "f", "ƛ": "A", "ℓ": "l", "℘": "P",
    "ℑ": "I", "ℜ": "R", "ℨ": "Z", "ℭ": "C", "ℌ": "H", "ℬ": "B", "ℰ": "E",
    "ℱ": "F", "ℋ": "H", "ℐ": "I", "ℒ": "L", "ℳ": "M", "ℛ": "R", "ℯ": "e",
    "ℊ": "g", "ℴ": "o", "ℂ": "C", "ℍ": "H", "ℕ": "N", "ℙ": "P", "ℚ": "Q",
    "ℝ": "R", "ℤ": "Z", "ⱥ": "a", "Ⱥ": "A", "ⱦ": "t", "Ⱦ": "T", "ɇ": "e",
    "Ɇ": "E", "ɍ": "r", "Ɍ": "R", "ɏ": "y", "Ɏ": "Y", "ⱨ": "h", "Ⱨ": "H",
    "ⱪ": "k", "Ⱪ": "K", "ⱬ": "z", "Ⱬ": "Z", "ⱴ": "v", "ⱳ": "w", "Ⱳ": "W",
    # Decorative separators, ornamental brackets & symbols -> ASCII or stripped
    "•": " ", "·": " ", "‧": " ", "∙": " ", "⋅": " ", "丨": " ", "｜": "|",
    "ー": "-", "—": "-", "–": "-", "−": "-", "…": "...", "™": "", "®": "",
    "©": "", "°": "", "×": "x", "★": "", "☆": "", "✦": "", "✧": "", "✿": "",
    "❀": "", "❁": "", "❂": "", "❃": "", "❄": "", "❅": "", "❆": "", "⚡": "",
    "🔥": "", "👑": "", "✨": "", "💫": "", "🖤": "", "❤️": "", "♡": "",
    "♥": "", "❥": "", "❣": "", "ღ": "", "ツ": "", "シ": "", "ッ": "", "彡": "",
    "『": "", "』": "", "「": "", "」": "", "【": "", "】": "", "《": "", "》": "",
    "〈": "", "〉": "", "〔": "", "〕": "", "〖": "", "〗": "", "⦅": "", "⦆": "",
    "〘": "", "〙": "", "꧁": "", "꧂": "", "𓆩": "", "𓆪": "", "ᥫ": "", "᭡": "",
    "༄": "", "࿐": "", "〆": "", "乡": "", "々": "", "么": "", "۝": "", "۞": "",
    "꒰": "", "꒱": "", "⌜": "", "⌝": "", "⌞": "", "⌟": "", "⋆": "", "˚": "",
    "₊": "", "❖": "", "◈": "", "◇": "", "◆": "", "»": "", "«": "", "›": "",
    "‹": "", "卍": "", "卐": "", "⚡": "",
}

for _i in range(26):
    _up = chr(ord("A") + _i)
    _lo = chr(ord("a") + _i)
    _FANCY_CHAR_MAP[chr(0x24B6 + _i)] = _up  # Ⓐ-Ⓩ
    _FANCY_CHAR_MAP[chr(0x24D0 + _i)] = _lo  # ⓐ-ⓩ
    _FANCY_CHAR_MAP[chr(0x1F130 + _i)] = _up  # 🄰-🅉
    _FANCY_CHAR_MAP[chr(0x1F150 + _i)] = _up  # 🅐-🅩
    _FANCY_CHAR_MAP[chr(0x1F170 + _i)] = _up  # 🅰-🆉
    _FANCY_CHAR_MAP[chr(0x1F1E6 + _i)] = _up  # Regional indicator letters
    _FANCY_CHAR_MAP[chr(0x249C + _i)] = _lo   # ⒜-⒵ parenthesized latin

for _d in range(1, 10):
    _FANCY_CHAR_MAP[chr(0x245F + _d)] = str(_d)
_FANCY_CHAR_MAP[chr(0x24EA)] = "0"

# Devanagari -> Latin (Hinglish) transliteration tables (used only when server lacks Indic TTF)
_DEVA_VOWELS: Dict[str, str] = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ॲ": "a", "ऑ": "o",
}
_DEVA_CONSONANTS: Dict[str, str] = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "ny",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n", "ऩ": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ऱ": "r", "ल": "l", "ळ": "l", "व": "v",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
    "क़": "q", "ख़": "kh", "ग़": "gh", "ज़": "z", "ड़": "r", "ढ़": "rh", "फ़": "f",
}
_DEVA_MATRAS: Dict[str, str] = {
    "ा": "a", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॅ": "e", "ॉ": "o",
}
_DEVA_MODS: Dict[str, str] = {
    "ं": "n", "ँ": "n", "ः": "h", "़": "", "।": ".", "॥": ".",
    "०": "0", "१": "1", "२": "2", "३": "3", "४": "4",
    "५": "5", "६": "6", "७": "7", "८": "8", "९": "9",
}

# Bengali -> Latin (Banglish) transliteration tables
_BENG_VOWELS: Dict[str, str] = {
    "অ": "o", "আ": "a", "ই": "i", "ঈ": "ee", "উ": "u", "ঊ": "oo",
    "ঋ": "ri", "এ": "e", "ঐ": "oi", "ও": "o", "ঔ": "ou",
}
_BENG_CONSONANTS: Dict[str, str] = {
    "ক": "k", "খ": "kh", "গ": "g", "ঘ": "gh", "ঙ": "ng",
    "চ": "ch", "ছ": "chh", "জ": "j", "ঝ": "jh", "ঞ": "n",
    "ট": "t", "ঠ": "th", "ড": "d", "ঢ": "dh", "ণ": "n",
    "ত": "t", "থ": "th", "দ": "d", "ধ": "dh", "ন": "n",
    "প": "p", "ফ": "ph", "ব": "b", "ভ": "bh", "ম": "m",
    "য": "j", "র": "r", "ল": "l", "শ": "sh", "ষ": "sh", "স": "s",
    "হ": "h", "ড়": "r", "ঢ়": "rh", "য়": "y", "ৎ": "t",
}
_BENG_MATRAS: Dict[str, str] = {
    "া": "a", "ি": "i", "ী": "ee", "ু": "u", "ূ": "oo", "ৃ": "ri",
    "ে": "e", "ৈ": "oi", "ো": "o", "ৌ": "ou",
}
_BENG_MODS: Dict[str, str] = {
    "ং": "ng", "ঁ": "n", "ঃ": "h", "়": "", "।": ".",
    "০": "0", "১": "1", "২": "2", "৩": "3", "৪": "4",
    "৫": "5", "৬": "6", "৭": "7", "৮": "8", "৯": "9",
}

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_MULTI_SPACE_RE = re.compile(r"\s+")
_INVISIBLE_OR_PUA_RE = re.compile(
    r"[\u0000-\u001F\u007F-\u009F\uE000-\uF8FF\uFFFD\u200B-\u200F\u202A-\u202E\u2060-\u206F\uFEFF]"
)


def _is_devanagari_char(ch: str) -> bool:
    cp = ord(ch)
    return 0x0900 <= cp <= 0x097F


def _is_bengali_char(ch: str) -> bool:
    cp = ord(ch)
    return 0x0980 <= cp <= 0x09FF


def _is_other_world_script_char(ch: str) -> bool:
    """True for real non-Latin world scripts (South Asian, Arabic/Urdu, Thai, CJK, etc.)."""
    cp = ord(ch)
    return (
        0x0A00 <= cp <= 0x0DFF  # Gurmukhi, Gujarati, Odia, Tamil, Telugu, Kannada, Malayalam, Sinhala
        or 0x0590 <= cp <= 0x06FF  # Hebrew, Arabic, Urdu, Persian
        or 0x0750 <= cp <= 0x077F
        or 0x08A0 <= cp <= 0x08FF
        or 0x0E00 <= cp <= 0x0EFF  # Thai, Lao
        or 0x1000 <= cp <= 0x109F  # Myanmar
        or 0x1780 <= cp <= 0x17FF  # Khmer
        or 0x3040 <= cp <= 0x30FF  # Japanese Hiragana/Katakana
        or 0xAC00 <= cp <= 0xD7AF  # Korean Hangul
        or 0x4E00 <= cp <= 0x9FFF  # CJK Unified Ideographs
        or cp in (0x200C, 0x200D)  # ZWNJ / ZWJ for Indic & Arabic shaping
    )


def _is_indic_char(ch: str) -> bool:
    return _is_devanagari_char(ch) or _is_bengali_char(ch)


def _has_devanagari(text: str) -> bool:
    return any(_is_devanagari_char(c) for c in text)


def _has_bengali(text: str) -> bool:
    return any(_is_bengali_char(c) for c in text)


def _transliterate_script_chunk(
    text: str,
    vowels: Dict[str, str],
    consonants: Dict[str, str],
    matras: Dict[str, str],
    mods: Dict[str, str],
    virama: str,
    inherent_vowel: str = "a",
) -> str:
    out: List[str] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        # Handle consonant + nukta pair if present
        if i + 1 < n and text[i + 1] in ("़", "়"):
            pair = ch + text[i + 1]
            if pair in consonants:
                ch = pair
                i += 1
        if ch in consonants:
            base = consonants[ch]
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt == virama:
                out.append(base)
                i += 2
                continue
            if nxt in matras:
                out.append(base + matras[nxt])
                i += 2
                continue
            # Suppress schwa at word end (e.g. राहुल -> Rahul, सौरभ -> Saurabh)
            is_word_end = (i + 1 >= n) or (not (nxt in consonants or nxt in vowels or nxt in mods or nxt == virama))
            out.append(base if is_word_end else base + inherent_vowel)
            i += 1
            continue
        if ch in vowels:
            out.append(vowels[ch])
        elif ch in matras:
            out.append(matras[ch])
        elif ch in mods:
            out.append(mods[ch])
        elif ch == virama:
            pass
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def transliterate_indic_to_latin(text: str, *, deva: bool = True, beng: bool = True) -> str:
    """Convert Devanagari and/or Bengali characters to readable Latin (Hinglish/Banglish)."""
    res = text
    if deva and _has_devanagari(res):
        res = _transliterate_script_chunk(
            res, _DEVA_VOWELS, _DEVA_CONSONANTS, _DEVA_MATRAS, _DEVA_MODS, "्", "a"
        )
    if beng and _has_bengali(res):
        res = _transliterate_script_chunk(
            res, _BENG_VOWELS, _BENG_CONSONANTS, _BENG_MATRAS, _BENG_MODS, "্", "o"
        )
    return res


def normalize_display_name_for_image(
    raw: str,
    max_len: int = 26,
    fallback: str = "Listener",
    *,
    allow_deva: bool = True,
    allow_beng: bool = True,
    allow_world_scripts: bool = True,
    ascii_ellipsis: bool = False,
) -> str:
    """
    Convert Telegram user/group/track names (including Mathematical Bold/Script/Fraktur,
    Small Caps, Circled/Squared letters, Fullwidth, Tai Viet, Cyrillic/Greek/Cherokee/
    Canadian lookalikes, HTML tags, emojis) into clean, font-renderable text.

    - Preserves Devanagari, Bengali, and all real world scripts (Tamil, Telugu, Punjabi,
      Gujarati, Malayalam, Kannada, Odia, Arabic/Urdu, Thai, Japanese, Korean, Chinese)
      when corresponding fonts are available.
    - When a server lacks Indic TTF fonts (`allow_deva=False` or `allow_beng=False`),
      automatically transliterates Indic text into readable Hinglish/Banglish instead
      of rendering tofu boxes (□).
    """
    if not raw:
        return fallback

    cleaned = html.unescape(_HTML_TAG_RE.sub("", str(raw)))
    cleaned = _INVISIBLE_OR_PUA_RE.sub("", cleaned)

    if not allow_deva or not allow_beng:
        cleaned = transliterate_indic_to_latin(cleaned, deva=not allow_deva, beng=not allow_beng)

    out_chars: List[str] = []

    for ch in cleaned:
        if allow_deva and _is_devanagari_char(ch):
            out_chars.append(ch)
            continue
        if allow_beng and _is_bengali_char(ch):
            out_chars.append(ch)
            continue
        if allow_world_scripts and _is_other_world_script_char(ch):
            out_chars.append(ch)
            continue

        mapped = _FANCY_CHAR_MAP.get(ch)
        if mapped is not None:
            out_chars.append(mapped)
            continue

        decomposed = unicodedata.normalize("NFKD", ch)
        for d in decomposed:
            if allow_deva and _is_devanagari_char(d):
                out_chars.append(d)
                continue
            if allow_beng and _is_bengali_char(d):
                out_chars.append(d)
                continue
            if allow_world_scripts and _is_other_world_script_char(d):
                out_chars.append(d)
                continue
            mapped_d = _FANCY_CHAR_MAP.get(d)
            if mapped_d is not None:
                out_chars.append(mapped_d)
                continue
            cat = unicodedata.category(d)
            if cat.startswith(("M", "C")):
                continue
            cp = ord(d)
            if 0x20 <= cp <= 0x7E:
                out_chars.append(d)
            elif d in ("’", "‘"):
                out_chars.append("'")
            elif d in ("“", "”"):
                out_chars.append('"')

    result = _MULTI_SPACE_RE.sub(" ", "".join(out_chars)).strip(" -_|•·:;,.")
    if not result:
        return fallback
    if len(result) > max_len:
        if ascii_ellipsis and max_len >= 4:
            result = result[: max(1, max_len - 3)].rstrip() + "..."
        else:
            result = result[: max(1, max_len - 1)].rstrip() + "…"
    return result


def sanitize_caption_display_name(raw: str, max_len: int = 26, fallback: str = "Listener") -> str:
    """
    Sanitize a Telegram user/group name for HTML captions (keeping readable Unicode
    while removing control chars, PUA boxes, lone surrogates, HTML tags & newlines).
    """
    if not raw:
        return fallback
    text = html.unescape(_HTML_TAG_RE.sub("", str(raw)))
    text = _INVISIBLE_OR_PUA_RE.sub("", text)
    # Remove lone surrogates if any
    text = "".join(ch for ch in text if not (0xD800 <= ord(ch) <= 0xDFFF))
    text = _MULTI_SPACE_RE.sub(" ", text).strip()
    if not text:
        return fallback
    if len(text) > max_len:
        text = text[: max(1, max_len - 1)].rstrip() + "…"
    return text


def _is_anonymous_placeholder_name(raw: str) -> bool:
    low = (raw or "").strip().lower()
    return (
        not low
        or "anonymous admin" in low
        or "ᴀɴᴏɴʏᴍᴏᴜs ᴀᴅᴍɪɴ" in low
        or low == "anonymous"
    )


def _extract_real_listeners(recap: Dict[str, Any], limit: int = 10) -> List[Dict[str, Any]]:
    """Return top listeners with real Telegram user accounts (never 'Anonymous Admin')."""
    cleaned: List[Dict[str, Any]] = []
    for row in list(recap.get("top_listeners") or []):
        uid = int(row.get("user_id") or 0)
        raw_name = str(row.get("name") or "").strip()
        # Skip legacy rows with no real user ID at all (user_id == 0)
        if uid <= 0:
            if _is_anonymous_placeholder_name(raw_name) or bool(row.get("is_anonymous")):
                continue
        if _is_anonymous_placeholder_name(raw_name):
            raw_name = f"User {uid}" if uid > 0 else "Listener"
        cleaned.append(
            {
                **row,
                "user_id": uid,
                "name": raw_name,
                "is_anonymous": False,
            }
        )
        if len(cleaned) >= limit:
            break
    return cleaned


def format_wrapped_caption_html(
    group_title: str,
    recap: Dict[str, Any],
    period_label: str = "Last 7 Days",
    *,
    auto_post: bool = False,
    now_utc: Optional[datetime.datetime] = None,
) -> str:
    """
    Build a crystal-clear HTML photo caption placed directly beneath the Wrapped PNG card,
    including a numbered 1–10 list of Top Listeners with clickable Telegram user tags
    (`tg://user?id=...`) and total songs played. Strictly fits Telegram's 1024-char limit.
    """
    now_local = get_now_ist(now_utc)
    safe_group = html.escape(sanitize_caption_display_name(group_title, max_len=36, fallback="Music Group"))
    total_plays = int(recap.get("total_plays") or 0)
    unique_songs = int(recap.get("unique_songs") or recap.get("unique_tracks") or 0)
    unique_listeners = int(recap.get("unique_listeners") or 0)
    airtime = _format_airtime_short(
        int(recap.get("total_duration_sec") or recap.get("total_duration_seconds") or 0)
    )

    badge = "📅 <b>Weekly Auto-Wrapped</b>" if auto_post else "✨ <b>Group Music Wrapped</b>"
    date_tag = now_local.strftime("%d %b %Y")

    header_lines = [
        f"{badge} — <b>{safe_group}</b>",
        f"🗓 <b>Period:</b> {html.escape(period_label)} ({date_tag})",
        f"📊 <b>{total_plays}</b> Songs  •  <b>{unique_songs}</b> Unique  •  <b>{unique_listeners}</b> Listeners  •  ⏱ <b>{airtime}</b>",
    ]

    top_listeners = _extract_real_listeners(recap, limit=10)

    def _build_with_name_limit(name_limit: int) -> str:
        lines = list(header_lines)
        lines.append("")
        if not top_listeners:
            lines.append("🏆 <b>Top 10 Listeners:</b>")
            lines.append("<i>No songs played in this period yet — use /play!</i>")
        else:
            count = len(top_listeners)
            lines.append(f"🏆 <b>Top {count} Listeners (Total Songs):</b>")
            for idx, row in enumerate(top_listeners, start=1):
                plays = int(row.get("plays") or 0)
                unit = "song" if plays == 1 else "songs"
                uid = int(row.get("user_id") or 0)
                raw_name = str(row.get("name") or (f"User {uid}" if uid > 0 else "Listener"))
                clean_name = html.escape(
                    sanitize_caption_display_name(
                        raw_name,
                        max_len=name_limit,
                        fallback=f"User {uid}" if uid > 0 else "Listener",
                    )
                )
                if uid > 0:
                    mention = f'<a href="tg://user?id={uid}">{clean_name}</a>'
                else:
                    mention = f"<b>{clean_name}</b>"
                lines.append(f"{idx}. {mention} — <b>{plays} {unit}</b>")
        return "\n".join(lines)

    for limit in (26, 20, 14, 10):
        caption = _build_with_name_limit(limit)
        if len(caption) <= 1020:
            return caption

    # Ultimate guard if group name + 10 huge user IDs somehow still exceed 1020
    return _build_with_name_limit(8)[:1020]


# ---------------------------------------------------------------------------
# IST Clock & Weekly Auto-Wrapped Schedule Helpers
# ---------------------------------------------------------------------------

def get_now_ist(now_utc: Optional[datetime.datetime] = None) -> datetime.datetime:
    """Return current time in India Standard Time (UTC+05:30)."""
    now = now_utc or datetime.datetime.now(datetime.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=datetime.timezone.utc)
    return now.astimezone(IST_TZ)


def current_iso_week_key(dt_utc: Optional[datetime.datetime] = None) -> str:
    """Return an ISO week identifier like `2026-W49` in UTC."""
    now = dt_utc or datetime.datetime.now(datetime.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=datetime.timezone.utc)
    iso = now.isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


def current_iso_week_key_ist(dt_utc: Optional[datetime.datetime] = None) -> str:
    """Return an ISO week identifier like `2026-W49` in IST (UTC+05:30)."""
    now_local = get_now_ist(dt_utc)
    iso = now_local.isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


def format_ist_time_12h(hour_ist: int, minute_ist: int) -> str:
    """Format `(hour_ist, minute_ist)` as `08:30 PM`."""
    h = int(hour_ist) % 24
    m = int(minute_ist) % 60
    ampm = "AM" if h < 12 else "PM"
    h12 = h % 12
    if h12 == 0:
        h12 = 12
    return f"{h12:02d}:{m:02d} {ampm}"


def shift_ist_time(hour_ist: int, minute_ist: int, delta_minutes: int) -> Tuple[int, int]:
    """Shift an IST `(hour, minute)` pair by `delta_minutes`, wrapping cleanly over 24h."""
    total = (int(hour_ist) % 24) * 60 + (int(minute_ist) % 60) + int(delta_minutes)
    total %= 1440
    return total // 60, total % 60


def compute_next_wrapped_run_ist(
    weekday: int,
    hour_ist: int,
    minute_ist: int,
    now_utc: Optional[datetime.datetime] = None,
) -> datetime.datetime:
    """Compute the next scheduled Weekly Auto-Wrapped datetime in IST."""
    now_local = get_now_ist(now_utc)
    target_day = int(weekday) % 7
    h = int(hour_ist) % 24
    m = int(minute_ist) % 60

    days_ahead = (target_day - now_local.weekday()) % 7
    candidate = now_local.replace(hour=h, minute=m, second=0, microsecond=0) + datetime.timedelta(
        days=days_ahead
    )
    if candidate <= now_local:
        candidate += datetime.timedelta(days=7)
    return candidate


def format_clock_status_lines(now_utc: Optional[datetime.datetime] = None) -> Dict[str, str]:
    """Return human-readable live date & time fields for the Owner Scheduler health header."""
    utc_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
    if utc_now.tzinfo is None:
        utc_now = utc_now.replace(tzinfo=datetime.timezone.utc)
    ist_now = utc_now.astimezone(IST_TZ)
    return {
        "ist_date": ist_now.strftime("%A, %d %b %Y"),
        "ist_time": ist_now.strftime("%I:%M:%S %p IST"),
        "utc_full": utc_now.strftime("%d %b %Y %H:%M:%S UTC"),
    }


def should_run_weekly_wrapped(
    schedule: Dict[str, Any],
    now_utc: Optional[datetime.datetime] = None,
) -> bool:
    """
    Pure predicate deciding whether the weekly auto-wrapped job should fire right now.

    Supports both:
    - IST precision schedule (`hour_ist` + `minute_ist`, evaluated in UTC+05:30)
    - Legacy UTC schedule (`hour_utc` only, for backwards compatibility)
    """
    if not schedule or not schedule.get("enabled"):
        return False
    now = now_utc or datetime.datetime.now(datetime.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=datetime.timezone.utc)

    target_day = int(schedule.get("weekday", schedule.get("day_of_week", 6))) % 7

    if "hour_ist" in schedule or "minute_ist" in schedule:
        now_local = now.astimezone(IST_TZ)
        target_hour = int(schedule.get("hour_ist", 20)) % 24
        target_min = int(schedule.get("minute_ist", 30)) % 60
        if now_local.weekday() != target_day:
            return False
        if (now_local.hour, now_local.minute) < (target_hour, target_min):
            return False
        week_key = current_iso_week_key_ist(now)
        if str(schedule.get("last_sent_week") or "") == week_key:
            return False
        return True

    # Legacy UTC-only schedule fallback
    target_hour_utc = int(schedule.get("hour_utc", 15)) % 24
    if now.weekday() != target_day:
        return False
    if now.hour < target_hour_utc:
        return False
    week_key = current_iso_week_key(now)
    if str(schedule.get("last_sent_week") or "") == week_key:
        return False
    return True


def _format_airtime_short(seconds: int) -> str:
    sec = max(0, int(seconds or 0))
    hours, rem = divmod(sec, 3600)
    mins = rem // 60
    if hours > 0:
        return f"{hours}h {mins}m"
    if mins > 0:
        return f"{mins}m"
    return f"{sec}s"


def _find_font_path(candidates: List[str]) -> Optional[str]:
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _load_fonts(ImageFont) -> Dict[str, Any]:
    assets_dir = Path(__file__).resolve().parents[1] / "assets"

    # Prefer full-coverage system Unicode fonts first so punctuation/diacritics never render as boxes
    bold_path = _find_font_path(
        [
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
            str(assets_dir / "font.ttf"),
            str(assets_dir / "font3.ttf"),
        ]
    )
    reg_path = _find_font_path(
        [
            "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
            str(assets_dir / "font2.ttf"),
            str(assets_dir / "cfont.ttf"),
            str(assets_dir / "font.ttf"),
        ]
    )
    real_deva_path = _find_font_path(
        [
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
            "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        ]
    )
    real_beng_path = _find_font_path(
        [
            "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf",
            "/usr/share/fonts/truetype/lohit-bengali/Lohit-Bengali.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        ]
    )

    def _mk(path: Optional[str], size: int):
        if path:
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
        return ImageFont.load_default()

    return {
        "title": _mk(bold_path, 40),
        "subtitle": _mk(reg_path, 19),
        "kpi_val": _mk(bold_path, 34),
        "kpi_lbl": _mk(reg_path, 16),
        "section": _mk(bold_path, 21),
        "row_bold": _mk(bold_path, 20),
        "row_reg": _mk(reg_path, 18),
        "row_meta": _mk(bold_path, 18),
        "footer": _mk(reg_path, 16),
        "deva_21": _mk(real_deva_path or reg_path, 21),
        "deva_34": _mk(real_deva_path or bold_path, 34),
        "beng_21": _mk(real_beng_path or reg_path, 21),
        "beng_34": _mk(real_beng_path or bold_path, 34),
        "has_deva": bool(real_deva_path),
        "has_beng": bool(real_beng_path),
    }


def _pick_script_font(fonts: Dict[str, Any], text: str, large: bool = False):
    if fonts.get("has_beng") and _has_bengali(text):
        return fonts["beng_34" if large else "beng_21"]
    if fonts.get("has_deva") and _has_devanagari(text):
        return fonts["deva_34" if large else "deva_21"]
    return fonts["title" if large else "row_bold"]


def _filter_renderable_for_font(text: str, font: Any, fallback: str = "") -> str:
    """
    Verify every character against the Pillow font's `.notdef` glyph mask so NO tofu box (□)
    can ever be painted onto the PNG, even on minimal Linux servers.
    """
    if not text:
        return fallback
    getmask = getattr(font, "getmask", None)
    if not callable(getmask):
        return text
    try:
        notdef_mask = bytes(getmask("\uFFFF"))
        notdef_size = getmask("\uFFFF").size
    except Exception:
        return text

    kept: List[str] = []
    for ch in text:
        if ch.isspace() or 0x20 <= ord(ch) <= 0x7E:
            kept.append(ch)
            continue
        try:
            m = getmask(ch)
            if m.size == notdef_size and bytes(m) == notdef_mask:
                continue
            kept.append(ch)
        except Exception:
            continue

    cleaned = _MULTI_SPACE_RE.sub(" ", "".join(kept)).strip()
    return cleaned or fallback


def render_wrapped_card_png(
    group_title: str,
    recap: Dict[str, Any],
    period_label: str = "Last 7 Days",
    bot_name: str = "Ondine Music",
) -> Optional[bytes]:
    """
    Render a crisp 1280×760 Liquid-Glass HD PNG Group Music Wrapped photo card.
    Returns PNG bytes, or None if Pillow is not installed in the current environment.
    """
    try:
        from PIL import Image, ImageDraw, ImageFilter, ImageFont
    except ImportError:
        return None

    from LakshmanMusic.utils.multilingual_text import (
        draw_multilingual_text,
        ensure_fonts_for_text_sync,
        has_dedicated_font_for_script,
        truncate_multilingual_text,
    )

    W, H = 1280, 760
    img = Image.new("RGBA", (W, H), (8, 12, 22, 255))

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.ellipse((-120, -140, 560, 480), fill=(14, 165, 233, 62))
    gdraw.ellipse((760, -100, 1420, 520), fill=(139, 92, 246, 56))
    gdraw.ellipse((320, 420, 1020, 920), fill=(6, 182, 212, 42))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=90))
    img = Image.alpha_composite(img, glow)

    # Pre-ensure native Noto fonts for EVERY world script appearing on this card
    top_listeners: List[Dict[str, Any]] = _extract_real_listeners(recap, limit=5)
    top_songs: List[Dict[str, Any]] = list(recap.get("top_songs") or [])[:5]
    all_card_text = " ".join(
        [str(group_title or "")]
        + [str(r.get("name") or "") for r in top_listeners]
        + [str(r.get("title") or "") for r in top_songs]
    )
    ensure_fonts_for_text_sync(all_card_text, weight="bold")

    fonts = _load_fonts(ImageFont)
    has_deva = bool(fonts.get("has_deva")) or has_dedicated_font_for_script("devanagari", "bold")
    has_beng = bool(fonts.get("has_beng")) or has_dedicated_font_for_script("bengali", "bold")

    # Composite translucent glass panels via dedicated overlay so RGBA alpha never washes out
    panels = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(panels, "RGBA")
    pdraw.rounded_rectangle(
        (24, 24, W - 24, H - 24),
        radius=30,
        fill=(15, 23, 42, 168),
        outline=(148, 163, 184, 52),
        width=2,
    )
    pdraw.rounded_rectangle(
        (W - 265, 52, W - 56, 98),
        radius=22,
        fill=(56, 189, 248, 36),
        outline=(56, 189, 248, 130),
        width=2,
    )
    card_w = 276
    gap = 20
    start_x = 58
    kpis_accents = [
        (56, 189, 248, 255),
        (167, 139, 250, 255),
        (52, 211, 153, 255),
        (251, 191, 36, 255),
    ]
    for idx, accent in enumerate(kpis_accents):
        x0 = start_x + idx * (card_w + gap)
        x1 = x0 + card_w
        pdraw.rounded_rectangle(
            (x0, 146, x1, 236),
            radius=20,
            fill=(30, 41, 59, 175),
            outline=(148, 163, 184, 48),
            width=1,
        )
        pdraw.rounded_rectangle((x0 + 16, 164, x0 + 22, 218), radius=3, fill=accent)

    for box in ((58, 262, 628, 682), (652, 262, 1222, 682)):
        pdraw.rounded_rectangle(
            box,
            radius=24,
            fill=(15, 23, 42, 195),
            outline=(148, 163, 184, 48),
            width=1,
        )
    img = Image.alpha_composite(img, panels)

    # Row sub-cards overlay
    rows_overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rdraw = ImageDraw.Draw(rows_overlay, "RGBA")
    rank_colors = [
        (250, 204, 21, 255),
        (203, 213, 225, 255),
        (251, 146, 60, 255),
        (56, 189, 248, 255),
        (167, 139, 250, 255),
    ]
    for i in range(len(top_listeners)):
        ry = 342 + i * 64
        rcol = rank_colors[min(i, len(rank_colors) - 1)]
        rdraw.rounded_rectangle(
            (84, ry, 602, ry + 52),
            radius=14,
            fill=(30, 41, 59, 155),
            outline=(148, 163, 184, 32),
            width=1,
        )
        rdraw.rounded_rectangle((96, ry + 10, 134, ry + 42), radius=10, fill=rcol)
    for i in range(len(top_songs)):
        ry = 342 + i * 64
        rdraw.rounded_rectangle(
            (678, ry, 1196, ry + 52),
            radius=14,
            fill=(30, 41, 59, 155),
            outline=(148, 163, 184, 32),
            width=1,
        )
        rdraw.rounded_rectangle((690, ry + 10, 728, ry + 42), radius=10, fill=(51, 65, 85, 255))
    img = Image.alpha_composite(img, rows_overlay)

    # Text layer (true alpha-composited crisp multilingual typography)
    text_overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(text_overlay, "RGBA")

    safe_group = normalize_display_name_for_image(
        group_title,
        max_len=40,
        fallback="Music Group",
        allow_deva=has_deva,
        allow_beng=has_beng,
        allow_world_scripts=True,
        ascii_ellipsis=True,
    )
    safe_bot = normalize_display_name_for_image(
        bot_name,
        max_len=24,
        fallback="Ondine Music",
        allow_deva=False,
        allow_beng=False,
        allow_world_scripts=False,
        ascii_ellipsis=True,
    )
    safe_period = normalize_display_name_for_image(
        period_label,
        max_len=20,
        fallback="Last 7 Days",
        allow_deva=False,
        allow_beng=False,
        allow_world_scripts=False,
        ascii_ellipsis=True,
    )

    draw.text((W - 160, 75), safe_period.upper(), font=fonts["row_meta"], fill=(125, 211, 252, 255), anchor="mm")
    draw.text((58, 50), "GROUP MUSIC WRAPPED", font=fonts["kpi_lbl"], fill=(56, 189, 248, 255))
    safe_group_fit = truncate_multilingual_text(draw, safe_group, size=36, max_width=920, weight="bold")
    draw_multilingual_text(
        draw,
        (58, 76),
        safe_group_fit or "Music Group",
        size=36,
        fill=(248, 250, 252, 255),
        weight="bold",
    )

    total_plays = int(recap.get("total_plays") or 0)
    unique_tracks = int(recap.get("unique_songs") or recap.get("unique_tracks") or 0)
    unique_listeners = int(recap.get("unique_listeners") or 0)
    airtime = _format_airtime_short(
        int(recap.get("total_duration_sec") or recap.get("total_duration_seconds") or 0)
    )

    kpis = [
        ("TOTAL SONGS", str(total_plays)),
        ("UNIQUE TRACKS", str(unique_tracks)),
        ("ACTIVE LISTENERS", str(unique_listeners)),
        ("VC AIRTIME", airtime),
    ]
    for idx, (lbl, val) in enumerate(kpis):
        x0 = start_x + idx * (card_w + gap)
        draw.text((x0 + 36, 162), lbl, font=fonts["kpi_lbl"], fill=(148, 163, 184, 255))
        draw.text((x0 + 36, 186), val, font=fonts["kpi_val"], fill=(248, 250, 252, 255))

    draw.text((84, 286), "TOP 5 LISTENERS (TOP 10 BELOW)", font=fonts["section"], fill=(56, 189, 248, 255))
    draw.line((84, 322, 602, 322), fill=(148, 163, 184, 48), width=1)

    if not top_listeners:
        draw.text(
            (343, 495),
            "No listener data yet - use /play!",
            font=fonts["row_reg"],
            fill=(148, 163, 184, 220),
            anchor="mm",
        )
    else:
        for i, row in enumerate(top_listeners):
            ry = 342 + i * 64
            rcol = rank_colors[min(i, len(rank_colors) - 1)]
            draw.text((115, ry + 26), f"#{i + 1}", font=fonts["row_meta"], fill=(15, 23, 42, 255), anchor="mm")

            uid = int(row.get("user_id") or 0)
            raw_name = str(row.get("name") or (f"User {uid}" if uid > 0 else "Listener"))
            display_name = normalize_display_name_for_image(
                raw_name,
                max_len=30,
                fallback=f"User {uid}" if uid > 0 else "Listener",
                allow_deva=has_deva,
                allow_beng=has_beng,
                allow_world_scripts=True,
                ascii_ellipsis=True,
            )
            display_fit = truncate_multilingual_text(draw, display_name, size=20, max_width=330, weight="bold")
            plays = int(row.get("plays") or 0)
            unit = "song" if plays == 1 else "songs"

            draw_multilingual_text(
                draw,
                (148, ry + 14),
                display_fit or "Listener",
                size=20,
                fill=(248, 250, 252, 255),
                weight="bold",
            )
            draw.text(
                (588, ry + 26),
                f"{plays} {unit}",
                font=fonts["row_meta"],
                fill=rcol,
                anchor="rm",
            )

    draw.text((678, 286), "TOP 5 MOST PLAYED SONGS", font=fonts["section"], fill=(167, 139, 250, 255))
    draw.line((678, 322, 1196, 322), fill=(148, 163, 184, 48), width=1)

    if not top_songs:
        draw.text(
            (937, 495),
            "No songs played in this period yet",
            font=fonts["row_reg"],
            fill=(148, 163, 184, 220),
            anchor="mm",
        )
    else:
        for i, row in enumerate(top_songs):
            ry = 342 + i * 64
            rcol = rank_colors[min(i, len(rank_colors) - 1)]
            draw.text((709, ry + 26), f"{i + 1}", font=fonts["row_meta"], fill=rcol, anchor="mm")

            song_title = normalize_display_name_for_image(
                str(row.get("title") or "Unknown Track"),
                max_len=34,
                fallback="Unknown Track",
                allow_deva=has_deva,
                allow_beng=has_beng,
                allow_world_scripts=True,
                ascii_ellipsis=True,
            )
            song_fit = truncate_multilingual_text(draw, song_title, size=20, max_width=380, weight="bold")
            plays = int(row.get("plays") or 0)
            draw_multilingual_text(
                draw,
                (742, ry + 14),
                song_fit or "Unknown Track",
                size=20,
                fill=(248, 250, 252, 255),
                weight="bold",
            )
            draw.text(
                (1182, ry + 26),
                f"{plays}x",
                font=fonts["row_meta"],
                fill=(196, 181, 253, 255),
                anchor="rm",
            )

    generated_str = get_now_ist().strftime("%d %b %Y | %I:%M %p IST")
    draw.text(
        (58, 706),
        f"Powered by {safe_bot}  |  Group Music Wrapped",
        font=fonts["footer"],
        fill=(148, 163, 184, 215),
    )
    draw.text(
        (W - 58, 706),
        generated_str,
        font=fonts["footer"],
        fill=(148, 163, 184, 215),
        anchor="ra",
    )

    img = Image.alpha_composite(img, text_overlay)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    return buf.getvalue()
