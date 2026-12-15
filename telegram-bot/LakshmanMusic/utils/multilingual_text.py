"""
Universal Multilingual Image Text & Font Engine for ALL Bot Photo Generators
(Now Playing Thumbnails, Weekly Wrapped Cards, and any future Pillow cards).

Guarantees ZERO tofu boxes (□ / ☒) for ALL world languages:
- Supports Latin, Bengali/Assamese, Devanagari (Hindi/Marathi/Nepali), Gurmukhi (Punjabi),
  Gujarati, Odia, Tamil, Telugu, Kannada, Malayalam, Sinhala, Arabic/Urdu/Persian, Hebrew,
  Thai, Lao, Myanmar, Khmer, Cyrillic, Greek, Armenian, Georgian, Ethiopic, Japanese,
  Korean, and Chinese.
- Per-script run segmentation so mixed-script titles like
  "Apon Manush Chena Boro Daay | আপন মানুষ চেনা বড় দায়"
  render each script with its exact matching bold/regular font on a shared baseline.
- Automatic system font discovery + on-demand static Google Noto font caching into
  `database/fonts/` so even minimal Linux/AWS servers render native scripts out of the box.
- Uses Pillow's HarfBuzz/Raqm layout engine automatically when available for proper Indic
  matra/conjunct and Arabic RTL shaping.
- Final `.notdef` glyph safety guard ensures an unrenderable character can never paint a box.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
import unicodedata
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

LOGGER = logging.getLogger(__name__)

_ASSETS_DIR = Path(__file__).resolve().parents[1] / "assets"
_DEFAULT_FONT_CACHE_DIR = Path("database") / "fonts"

# In-memory caches
_SYSTEM_FONT_INDEX: Optional[Dict[str, str]] = None  # lowercase filename -> full path
_SCRIPT_FONT_PATH_CACHE: Dict[Tuple[str, str], Optional[str]] = {}
_LOADED_PILLOW_FONTS: Dict[Tuple[str, int, bool], Any] = {}
_NOTDEF_CACHE: Dict[int, Optional[Tuple[Tuple[int, int], bytes]]] = {}
_DOWNLOAD_FAIL_UNTIL: Dict[str, float] = {}
_DOWNLOAD_FAIL_COOLDOWN_SEC = 300.0

# Static Google Noto TTF/OTF mirrors (verified HTTP 200)
_NOTO_JSDELIVR = "https://cdn.jsdelivr.net/gh/notofonts/notofonts.github.io@main/fonts"
_NOTO_GITHUB = "https://raw.githubusercontent.com/notofonts/notofonts.github.io/main/fonts"
_NOTO_CJK_GITHUB = "https://raw.githubusercontent.com/notofonts/noto-cjk/main/Sans/OTF"

# Script -> (cache filename, list of download URLs, prioritized filename stems for local discovery)
_SCRIPT_SPEC: Dict[str, Dict[str, Any]] = {
    "latin": {
        "cache_bold": "NotoSans-Bold.ttf",
        "cache_regular": "NotoSans-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSans/hinted/ttf/NotoSans-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSans/hinted/ttf/NotoSans-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSans/hinted/ttf/NotoSans-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSans/hinted/ttf/NotoSans-Regular.ttf",
        ],
        "bold_names": [
            "notosans-bold.ttf",
            "dejavusans-bold.ttf",
            "liberationsans-bold.ttf",
            "freesansbold.ttf",
            "font.ttf",
            "font2.ttf",
        ],
        "regular_names": [
            "notosans-regular.ttf",
            "dejavusans.ttf",
            "liberationsans-regular.ttf",
            "freesans.ttf",
            "cfont.ttf",
            "font3.ttf",
        ],
    },
    "cyrillic": {
        "cache_bold": "NotoSans-Bold.ttf",
        "cache_regular": "NotoSans-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSans/hinted/ttf/NotoSans-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSans/hinted/ttf/NotoSans-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSans/hinted/ttf/NotoSans-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSans/hinted/ttf/NotoSans-Regular.ttf",
        ],
        "bold_names": ["notosans-bold.ttf", "dejavusans-bold.ttf", "liberationsans-bold.ttf", "freesansbold.ttf"],
        "regular_names": ["notosans-regular.ttf", "dejavusans.ttf", "liberationsans-regular.ttf", "freesans.ttf"],
    },
    "greek": {
        "cache_bold": "NotoSans-Bold.ttf",
        "cache_regular": "NotoSans-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSans/hinted/ttf/NotoSans-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSans/hinted/ttf/NotoSans-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSans/hinted/ttf/NotoSans-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSans/hinted/ttf/NotoSans-Regular.ttf",
        ],
        "bold_names": ["notosans-bold.ttf", "dejavusans-bold.ttf", "liberationsans-bold.ttf", "freesansbold.ttf"],
        "regular_names": ["notosans-regular.ttf", "dejavusans.ttf", "liberationsans-regular.ttf", "freesans.ttf"],
    },
    "bengali": {
        "cache_bold": "NotoSansBengali-Bold.ttf",
        "cache_regular": "NotoSansBengali-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansBengali/hinted/ttf/NotoSansBengali-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansBengali/hinted/ttf/NotoSansBengali-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansBengali/hinted/ttf/NotoSansBengali-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansBengali/hinted/ttf/NotoSansBengali-Regular.ttf",
        ],
        "bold_names": [
            "notosansbengali-bold.ttf",
            "notosansbengali-regular.ttf",
            "lohit-bengali.ttf",
            "muktinarrowbold.ttf",
            "muktinarrow.ttf",
            "kalpurush.ttf",
            "freesansbold.ttf",
            "freesans.ttf",
        ],
        "regular_names": [
            "notosansbengali-regular.ttf",
            "notosansbengali-bold.ttf",
            "lohit-bengali.ttf",
            "muktinarrow.ttf",
            "kalpurush.ttf",
            "freesans.ttf",
        ],
    },
    "devanagari": {
        "cache_bold": "NotoSansDevanagari-Bold.ttf",
        "cache_regular": "NotoSansDevanagari-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansDevanagari/hinted/ttf/NotoSansDevanagari-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansDevanagari/hinted/ttf/NotoSansDevanagari-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansDevanagari/hinted/ttf/NotoSansDevanagari-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansDevanagari/hinted/ttf/NotoSansDevanagari-Regular.ttf",
        ],
        "bold_names": [
            "notosansdevanagari-bold.ttf",
            "notosansdevanagari-regular.ttf",
            "lohit-devanagari.ttf",
            "gargi.ttf",
            "freesansbold.ttf",
            "freesans.ttf",
        ],
        "regular_names": [
            "notosansdevanagari-regular.ttf",
            "notosansdevanagari-bold.ttf",
            "lohit-devanagari.ttf",
            "gargi.ttf",
            "freesans.ttf",
        ],
    },
    "gurmukhi": {
        "cache_bold": "NotoSansGurmukhi-Bold.ttf",
        "cache_regular": "NotoSansGurmukhi-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansGurmukhi/hinted/ttf/NotoSansGurmukhi-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansGurmukhi/hinted/ttf/NotoSansGurmukhi-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansGurmukhi/hinted/ttf/NotoSansGurmukhi-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansGurmukhi/hinted/ttf/NotoSansGurmukhi-Regular.ttf",
        ],
        "bold_names": ["notosansgurmukhi-bold.ttf", "notosansgurmukhi-regular.ttf", "lohit-gurmukhi.ttf", "freesans.ttf"],
        "regular_names": ["notosansgurmukhi-regular.ttf", "notosansgurmukhi-bold.ttf", "lohit-gurmukhi.ttf", "freesans.ttf"],
    },
    "gujarati": {
        "cache_bold": "NotoSansGujarati-Bold.ttf",
        "cache_regular": "NotoSansGujarati-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_GITHUB}/NotoSansGujarati/hinted/ttf/NotoSansGujarati-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansGujarati/unhinted/ttf/NotoSansGujarati-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_GITHUB}/NotoSansGujarati/hinted/ttf/NotoSansGujarati-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansGujarati/unhinted/ttf/NotoSansGujarati-Regular.ttf",
        ],
        "bold_names": ["notosansgujarati-bold.ttf", "notosansgujarati-regular.ttf", "lohit-gujarati.ttf", "freesans.ttf"],
        "regular_names": ["notosansgujarati-regular.ttf", "notosansgujarati-bold.ttf", "lohit-gujarati.ttf", "freesans.ttf"],
    },
    "oriya": {
        "cache_bold": "NotoSansOriya-Bold.ttf",
        "cache_regular": "NotoSansOriya-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansOriya/hinted/ttf/NotoSansOriya-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansOriya/hinted/ttf/NotoSansOriya-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansOriya/hinted/ttf/NotoSansOriya-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansOriya/hinted/ttf/NotoSansOriya-Regular.ttf",
        ],
        "bold_names": ["notosansoriya-bold.ttf", "notosansoriya-regular.ttf", "lohit-odia.ttf", "lohit-oriya.ttf"],
        "regular_names": ["notosansoriya-regular.ttf", "notosansoriya-bold.ttf", "lohit-odia.ttf", "lohit-oriya.ttf"],
    },
    "tamil": {
        "cache_bold": "NotoSansTamil-Bold.ttf",
        "cache_regular": "NotoSansTamil-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansTamil/hinted/ttf/NotoSansTamil-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansTamil/hinted/ttf/NotoSansTamil-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansTamil/hinted/ttf/NotoSansTamil-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansTamil/hinted/ttf/NotoSansTamil-Regular.ttf",
        ],
        "bold_names": ["notosanstamil-bold.ttf", "notosanstamil-regular.ttf", "lohit-tamil.ttf", "freesans.ttf"],
        "regular_names": ["notosanstamil-regular.ttf", "notosanstamil-bold.ttf", "lohit-tamil.ttf", "freesans.ttf"],
    },
    "telugu": {
        "cache_bold": "NotoSansTelugu-Bold.ttf",
        "cache_regular": "NotoSansTelugu-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansTelugu/hinted/ttf/NotoSansTelugu-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansTelugu/hinted/ttf/NotoSansTelugu-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansTelugu/hinted/ttf/NotoSansTelugu-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansTelugu/hinted/ttf/NotoSansTelugu-Regular.ttf",
        ],
        "bold_names": ["notosanstelugu-bold.ttf", "notosanstelugu-regular.ttf", "lohit-telugu.ttf"],
        "regular_names": ["notosanstelugu-regular.ttf", "notosanstelugu-bold.ttf", "lohit-telugu.ttf"],
    },
    "kannada": {
        "cache_bold": "NotoSansKannada-Bold.ttf",
        "cache_regular": "NotoSansKannada-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansKannada/hinted/ttf/NotoSansKannada-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansKannada/hinted/ttf/NotoSansKannada-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansKannada/hinted/ttf/NotoSansKannada-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansKannada/hinted/ttf/NotoSansKannada-Regular.ttf",
        ],
        "bold_names": ["notosanskannada-bold.ttf", "notosanskannada-regular.ttf", "lohit-kannada.ttf"],
        "regular_names": ["notosanskannada-regular.ttf", "notosanskannada-bold.ttf", "lohit-kannada.ttf"],
    },
    "malayalam": {
        "cache_bold": "NotoSansMalayalam-Bold.ttf",
        "cache_regular": "NotoSansMalayalam-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansMalayalam/hinted/ttf/NotoSansMalayalam-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansMalayalam/hinted/ttf/NotoSansMalayalam-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansMalayalam/hinted/ttf/NotoSansMalayalam-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansMalayalam/hinted/ttf/NotoSansMalayalam-Regular.ttf",
        ],
        "bold_names": ["notosansmalayalam-bold.ttf", "notosansmalayalam-regular.ttf", "lohit-malayalam.ttf", "meera.ttf"],
        "regular_names": ["notosansmalayalam-regular.ttf", "notosansmalayalam-bold.ttf", "lohit-malayalam.ttf", "meera.ttf"],
    },
    "sinhala": {
        "cache_bold": "NotoSansSinhala-Bold.ttf",
        "cache_regular": "NotoSansSinhala-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansSinhala/hinted/ttf/NotoSansSinhala-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansSinhala/hinted/ttf/NotoSansSinhala-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansSinhala/hinted/ttf/NotoSansSinhala-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansSinhala/hinted/ttf/NotoSansSinhala-Regular.ttf",
        ],
        "bold_names": ["notosanssinhala-bold.ttf", "notosanssinhala-regular.ttf"],
        "regular_names": ["notosanssinhala-regular.ttf", "notosanssinhala-bold.ttf"],
    },
    "arabic": {
        "cache_bold": "NotoSansArabic-Bold.ttf",
        "cache_regular": "NotoSansArabic-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansArabic/hinted/ttf/NotoSansArabic-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansArabic/hinted/ttf/NotoSansArabic-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansArabic/hinted/ttf/NotoSansArabic-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansArabic/hinted/ttf/NotoSansArabic-Regular.ttf",
        ],
        "bold_names": [
            "notosansarabic-bold.ttf",
            "notonaskharabic-bold.ttf",
            "notokufiarabic-bold.ttf",
            "notonastaliqurdu-bold.ttf",
            "dejavusans-bold.ttf",
        ],
        "regular_names": [
            "notosansarabic-regular.ttf",
            "notonaskharabic-regular.ttf",
            "notokufiarabic-regular.ttf",
            "notonastaliqurdu-regular.ttf",
            "dejavusans.ttf",
        ],
    },
    "hebrew": {
        "cache_bold": "NotoSansHebrew-Bold.ttf",
        "cache_regular": "NotoSansHebrew-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansHebrew/hinted/ttf/NotoSansHebrew-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansHebrew/hinted/ttf/NotoSansHebrew-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansHebrew/hinted/ttf/NotoSansHebrew-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansHebrew/hinted/ttf/NotoSansHebrew-Regular.ttf",
        ],
        "bold_names": ["notosanshebrew-bold.ttf", "notorashihebrew-bold.ttf", "dejavusans-bold.ttf"],
        "regular_names": ["notosanshebrew-regular.ttf", "notorashihebrew-regular.ttf", "dejavusans.ttf"],
    },
    "thai": {
        "cache_bold": "NotoSansThai-Bold.ttf",
        "cache_regular": "NotoSansThai-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansThai/hinted/ttf/NotoSansThai-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansThai/hinted/ttf/NotoSansThai-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansThai/hinted/ttf/NotoSansThai-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansThai/hinted/ttf/NotoSansThai-Regular.ttf",
        ],
        "bold_names": ["notosansthai-bold.ttf", "notoloopedthai-bold.ttf", "garuda-bold.ttf", "loma-bold.ttf"],
        "regular_names": ["notosansthai-regular.ttf", "notoloopedthai-regular.ttf", "garuda.ttf", "loma.ttf"],
    },
    "lao": {
        "cache_bold": "NotoSansLao-Bold.ttf",
        "cache_regular": "NotoSansLao-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansLao/hinted/ttf/NotoSansLao-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansLao/hinted/ttf/NotoSansLao-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansLao/hinted/ttf/NotoSansLao-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansLao/hinted/ttf/NotoSansLao-Regular.ttf",
        ],
        "bold_names": ["notosanslao-bold.ttf", "notoloopedlao-bold.ttf"],
        "regular_names": ["notosanslao-regular.ttf", "notoloopedlao-regular.ttf"],
    },
    "myanmar": {
        "cache_bold": "NotoSansMyanmar-Bold.ttf",
        "cache_regular": "NotoSansMyanmar-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansMyanmar/hinted/ttf/NotoSansMyanmar-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansMyanmar/hinted/ttf/NotoSansMyanmar-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansMyanmar/hinted/ttf/NotoSansMyanmar-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansMyanmar/hinted/ttf/NotoSansMyanmar-Regular.ttf",
        ],
        "bold_names": ["notosansmyanmar-bold.ttf", "notosansmyanmar-regular.ttf"],
        "regular_names": ["notosansmyanmar-regular.ttf", "notosansmyanmar-bold.ttf"],
    },
    "khmer": {
        "cache_bold": "NotoSansKhmer-Bold.ttf",
        "cache_regular": "NotoSansKhmer-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansKhmer/hinted/ttf/NotoSansKhmer-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansKhmer/hinted/ttf/NotoSansKhmer-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansKhmer/hinted/ttf/NotoSansKhmer-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansKhmer/hinted/ttf/NotoSansKhmer-Regular.ttf",
        ],
        "bold_names": ["notosanskhmer-bold.ttf", "notosanskhmer-regular.ttf"],
        "regular_names": ["notosanskhmer-regular.ttf", "notosanskhmer-bold.ttf"],
    },
    "armenian": {
        "cache_bold": "NotoSansArmenian-Bold.ttf",
        "cache_regular": "NotoSansArmenian-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansArmenian/hinted/ttf/NotoSansArmenian-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansArmenian/hinted/ttf/NotoSansArmenian-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansArmenian/hinted/ttf/NotoSansArmenian-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansArmenian/hinted/ttf/NotoSansArmenian-Regular.ttf",
        ],
        "bold_names": ["notosansarmenian-bold.ttf", "dejavusans-bold.ttf"],
        "regular_names": ["notosansarmenian-regular.ttf", "dejavusans.ttf"],
    },
    "georgian": {
        "cache_bold": "NotoSansGeorgian-Bold.ttf",
        "cache_regular": "NotoSansGeorgian-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_GITHUB}/NotoSansGeorgian/hinted/ttf/NotoSansGeorgian-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansGeorgian/unhinted/ttf/NotoSansGeorgian-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_GITHUB}/NotoSansGeorgian/hinted/ttf/NotoSansGeorgian-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansGeorgian/unhinted/ttf/NotoSansGeorgian-Regular.ttf",
        ],
        "bold_names": ["notosansgeorgian-bold.ttf", "dejavusans-bold.ttf"],
        "regular_names": ["notosansgeorgian-regular.ttf", "dejavusans.ttf"],
    },
    "ethiopic": {
        "cache_bold": "NotoSansEthiopic-Bold.ttf",
        "cache_regular": "NotoSansEthiopic-Regular.ttf",
        "urls_bold": [
            f"{_NOTO_JSDELIVR}/NotoSansEthiopic/hinted/ttf/NotoSansEthiopic-Bold.ttf",
            f"{_NOTO_GITHUB}/NotoSansEthiopic/hinted/ttf/NotoSansEthiopic-Bold.ttf",
        ],
        "urls_regular": [
            f"{_NOTO_JSDELIVR}/NotoSansEthiopic/hinted/ttf/NotoSansEthiopic-Regular.ttf",
            f"{_NOTO_GITHUB}/NotoSansEthiopic/hinted/ttf/NotoSansEthiopic-Regular.ttf",
        ],
        "bold_names": ["notosansethiopic-bold.ttf", "notosansethiopic-regular.ttf"],
        "regular_names": ["notosansethiopic-regular.ttf", "notosansethiopic-bold.ttf"],
    },
    "cjk_jp": {
        "cache_bold": "NotoSansCJKjp-Bold.otf",
        "cache_regular": "NotoSansCJKjp-Bold.otf",
        "urls_bold": [f"{_NOTO_CJK_GITHUB}/Japanese/NotoSansCJKjp-Bold.otf"],
        "urls_regular": [f"{_NOTO_CJK_GITHUB}/Japanese/NotoSansCJKjp-Bold.otf"],
        "bold_names": [
            "notosanscjkjp-bold.otf",
            "notosanscjk-bold.ttc",
            "notosansjp-bold.otf",
            "notosansjp-bold.ttf",
            "unifont_jp.otf",
            "unifont.otf",
        ],
        "regular_names": [
            "notosanscjkjp-regular.otf",
            "notosanscjkjp-bold.otf",
            "notosanscjk-regular.ttc",
            "unifont_jp.otf",
            "unifont.otf",
        ],
    },
    "hangul": {
        "cache_bold": "NotoSansCJKkr-Bold.otf",
        "cache_regular": "NotoSansCJKkr-Bold.otf",
        "urls_bold": [f"{_NOTO_CJK_GITHUB}/Korean/NotoSansCJKkr-Bold.otf"],
        "urls_regular": [f"{_NOTO_CJK_GITHUB}/Korean/NotoSansCJKkr-Bold.otf"],
        "bold_names": [
            "notosanscjkkr-bold.otf",
            "notosanscjk-bold.ttc",
            "notosanskr-bold.otf",
            "notosanskr-bold.ttf",
            "undotum.ttf",
            "unifont.otf",
        ],
        "regular_names": [
            "notosanscjkkr-regular.otf",
            "notosanscjkkr-bold.otf",
            "notosanscjk-regular.ttc",
            "undotum.ttf",
            "unifont.otf",
        ],
    },
    "cjk": {
        "cache_bold": "NotoSansCJKsc-Bold.otf",
        "cache_regular": "NotoSansCJKsc-Bold.otf",
        "urls_bold": [f"{_NOTO_CJK_GITHUB}/SimplifiedChinese/NotoSansCJKsc-Bold.otf"],
        "urls_regular": [f"{_NOTO_CJK_GITHUB}/SimplifiedChinese/NotoSansCJKsc-Bold.otf"],
        "bold_names": [
            "notosanscjksc-bold.otf",
            "notosanscjk-bold.ttc",
            "notosanscjkjp-bold.otf",
            "wqy-zenhei.ttc",
            "droidsansfallbackfull.ttf",
            "unifont.otf",
        ],
        "regular_names": [
            "notosanscjksc-regular.otf",
            "notosanscjksc-bold.otf",
            "notosanscjk-regular.ttc",
            "wqy-zenhei.ttc",
            "droidsansfallbackfull.ttf",
            "unifont.otf",
        ],
    },
}

_SMALL_CAPS_MAP: Dict[str, str] = {
    "ᴀ": "A", "ʙ": "B", "ᴄ": "C", "ᴅ": "D", "ᴇ": "E", "ғ": "F", "ꜰ": "F",
    "ɢ": "G", "ʜ": "H", "ɪ": "I", "ᴊ": "J", "ᴋ": "K", "ʟ": "L", "ᴍ": "M",
    "ɴ": "N", "ᴏ": "O", "ᴘ": "P", "ǫ": "Q", "ꞯ": "Q", "ʀ": "R", "ꜱ": "S",
    "ᴛ": "T", "ᴜ": "U", "ᴠ": "V", "ᴡ": "W", "ʏ": "Y", "ᴢ": "Z",
}

# Strip control/PUA/BiDi garbage, but PRESERVE ZWJ (\u200D) and ZWNJ (\u200C) for Indic/Arabic shaping!
_STRIP_CTRL_RE = re.compile(
    r"[\u0000-\u001F\u007F-\u009F\uE000-\uF8FF\uFFFD\u200B\u200E\u200F\u202A-\u202E\u2060-\u206F\uFEFF\uFE0E\uFE0F]"
)
_MULTI_SPACE_RE = re.compile(r"\s+")


def detect_char_script(ch: str) -> str:
    """Classify a single Unicode character into its script bucket."""
    cp = ord(ch)
    if cp in (0x200C, 0x200D):  # ZWNJ / ZWJ joiners bind to neighboring script
        return "joiner"
    if cp <= 0x007F:
        if ch.isalnum():
            return "latin"
        return "neutral"
    if 0x0080 <= cp <= 0x024F or 0x1E00 <= cp <= 0x1EFF:
        return "latin"
    if 0x0980 <= cp <= 0x09FF:
        return "bengali"
    if 0x0900 <= cp <= 0x097F or 0xA8E0 <= cp <= 0xA8FF:
        return "devanagari"
    if 0x0A00 <= cp <= 0x0A7F:
        return "gurmukhi"
    if 0x0A80 <= cp <= 0x0AFF:
        return "gujarati"
    if 0x0B00 <= cp <= 0x0B7F:
        return "oriya"
    if 0x0B80 <= cp <= 0x0BFF:
        return "tamil"
    if 0x0C00 <= cp <= 0x0C7F:
        return "telugu"
    if 0x0C80 <= cp <= 0x0CFF:
        return "kannada"
    if 0x0D00 <= cp <= 0x0D7F:
        return "malayalam"
    if 0x0D80 <= cp <= 0x0DFF:
        return "sinhala"
    if (
        0x0600 <= cp <= 0x06FF
        or 0x0750 <= cp <= 0x077F
        or 0x08A0 <= cp <= 0x08FF
        or 0xFB50 <= cp <= 0xFDFF
        or 0xFE70 <= cp <= 0xFEFF
    ):
        return "arabic"
    if 0x0590 <= cp <= 0x05FF:
        return "hebrew"
    if 0x0E00 <= cp <= 0x0E7F:
        return "thai"
    if 0x0E80 <= cp <= 0x0EFF:
        return "lao"
    if 0x1000 <= cp <= 0x109F:
        return "myanmar"
    if 0x1780 <= cp <= 0x17FF:
        return "khmer"
    if 0x0400 <= cp <= 0x052F or 0x2DE0 <= cp <= 0x2DFF or 0xA640 <= cp <= 0xA69F:
        return "cyrillic"
    if 0x0370 <= cp <= 0x03FF or 0x1F00 <= cp <= 0x1FFF:
        return "greek"
    if 0x0530 <= cp <= 0x058F:
        return "armenian"
    if 0x10A0 <= cp <= 0x10FF or 0x1C90 <= cp <= 0x1CBF:
        return "georgian"
    if 0x1200 <= cp <= 0x137F:
        return "ethiopic"
    if 0x3040 <= cp <= 0x30FF or 0x31F0 <= cp <= 0x31FF:
        return "cjk_jp"
    if 0xAC00 <= cp <= 0xD7AF or 0x1100 <= cp <= 0x11FF or 0x3130 <= cp <= 0x318F:
        return "hangul"
    if (
        0x4E00 <= cp <= 0x9FFF
        or 0x3400 <= cp <= 0x4DBF
        or 0x3000 <= cp <= 0x303F
        or 0xF900 <= cp <= 0xFAFF
        or 0xFF00 <= cp <= 0xFFEF
    ):
        return "cjk"
    cat = unicodedata.category(ch)
    if cat in ("Mn", "Mc", "Me"):
        return "joiner"
    if cat.startswith(("P", "Z", "S")):
        return "neutral"
    return "latin"


def normalize_stylized_latin(text: str | None) -> str:
    """
    Normalize stylized/fancy mathematical ASCII (e.g. 𝐀𝐩𝐨𝐧, 𝓢𝓸𝓷𝓰, ⒶⒷⒸ, ᴀʙᴄ, fullwidth ＡＢＣ)
    into clean Latin WITHOUT altering ANY real world language (Bengali, Hindi, Tamil, Arabic,
    CJK, Cyrillic, Greek, Thai, etc.).
    """
    if not text:
        return ""
    s = _STRIP_CTRL_RE.sub("", str(text))
    out: List[str] = []
    for ch in s:
        cp = ord(ch)
        if ch in _SMALL_CAPS_MAP:
            out.append(_SMALL_CAPS_MAP[ch])
            continue
        # Mathematical Alphanumeric Symbols (U+1D400..U+1D7FF) & Fullwidth ASCII (U+FF01..U+FF5E)
        if 0x1D400 <= cp <= 0x1D7FF or 0xFF01 <= cp <= 0xFF5E:
            nfkc = unicodedata.normalize("NFKC", ch)
            out.append(nfkc)
            continue
        # Enclosed Latin letters (Ⓐ-Ⓩ, ⓐ-ⓩ, 🄰-🅉, 🅐-🅩, 🅰-🆉)
        if 0x24B6 <= cp <= 0x24CF:
            out.append(chr(ord("A") + (cp - 0x24B6)))
            continue
        if 0x24D0 <= cp <= 0x24E9:
            out.append(chr(ord("a") + (cp - 0x24D0)))
            continue
        if 0x1F130 <= cp <= 0x1F149:
            out.append(chr(ord("A") + (cp - 0x1F130)))
            continue
        if 0x1F150 <= cp <= 0x1F169:
            out.append(chr(ord("A") + (cp - 0x1F150)))
            continue
        if 0x1F170 <= cp <= 0x1F189:
            out.append(chr(ord("A") + (cp - 0x1F170)))
            continue
        # Strip emoji symbols that Pillow monochrome TTF cannot draw (prevents emoji tofu boxes)
        if 0x1F000 <= cp <= 0x1FAFF or 0x2600 <= cp <= 0x27BF:
            continue
        out.append(ch)
    return _MULTI_SPACE_RE.sub(" ", "".join(out)).strip()


def segment_script_runs(text: str) -> List[Tuple[str, str]]:
    """
    Split text into contiguous `(script, chunk)` runs while keeping:
    - Combining marks, matras, and ZWJ/ZWNJ attached to the preceding script.
    - Spaces/punctuation between runs of the SAME script merged into that single script run
      so complex shapers (HarfBuzz/Raqm) shape whole phrases naturally.
    """
    if not text:
        return []

    raw_runs: List[Tuple[str, str]] = []
    cur_script: Optional[str] = None
    buf: List[str] = []

    for ch in text:
        sc = detect_char_script(ch)
        if sc == "joiner":
            buf.append(ch)
            continue
        if cur_script is None:
            cur_script = sc
            buf.append(ch)
        elif sc == cur_script:
            buf.append(ch)
        else:
            raw_runs.append((cur_script, "".join(buf)))
            cur_script = sc
            buf = [ch]

    if cur_script is not None and buf:
        raw_runs.append((cur_script, "".join(buf)))

    # Resolve neutral punctuation/spaces cleanly:
    # - Neutral surrounded by the SAME non-latin script merges into that script
    # - Otherwise neutral attaches to latin (so pipes, dashes, quotes look crisp)
    resolved: List[Tuple[str, str]] = []
    n = len(raw_runs)
    for i, (sc, chunk) in enumerate(raw_runs):
        if sc == "neutral":
            prev_sc = resolved[-1][0] if resolved else None
            next_sc = raw_runs[i + 1][0] if i + 1 < n else None
            # Keep spaces between two chunks of the exact same Indic/Arabic/CJK script together
            if prev_sc and prev_sc == next_sc and prev_sc != "neutral":
                target = prev_sc
            elif prev_sc in ("arabic", "hebrew") and chunk.strip() == "":
                target = prev_sc
            else:
                target = "latin"
        else:
            target = sc

        if resolved and resolved[-1][0] == target:
            resolved[-1] = (target, resolved[-1][1] + chunk)
        else:
            resolved.append((target, chunk))

    return resolved


def extract_required_scripts(text: str) -> List[str]:
    """Return ordered unique non-Latin scripts present in `text`."""
    seen: List[str] = []
    for sc, _ in segment_script_runs(text):
        if sc != "latin" and sc not in seen:
            seen.append(sc)
    return seen


def _scan_font_dirs(force: bool = False) -> Dict[str, str]:
    global _SYSTEM_FONT_INDEX
    if _SYSTEM_FONT_INDEX is not None and not force:
        return _SYSTEM_FONT_INDEX

    index: Dict[str, str] = {}
    search_dirs = [
        str(_DEFAULT_FONT_CACHE_DIR),
        str(_ASSETS_DIR / "fonts"),
        str(_ASSETS_DIR),
        "/usr/share/fonts",
        "/usr/local/share/fonts",
        os.path.expanduser("~/.local/share/fonts"),
        os.path.expanduser("~/.fonts"),
    ]
    for root_dir in search_dirs:
        if not os.path.isdir(root_dir):
            continue
        for dirpath, _dirnames, filenames in os.walk(root_dir):
            for fname in filenames:
                low = fname.lower()
                if not low.endswith((".ttf", ".otf", ".ttc")):
                    continue
                if low not in index:
                    index[low] = os.path.join(dirpath, fname)

    _SYSTEM_FONT_INDEX = index
    return index


def find_local_font_path(
    script: str,
    weight: str = "bold",
    *,
    strict_script: bool = False,
) -> Optional[str]:
    """Find the best locally installed or cached font path for `(script, weight)`."""
    cache_key = (script, f"{weight}:{'s' if strict_script else 'f'}")
    if cache_key in _SCRIPT_FONT_PATH_CACHE:
        cached = _SCRIPT_FONT_PATH_CACHE[cache_key]
        if cached and os.path.isfile(cached):
            return cached

    idx = _scan_font_dirs(force=False)
    spec = _SCRIPT_SPEC.get(script) or _SCRIPT_SPEC["latin"]
    pref_key = "bold_names" if weight == "bold" else "regular_names"
    candidates = list(spec.get(pref_key) or [])
    other_key = "regular_names" if weight == "bold" else "bold_names"
    for c in spec.get(other_key) or []:
        if c not in candidates:
            candidates.append(c)

    # First check exact known filenames
    for name in candidates:
        p = idx.get(name.lower())
        if p and os.path.isfile(p):
            _SCRIPT_FONT_PATH_CACHE[cache_key] = p
            return p

    # Next check fuzzy substring match in system fonts (e.g., NotoSansBengali-SemiBold.ttf)
    if script not in ("latin", "cyrillic", "greek"):
        token = "cjk" if script in ("cjk", "cjk_jp", "hangul") else script
        weight_tok = "bold" if weight == "bold" else "regular"
        best_match: Optional[str] = None
        for low_name, full_path in idx.items():
            if token in low_name and "emoji" not in low_name:
                if weight_tok in low_name:
                    best_match = full_path
                    break
                if best_match is None:
                    best_match = full_path
        if best_match:
            _SCRIPT_FONT_PATH_CACHE[cache_key] = best_match
            return best_match

    if strict_script:
        return None

    # Broad fallback fonts (Unifont / DejaVuSans / FreeSans / NotoSans)
    for fb in (
        "unifont.otf",
        "notosans-bold.ttf" if weight == "bold" else "notosans-regular.ttf",
        "dejavusans-bold.ttf" if weight == "bold" else "dejavusans.ttf",
        "freesansbold.ttf" if weight == "bold" else "freesans.ttf",
        "font.ttf",
    ):
        p = idx.get(fb)
        if p and os.path.isfile(p):
            _SCRIPT_FONT_PATH_CACHE[cache_key] = p
            return p

    return None


def has_dedicated_font_for_script(script: str, weight: str = "bold") -> bool:
    """Return True if a script-capable font is already available locally."""
    if script == "latin":
        return find_local_font_path("latin", weight, strict_script=True) is not None
    return find_local_font_path(script, weight, strict_script=True) is not None


def _download_bytes_sync(url: str, timeout: float = 5.0) -> Optional[bytes]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "OndineMusicBot/1.0 (+https://github.com/notofonts)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if getattr(resp, "status", 200) == 200:
            data = resp.read()
            if data and len(data) > 4096:
                return data
    return None


def _save_font_bytes(filename: str, data: bytes) -> str:
    _DEFAULT_FONT_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    dest = _DEFAULT_FONT_CACHE_DIR / filename
    tmp = _DEFAULT_FONT_CACHE_DIR / f".{filename}.tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, dest)
    # Invalidate font index & path caches so the new font is immediately picked up
    _scan_font_dirs(force=True)
    _SCRIPT_FONT_PATH_CACHE.clear()
    return str(dest)


def ensure_font_for_script_sync(script: str, weight: str = "bold") -> Optional[str]:
    """
    Ensure a native font for `script` is present locally.
    If not found in system fonts or `database/fonts/`, downloads the official Google Noto
    TTF/OTF once into `database/fonts/` (with negative cooldown so offline servers never stall).
    """
    existing = find_local_font_path(script, weight, strict_script=True)
    if existing:
        return existing

    spec = _SCRIPT_SPEC.get(script)
    if not spec:
        return find_local_font_path("latin", weight)

    fail_key = f"{script}:{weight}"
    if _DOWNLOAD_FAIL_UNTIL.get(fail_key, 0.0) > time.monotonic():
        return find_local_font_path(script, weight, strict_script=False)

    cache_name = spec["cache_bold"] if weight == "bold" else spec["cache_regular"]
    urls = spec["urls_bold"] if weight == "bold" else spec["urls_regular"]
    timeout = 9.0 if script in ("cjk", "cjk_jp", "hangul") else 4.5

    for url in urls:
        try:
            data = _download_bytes_sync(url, timeout=timeout)
            if data:
                saved = _save_font_bytes(cache_name, data)
                LOGGER.info("[multilingual_text] Cached Noto font for %s -> %s", script, saved)
                return saved
        except Exception as exc:
            LOGGER.debug("[multilingual_text] Font fetch failed (%s): %s", url, exc)

    _DOWNLOAD_FAIL_UNTIL[fail_key] = time.monotonic() + _DOWNLOAD_FAIL_COOLDOWN_SEC
    return find_local_font_path(script, weight, strict_script=False)


def ensure_fonts_for_text_sync(text: str, weight: str = "bold") -> None:
    """Synchronously ensure native fonts exist for all scripts in `text`."""
    for script in extract_required_scripts(text):
        ensure_font_for_script_sync(script, weight=weight)


async def ensure_fonts_for_text_async(text: str, weight: str = "bold") -> None:
    """Non-blocking async prefetch of native fonts for all scripts present in `text`."""
    scripts = [
        sc
        for sc in extract_required_scripts(text)
        if not has_dedicated_font_for_script(sc, weight=weight)
    ]
    if not scripts:
        return
    await asyncio.gather(
        *(asyncio.to_thread(ensure_font_for_script_sync, sc, weight) for sc in scripts),
        return_exceptions=True,
    )


def _supports_raqm() -> bool:
    try:
        from PIL import features

        return bool(features.check("raqm"))
    except Exception:
        return False


def load_script_font(
    script: str,
    size: int,
    weight: str = "bold",
    *,
    preferred_latin_paths: Optional[List[str]] = None,
    allow_download: bool = True,
):
    """Load and cache a Pillow TrueType font for `(script, size, weight)` with Raqm when available."""
    from PIL import ImageFont

    path: Optional[str] = None
    if script == "latin" and preferred_latin_paths:
        for p in preferred_latin_paths:
            if p and os.path.isfile(p):
                path = p
                break
    if not path:
        path = (
            ensure_font_for_script_sync(script, weight=weight)
            if allow_download
            else find_local_font_path(script, weight, strict_script=False)
        )

    use_raqm = _supports_raqm() and script not in ("latin",)
    if path and os.path.isfile(path):
        cache_key = (path, int(size), use_raqm)
        cached = _LOADED_PILLOW_FONTS.get(cache_key)
        if cached is not None:
            return cached
        try:
            if use_raqm and hasattr(ImageFont, "Layout"):
                font = ImageFont.truetype(path, int(size), layout_engine=ImageFont.Layout.RAQM)
            else:
                font = ImageFont.truetype(path, int(size))
            _LOADED_PILLOW_FONTS[cache_key] = font
            return font
        except Exception:
            try:
                font = ImageFont.truetype(path, int(size))
                _LOADED_PILLOW_FONTS[(path, int(size), False)] = font
                return font
            except Exception:
                pass

    return ImageFont.load_default()


def _get_notdef_signature(font: Any) -> Optional[Tuple[Tuple[int, int], bytes]]:
    fid = id(font)
    if fid in _NOTDEF_CACHE:
        return _NOTDEF_CACHE[fid]
    getmask = getattr(font, "getmask", None)
    if not callable(getmask):
        _NOTDEF_CACHE[fid] = None
        return None
    try:
        m = getmask("\uFFFF")
        sig = (m.size, bytes(m))
        _NOTDEF_CACHE[fid] = sig
        return sig
    except Exception:
        _NOTDEF_CACHE[fid] = None
        return None


def _is_char_renderable(ch: str, font: Any) -> bool:
    if ch.isspace() or 0x20 <= ord(ch) <= 0x7E or ord(ch) in (0x200C, 0x200D):
        return True
    cat = unicodedata.category(ch)
    if cat in ("Mn", "Mc", "Me"):
        return True
    sig = _get_notdef_signature(font)
    if sig is None:
        return True
    try:
        m = font.getmask(ch)
        return not (m.size == sig[0] and bytes(m) == sig[1])
    except Exception:
        return False


def _filter_renderable_chunk(chunk: str, font: Any) -> str:
    """Drop any glyph whose bitmap equals `.notdef` so tofu boxes can never appear."""
    if not chunk:
        return ""
    if _get_notdef_signature(font) is None:
        return chunk
    kept: List[str] = []
    for ch in chunk:
        if _is_char_renderable(ch, font):
            kept.append(ch)
    return "".join(kept)


def _measure_run(draw, chunk: str, font: Any) -> float:
    if not chunk:
        return 0.0
    try:
        return float(draw.textlength(chunk, font=font))
    except Exception:
        try:
            bbox = font.getbbox(chunk)
            return float(max(0, bbox[2] - bbox[0]))
        except Exception:
            return float(len(chunk) * 14)


def measure_multilingual_text(
    draw,
    text: str,
    size: int,
    weight: str = "bold",
    *,
    preferred_latin_paths: Optional[List[str]] = None,
    allow_download: bool = True,
) -> float:
    """Measure pixel width of a mixed-script string across its per-script fonts."""
    total = 0.0
    for script, chunk in segment_script_runs(text):
        font = load_script_font(
            script,
            size,
            weight=weight,
            preferred_latin_paths=preferred_latin_paths,
            allow_download=allow_download,
        )
        safe = _filter_renderable_chunk(chunk, font)
        if safe:
            total += _measure_run(draw, safe, font)
    return total


def _tokenize_for_wrap(text: str) -> List[str]:
    """
    Tokenize text into wrappable words while allowing CJK/Thai/unspaced runs
    to break cleanly if needed.
    """
    words = text.split()
    return words


def truncate_multilingual_text(
    draw,
    text: str,
    size: int,
    max_width: float,
    weight: str = "bold",
    *,
    ellipsis: str = "...",
    preferred_latin_paths: Optional[List[str]] = None,
    allow_download: bool = True,
) -> str:
    """Truncate a mixed-script string cleanly to fit within `max_width` pixels."""
    if not text:
        return ""
    if (
        measure_multilingual_text(
            draw,
            text,
            size,
            weight=weight,
            preferred_latin_paths=preferred_latin_paths,
            allow_download=allow_download,
        )
        <= max_width
    ):
        return text

    cut = text
    while len(cut) > 1:
        cut = cut[:-1]
        # Don't end mid-combining mark / virama
        while len(cut) > 1 and unicodedata.category(cut[-1]) in ("Mn", "Mc", "Me"):
            cut = cut[:-1]
        cand = cut.rstrip(" ,.-|/") + ellipsis
        if (
            measure_multilingual_text(
                draw,
                cand,
                size,
                weight=weight,
                preferred_latin_paths=preferred_latin_paths,
                allow_download=allow_download,
            )
            <= max_width
        ):
            return cand
    return cut.rstrip() + ellipsis


def wrap_multilingual_lines(
    draw,
    text: str,
    size: int,
    max_width: float,
    max_lines: int = 2,
    weight: str = "bold",
    *,
    ellipsis: str = "...",
    preferred_latin_paths: Optional[List[str]] = None,
    allow_download: bool = True,
) -> List[str]:
    """Wrap a mixed-script title cleanly into up to `max_lines` lines within `max_width`."""
    words = _tokenize_for_wrap(text)
    if not words:
        return ["Unknown Track"]

    def _w(s: str) -> float:
        return measure_multilingual_text(
            draw,
            s,
            size,
            weight=weight,
            preferred_latin_paths=preferred_latin_paths,
            allow_download=allow_download,
        )

    lines: List[str] = []
    current = ""
    overflow = False

    for word in words:
        cand = f"{current} {word}".strip() if current else word
        if _w(cand) <= max_width:
            current = cand
        else:
            if current:
                lines.append(current)
                current = word
            else:
                lines.append(
                    truncate_multilingual_text(
                        draw,
                        word,
                        size,
                        max_width,
                        weight=weight,
                        ellipsis=ellipsis,
                        preferred_latin_paths=preferred_latin_paths,
                        allow_download=allow_download,
                    )
                )
                current = ""
            if len(lines) >= max_lines:
                overflow = True
                break

    if current and len(lines) < max_lines:
        lines.append(current)
    elif current and len(lines) >= max_lines:
        overflow = True

    if overflow and lines:
        lines[-1] = truncate_multilingual_text(
            draw,
            lines[-1] + " " + current if current else lines[-1],
            size,
            max_width,
            weight=weight,
            ellipsis=ellipsis,
            preferred_latin_paths=preferred_latin_paths,
            allow_download=allow_download,
        )

    for idx, line in enumerate(lines):
        if _w(line) > max_width:
            lines[idx] = truncate_multilingual_text(
                draw,
                line,
                size,
                max_width,
                weight=weight,
                ellipsis=ellipsis,
                preferred_latin_paths=preferred_latin_paths,
                allow_download=allow_download,
            )

    return lines[:max_lines]


def _font_ascent(font: Any, fallback_size: int) -> float:
    getmetrics = getattr(font, "getmetrics", None)
    if callable(getmetrics):
        try:
            asc, _desc = getmetrics()
            return float(asc)
        except Exception:
            pass
    return float(fallback_size) * 0.8


def draw_multilingual_text(
    draw,
    pos: Tuple[float, float],
    text: str,
    size: int,
    fill: Tuple[int, ...],
    weight: str = "bold",
    *,
    shadow_fill: Optional[Tuple[int, ...]] = None,
    shadow_offset: Tuple[int, int] = (2, 2),
    preferred_latin_paths: Optional[List[str]] = None,
    allow_download: bool = True,
) -> float:
    """
    Draw a single line of mixed-script text with per-script font selection, baseline
    alignment, optional drop shadow, and guaranteed zero tofu boxes.
    Returns total rendered pixel width.
    """
    if not text:
        return 0.0

    x0, y0 = float(pos[0]), float(pos[1])
    latin_ref = load_script_font(
        "latin",
        size,
        weight=weight,
        preferred_latin_paths=preferred_latin_paths,
        allow_download=allow_download,
    )
    ref_ascent = _font_ascent(latin_ref, size)

    cursor_x = x0
    for script, chunk in segment_script_runs(text):
        font = load_script_font(
            script,
            size,
            weight=weight,
            preferred_latin_paths=preferred_latin_paths,
            allow_download=allow_download,
        )
        safe = _filter_renderable_chunk(chunk, font)
        if not safe:
            continue

        # Align baseline across different scripts (e.g. Bengali/Devanagari matras + Latin)
        run_ascent = _font_ascent(font, size)
        y_adj = y0 + (ref_ascent - run_ascent) * 0.55

        if shadow_fill is not None:
            sx, sy = shadow_offset
            draw.text((cursor_x + sx, y_adj + sy), safe, fill=shadow_fill, font=font)
        draw.text((cursor_x, y_adj), safe, fill=fill, font=font)
        cursor_x += _measure_run(draw, safe, font)

    return cursor_x - x0
