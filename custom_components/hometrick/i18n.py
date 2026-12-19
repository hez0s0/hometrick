"""Internationalisation helpers combining CHPP translations.xml and local UI/report locales."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
from typing import Any

from .formatting import (
    ATTITUDE_NAMES,
    CONFIDENCE_NAMES,
    FAN_MOOD_NAMES,
    MATCH_TYPE_NAMES,
    MORALE_NAMES,
    SKILL_NAMES,
    SPECIALTY_NAMES,
    STAFF_TYPE_NAMES,
    TACTIC_TYPE_NAMES,
    TRAINING_TYPE_NAMES,
)

SUPPORTED_LANGS: tuple[str, ...] = ("en", "es", "nl", "de", "fr", "it", "pt", "ca", "gl", "eu")
# shortcut: CHPP language IDs for ca/gl/eu unverified against live worldDetails XML (blocked by Cloudflare), verify via User.language.id
LANG_TO_CHPP_ID: dict[str, int] = {
    "en": 2,  # English (UK)
    "de": 3,
    "it": 4,
    "fr": 5,
    "es": 6,
    "nl": 10,
    "pt": 12,
    "ca": 66,
    "gl": 74,
    "eu": 110,
}
CHPP_ID_TO_LANG: dict[int, str] = {
    2: "en",
    151: "en",
    3: "de",
    4: "it",
    5: "fr",
    6: "es",
    51: "es",
    103: "es",
    10: "nl",
    11: "nl",
    12: "pt",
    15: "pt",
    50: "pt",
    66: "ca",
    74: "gl",
    110: "eu",
}

_LOCALES_DIR = Path(__file__).resolve().parent / "locales"


@lru_cache(maxsize=16)
def _load_locale_strings(lang: str) -> dict[str, str]:
    """Load English base locale strings overlaid with the requested language JSON."""
    base = json.loads((_LOCALES_DIR / "en.json").read_text(encoding="utf-8"))
    if lang == "en":
        return base
    target_path = _LOCALES_DIR / f"{lang}.json"
    if not target_path.exists():
        return base
    merged = dict(base)
    merged.update(json.loads(target_path.read_text(encoding="utf-8")))
    return merged


_NAME_PREFIXES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("espa", "span"), "es"),
    (("nederl", "dutch", "vlaam"), "nl"),
    (("engl",), "en"),
    (("deut", "germ"), "de"),
    (("fran", "fren"), "fr"),
    (("ital",), "it"),
    (("portug",), "pt"),
    (("catal",), "ca"),
    (("galeg", "galle", "galic"), "gl"),
    (("euska", "eusk", "basqu", "vasc"), "eu"),
)


def _lang_from_name(name: str) -> str | None:
    """Infer an ISO language code from a CHPP language display name prefix."""
    lowered = name.strip().lower()
    if not lowered:
        return None
    for prefixes, code in _NAME_PREFIXES:
        if lowered.startswith(prefixes):
            return code
    return None


def resolve_language(
    explicit_lang: str | None = None,
    user_language: Any | None = None,
) -> tuple[str, int | None]:
    """Resolve `(iso_lang, chpp_language_id)` from explicit override or CHPP User.language."""
    # Precedence: explicit code -> CHPP language ID -> name prefix -> English.
    if explicit_lang:
        code = explicit_lang.strip().lower()[:2]
        if code in SUPPORTED_LANGS:
            return code, LANG_TO_CHPP_ID[code]
        return "en", LANG_TO_CHPP_ID["en"]

    if user_language is not None:
        raw_id = getattr(user_language, "id", None)
        chpp_id = int(raw_id) if raw_id is not None else None
        if chpp_id is not None and chpp_id in CHPP_ID_TO_LANG:
            return CHPP_ID_TO_LANG[chpp_id], chpp_id
        from_name = _lang_from_name(str(getattr(user_language, "name", "") or ""))
        if from_name is not None:
            return from_name, chpp_id or LANG_TO_CHPP_ID[from_name]
        if chpp_id is not None:
            return "en", chpp_id

    return "en", LANG_TO_CHPP_ID["en"]


def _extract_value_map(items: Any, value_attr: str = "value", label_attr: str = "label") -> dict[int, str]:
    """Build an integer-to-label dictionary from a CHPP translations item list."""
    result: dict[int, str] = {}
    for item in items or ():
        value = getattr(item, value_attr, None)
        label = getattr(item, label_attr, None)
        if value is not None and label:
            result[int(value)] = str(label)
    return result


def _extract_sub_levels(items: Any, fallback: tuple[str, str, str, str]) -> tuple[str, str, str, str]:
    """Extract the four quarter-level skill names, or return `fallback` if incomplete."""
    by_value: dict[float, str] = {}
    for item in items or ():
        value = getattr(item, "value", None)
        name = getattr(item, "value_name", None)
        if value is not None and name:
            by_value[round(float(value), 2)] = str(name)
    keys = (0.0, 0.25, 0.5, 0.75)
    if all(key in by_value for key in keys):
        return (by_value[0.0], by_value[0.25], by_value[0.5], by_value[0.75])
    return fallback


@dataclass(frozen=True)
class Translator:
    """Localised string & CHPP lookup bundle for a target language.

    Responsibilities:
    - Hold immutable UI/report strings overlaid with CHPP `translations.xml` game terms.
    - Expose `t(key, **kwargs)` lookup with raw-key fallback.
    """

    lang: str
    strings: dict[str, str]
    skill_levels: dict[int, str]
    skill_sub_levels: tuple[str, str, str, str]
    specialties: dict[int, str]
    tactic_types: dict[int, str]
    training_types: dict[int, str]
    morale: dict[int, str]
    confidence: dict[int, str]
    fan_mood: dict[int, str]
    attitude: dict[int, str]
    match_types: dict[int, str]
    staff_types: dict[int, str]

    def t(self, key: str, **kwargs: Any) -> str:
        """Translate a string key with optional formatting, falling back to the raw key."""
        text = self.strings.get(key, key)
        return text.format(**kwargs) if kwargs else text


def _build_static_translator(lang: str) -> Translator:
    """Construct a Translator using local JSON strings and static English CHPP defaults."""
    strings = _load_locale_strings(lang)
    match_types = {
        type_id: strings.get(f"match_type_{type_id}", default_name)
        for type_id, default_name in MATCH_TYPE_NAMES.items()
    }
    staff_types = {
        type_id: strings.get(f"staff_type_{type_id}", default_name)
        for type_id, default_name in STAFF_TYPE_NAMES.items()
    }
    sub_levels = (
        strings["sub_very_low"],
        strings["sub_low"],
        strings["sub_high"],
        strings["sub_very_high"],
    )
    return Translator(
        lang=lang,
        strings=strings,
        skill_levels=dict(SKILL_NAMES),
        skill_sub_levels=sub_levels,
        specialties=dict(SPECIALTY_NAMES),
        tactic_types=dict(TACTIC_TYPE_NAMES),
        training_types=dict(TRAINING_TYPE_NAMES),
        morale=dict(MORALE_NAMES),
        confidence=dict(CONFIDENCE_NAMES),
        fan_mood=dict(FAN_MOOD_NAMES),
        attitude=dict(ATTITUDE_NAMES),
        match_types=match_types,
        staff_types=staff_types,
    )


@lru_cache(maxsize=16)
def default_translator(lang: str = "en") -> Translator:
    """Return a cached static Translator without calling CHPP."""
    code = lang if lang in SUPPORTED_LANGS else "en"
    return _build_static_translator(code)


def _overlay_chpp_translations(base: Translator, texts: Any) -> Translator:
    """Overlay CHPP `translations.xml` game terms onto static locale defaults."""
    if texts is None:
        return base

    def _merge(default_map: dict[int, str], list_obj: Any, value_attr: str = "value", label_attr: str = "label") -> dict[int, str]:
        merged = dict(default_map)
        items = getattr(list_obj, "list", list_obj) if list_obj is not None else None
        merged.update(_extract_value_map(items, value_attr=value_attr, label_attr=label_attr))
        return merged

    return Translator(
        lang=base.lang,
        strings=base.strings,
        skill_levels=_merge(base.skill_levels, getattr(texts, "skill_levels", None), value_attr="value", label_attr="value_name"),
        skill_sub_levels=_extract_sub_levels(getattr(texts, "skill_sub_levels", None), base.skill_sub_levels),
        specialties=_merge(base.specialties, getattr(texts, "player_specialties", None)),
        tactic_types=_merge(base.tactic_types, getattr(texts, "tactic_types", None)),
        training_types=_merge(base.training_types, getattr(texts, "training_types", None)),
        morale=_merge(base.morale, getattr(texts, "team_spirit", None)),
        confidence=_merge(base.confidence, getattr(texts, "confidence", None)),
        fan_mood=_merge(base.fan_mood, getattr(texts, "fan_mood", None)),
        attitude=_merge(base.attitude, getattr(texts, "team_attitude", None)),
        match_types=base.match_types,
        staff_types=base.staff_types,
    )


def build_translator(
    chpp: Any,
    explicit_lang: str | None = None,
    user_language: Any | None = None,
    cache: dict[tuple[str, int | None], Translator] | None = None,
) -> Translator:
    """Resolve language, fetch CHPP translations.xml once per `(lang, chpp_id)`, and cache."""
    lang, chpp_id = resolve_language(explicit_lang, user_language)
    cache_key = (lang, chpp_id)
    if cache is not None and cache_key in cache:
        return cache[cache_key]

    base = _build_static_translator(lang)
    if chpp is not None and hasattr(chpp, "xml_translations") and chpp_id is not None:
        try:
            response = chpp.xml_translations(language_id=chpp_id)
            base = _overlay_chpp_translations(base, getattr(response, "texts", None))
        except Exception:
            # Fall back to static locale strings so status and exports never break.
            pass

    if cache is not None:
        cache[cache_key] = base
    return base
