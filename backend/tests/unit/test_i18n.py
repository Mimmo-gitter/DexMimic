from datetime import UTC, datetime

from app.core.i18n import (
    convert_measurement,
    format_datetime_localized,
    get_text_direction,
    negotiate_locale,
    sort_texts_localized,
)


def test_locale_negotiation_and_direction() -> None:
    assert negotiate_locale(lang_param="en", accept_language="uk-UA") == "en-US"
    assert negotiate_locale(lang_param=None, accept_language="uk-UA,uk;q=0.9") == "uk-UA"
    assert (
        negotiate_locale(lang_param=None, accept_language="fr-FR", user_preferred_locale="en-US")
        == "en-US"
    )

    assert get_text_direction("uk-UA") == "ltr"
    assert get_text_direction("en-US") == "ltr"
    assert get_text_direction("ar-EG") == "rtl"
    assert get_text_direction("he") == "rtl"


def test_utc_and_local_timezone_formatting_and_unit_conversions() -> None:
    dt = datetime(2026, 12, 4, 20, 0, 0, tzinfo=UTC)
    kyiv = format_datetime_localized(dt, locale="uk-UA", timezone_name="Europe/Kyiv")
    assert kyiv["utc_iso"].startswith("2026-12-04T20:00:00")
    # Kyiv is UTC+2 in December -> 22:00:00
    assert kyiv["formatted"] == "04.12.2026 22:00:00"

    ny = format_datetime_localized(dt, locale="en-US", timezone_name="America/New_York")
    # New York is UTC-5 in December -> 03:00:00 PM
    assert ny["formatted"] == "12/04/2026 03:00:00 PM"

    val_in, unit_in = convert_measurement(55.0, "length_mm", "imperial")
    assert unit_in == "in"
    assert abs(val_in - 2.165) < 0.002

    val_rad, unit_rad = convert_measurement(180.0, "angle_deg", "imperial")
    assert unit_rad == "rad"
    assert abs(val_rad - 3.1416) < 0.0005

    val_f, unit_f = convert_measurement(25.0, "temperature_c", "imperial")
    assert unit_f == "°F"
    assert val_f == 77.0


def test_ukrainian_alphabetical_collation() -> None:
    words = ["Їжак", "Іван", "Ґанок", "Гора", "Єнот", "Еней", "Ирій"]
    sorted_uk = sort_texts_localized(words, "uk-UA")
    assert sorted_uk == ["Гора", "Ґанок", "Еней", "Єнот", "Ирій", "Іван", "Їжак"]
