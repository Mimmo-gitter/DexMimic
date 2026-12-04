"""Internationalization (i18n) and localization (l10n) utilities for DexMimic.

Supports Ukrainian (uk-UA) and International English (en-US) with:
- UTF-8 message catalogs and locale negotiation
- Dual UTC + IANA local timezone formatting (zoneinfo)
- Metric (SI) and Imperial/US customary unit conversions
- Authentic Ukrainian alphabetical collation (Г < Ґ < Д < Е < Є ... И < І < Ї)
- Text direction metadata (LTR / RTL classification)
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SupportedLocale = Literal["uk-UA", "en-US"]
UnitSystem = Literal["metric", "imperial"]
MeasurementQuantity = Literal[
    "length_mm",
    "angle_deg",
    "angular_speed_deg_s",
    "resistance_ohm",
    "temperature_c",
]

RTL_LANGUAGE_PREFIXES = ("ar", "he", "iw", "fa", "ur", "ps", "dv")

UKRAINIAN_ALPHABET_ORDER = "абвгґдеєжзиіїйклмнопрстуфхцчшщьюя"
_UK_CHAR_RANK: dict[str, int] = {ch: idx + 1 for idx, ch in enumerate(UKRAINIAN_ALPHABET_ORDER)}

MESSAGES: dict[SupportedLocale, dict[str, str]] = {
    "uk-UA": {
        "app.title": "Серверна частина програмної системи DexMimic",
        "drift.healthy": "Стан сенсорів у нормі; перекалібрування не потрібне.",
        "drift.recalibration_advised": (
            "Виявлено помірний дрейф опору сенсорів; рекомендовано повторне калібрування."
        ),
        "drift.sensor_degraded": (
            "Критичний дрейф або втрата динамічного діапазону сенсорів; "
            "перевірте гнучкі датчики та обтискні контакти."
        ),
        "drift.insufficient_history": (
            "Недостатньо версій калібрування для регресійного аналізу тренду "
            "(потрібно щонайменше 2)."
        ),
        "model.status.candidate": "Кандидат",
        "model.status.approved": "Схвалено гейтом BR-I-02",
        "model.status.released": "Випущено",
        "model.status.rejected": "Відхилено гейтом BR-I-02",
        "model.status.archived": "Архівовано",
        "session.status.valid": "Валідна демонстрація",
        "session.status.failed_excluded": "Помилкова / виключена з навчання (BR-I-01)",
        "gdpr.consent.recorded": (
            "Згоду суб'єкта персональних даних зафіксовано відповідно до ст. 7 GDPR."
        ),
        "gdpr.erasure.completed": (
            "Персональні дані користувача знеособлено відповідно до ст. 17 GDPR "
            "із збереженням неперсональної телеметрії."
        ),
        "backup.verified": "Контрольну суму SHA-256 резервної копії успішно підтверджено.",
        "backup.corrupted": (
            "Виявлено пошкодження файлу або невідповідність контрольної суми SHA-256."
        ),
    },
    "en-US": {
        "app.title": "DexMimic Server Subsystem",
        "drift.healthy": (
            "Flex sensors are within nominal baseline tolerance; no recalibration required."
        ),
        "drift.recalibration_advised": (
            "Moderate flex resistance drift detected; operator recalibration is advised."
        ),
        "drift.sensor_degraded": (
            "Critical sensor drift or dynamic range loss detected; "
            "inspect flex sensors and crimp joints."
        ),
        "drift.insufficient_history": (
            "At least 2 calibration profiles are required to compute longitudinal drift regression."
        ),
        "model.status.candidate": "Candidate",
        "model.status.approved": "Approved by BR-I-02 Gate",
        "model.status.released": "Released",
        "model.status.rejected": "Rejected by BR-I-02 Gate",
        "model.status.archived": "Archived",
        "session.status.valid": "Valid Demonstration",
        "session.status.failed_excluded": "Failed / Excluded from Training (BR-I-01)",
        "gdpr.consent.recorded": ("Data subject consent recorded in accordance with GDPR Art. 7."),
        "gdpr.erasure.completed": (
            "User PII anonymized under GDPR Art. 17 while preserving non-PII robotics telemetry."
        ),
        "backup.verified": "Backup archive SHA-256 integrity checksum verified.",
        "backup.corrupted": "Backup file missing or SHA-256 integrity verification failed.",
    },
}


def normalize_locale(raw_locale: str | None) -> SupportedLocale | None:
    """Normalize language tag variants into 'uk-UA' or 'en-US'."""
    if not raw_locale:
        return None
    token = raw_locale.strip().split(",")[0].split(";")[0].strip().lower()
    if token.startswith("uk"):
        return "uk-UA"
    if token.startswith("en"):
        return "en-US"
    return None


def negotiate_locale(
    *,
    lang_param: str | None = None,
    accept_language: str | None = None,
    user_preferred_locale: str | None = None,
    default_locale: SupportedLocale = "uk-UA",
) -> SupportedLocale:
    """Resolve effective locale: ?lang= > Accept-Language > user preference > default."""
    for candidate in (lang_param, accept_language, user_preferred_locale):
        normalized = normalize_locale(candidate)
        if normalized is not None:
            return normalized
    return default_locale


def translate(key: str, locale: SupportedLocale = "uk-UA") -> str:
    """Look up a UTF-8 localized message string with fallback to en-US and key."""
    catalog = MESSAGES.get(locale, MESSAGES["uk-UA"])
    if key in catalog:
        return catalog[key]
    return MESSAGES["en-US"].get(key, key)


def validate_timezone(tz_name: str) -> ZoneInfo:
    """Validate an IANA timezone name (e.g. 'Europe/Kyiv', 'UTC', 'America/New_York')."""
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown IANA timezone: '{tz_name}'.") from exc


def format_datetime_localized(
    dt: datetime,
    *,
    locale: SupportedLocale = "uk-UA",
    timezone_name: str = "Europe/Kyiv",
) -> dict[str, str]:
    """Return canonical UTC ISO-8601 alongside timezone-converted localized display strings."""
    dt_utc = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    tz = validate_timezone(timezone_name)
    dt_local = dt_utc.astimezone(tz)

    if locale == "uk-UA":
        formatted = dt_local.strftime("%d.%m.%Y %H:%M:%S")
    else:
        formatted = dt_local.strftime("%m/%d/%Y %I:%M:%S %p")

    return {
        "utc_iso": dt_utc.isoformat(),
        "local_iso": dt_local.isoformat(),
        "formatted": formatted,
        "timezone": timezone_name,
    }


def convert_measurement(
    value: float,
    quantity: MeasurementQuantity,
    unit_system: UnitSystem = "metric",
) -> tuple[float, str]:
    """Convert physical quantities between Metric (SI) and US/Imperial customary units."""
    if unit_system == "metric":
        if quantity == "length_mm":
            return round(value, 3), "mm"
        if quantity == "angle_deg":
            return round(value, 3), "deg"
        if quantity == "angular_speed_deg_s":
            return round(value, 3), "deg/s"
        if quantity == "resistance_ohm":
            return round(value / 1000.0, 3), "kOhm"
        if quantity == "temperature_c":
            return round(value, 2), "°C"

    if quantity == "length_mm":
        return round(value / 25.4, 3), "in"
    if quantity == "angle_deg":
        return round(math.radians(value), 4), "rad"
    if quantity == "angular_speed_deg_s":
        return round(math.radians(value), 4), "rad/s"
    if quantity == "resistance_ohm":
        return round(value, 1), "Ohm"
    if quantity == "temperature_c":
        return round(value * 9.0 / 5.0 + 32.0, 2), "°F"

    raise ValueError(f"Unsupported quantity '{quantity}' or unit system '{unit_system}'.")


def get_text_direction(language_tag: str) -> Literal["ltr", "rtl"]:
    """Determine writing direction (LTR vs RTL) for any BCP-47 language tag."""
    primary = language_tag.strip().lower().split("-")[0].split("_")[0]
    return "rtl" if primary in RTL_LANGUAGE_PREFIXES else "ltr"


def ukrainian_sort_key(text: str) -> tuple[tuple[int, int, str], ...]:
    """Locale-aware Ukrainian collation key placing Ґ after Г, Є after Е, І/Ї after И."""
    key_parts: list[tuple[int, int, str]] = []
    for ch in text:
        lower = ch.lower()
        rank = _UK_CHAR_RANK.get(lower)
        if rank is not None:
            # Primary weight: alphabet index; secondary weight: lowercase before uppercase
            key_parts.append((0, rank, ch))
        elif lower.isascii() and lower.isalnum():
            key_parts.append((1, ord(lower), ch))
        else:
            key_parts.append((2, ord(lower), ch))
    return tuple(key_parts)


def sort_texts_localized(items: list[str], locale: SupportedLocale = "uk-UA") -> list[str]:
    """Sort strings according to the target locale's alphabetical collation rules."""
    if locale == "uk-UA":
        return sorted(items, key=ukrainian_sort_key)
    return sorted(items, key=lambda s: (s.casefold(), s))


def get_locale_metadata(locale_code: str) -> dict[str, str]:
    """Return encoding, text direction, and formatting metadata for a locale tag."""
    normalized = normalize_locale(locale_code)
    effective = normalized or locale_code
    text_dir = get_text_direction(effective)
    if normalized == "en-US":
        return {
            "locale": "en-US",
            "language": "English (United States)",
            "charset": "UTF-8",
            "text_direction": text_dir,
            "decimal_separator": ".",
            "date_format": "MM/DD/YYYY",
            "time_format": "hh:mm:ss AM/PM",
        }
    return {
        "locale": effective if normalized is None else "uk-UA",
        "language": "Українська (Україна)" if normalized == "uk-UA" else effective,
        "charset": "UTF-8",
        "text_direction": text_dir,
        "decimal_separator": ",",
        "date_format": "DD.MM.YYYY",
        "time_format": "HH:mm:ss",
    }
