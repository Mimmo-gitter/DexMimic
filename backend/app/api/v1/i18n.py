from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.i18n import (
    SupportedLocale,
    UnitSystem,
    convert_measurement,
    format_datetime_localized,
    get_locale_metadata,
    get_text_direction,
    negotiate_locale,
    sort_texts_localized,
    translate,
    validate_timezone,
)
from app.models.user import User
from app.schemas.i18n import (
    ConvertedHardwareSpec,
    LocaleContextResponse,
    LocaleMetadataRead,
    SortPreviewRequest,
    SortPreviewResponse,
    UserPreferencesRead,
    UserPreferencesUpdate,
)

router = APIRouter(prefix="/i18n", tags=["Internationalization & Localization (uk-UA / en-US)"])


@router.get(
    "/locale",
    response_model=LocaleContextResponse,
    summary="Inspect negotiated locale, UTF-8 messages, UTC/local timestamps, and unit conversions",
)
async def get_locale_context(
    current_user: Annotated[User, Depends(get_current_user)],
    lang: str | None = Query(default=None, description="Explicit locale override (uk-UA or en-US)"),
    tz: str | None = Query(default=None, description="IANA timezone override (e.g. Europe/Kyiv)"),
    units: UnitSystem | None = Query(default=None, description="metric or imperial"),
    rtl_probe: str = Query(
        default="ar",
        description="Optional BCP-47 tag to inspect bidirectional direction classification",
    ),
    accept_language: Annotated[str | None, Header()] = None,
) -> LocaleContextResponse:
    locale: SupportedLocale = negotiate_locale(
        lang_param=lang,
        accept_language=accept_language,
        user_preferred_locale=current_user.preferred_locale,
    )
    timezone_name = tz or current_user.preferred_timezone or "Europe/Kyiv"
    try:
        validate_timezone(timezone_name)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    unit_system: UnitSystem = units or (
        "imperial" if current_user.preferred_unit_system == "imperial" else "metric"
    )
    now_utc = datetime.now(UTC)
    timestamps = format_datetime_localized(now_utc, locale=locale, timezone_name=timezone_name)

    flex_len_val, flex_len_unit = convert_measurement(55.0, "length_mm", unit_system)
    max_ang_val, max_ang_unit = convert_measurement(80.0, "angle_deg", unit_system)
    max_spd_val, max_spd_unit = convert_measurement(120.0, "angular_speed_deg_s", unit_system)
    flat_res_val, flat_res_unit = convert_measurement(25000.0, "resistance_ohm", unit_system)

    return LocaleContextResponse(
        metadata=LocaleMetadataRead(**get_locale_metadata(locale)),
        unit_system=unit_system,
        timestamps=timestamps,
        localized_messages={
            "app.title": translate("app.title", locale),
            "drift.healthy": translate("drift.healthy", locale),
            "model.status.approved": translate("model.status.approved", locale),
            "model.status.rejected": translate("model.status.rejected", locale),
            "session.status.failed_excluded": translate("session.status.failed_excluded", locale),
        },
        sample_hardware_specs=[
            ConvertedHardwareSpec(
                name="Spectra Symbol Flex Sensor Length",
                metric_value=55.0,
                metric_unit="mm",
                converted_value=flex_len_val,
                converted_unit=flex_len_unit,
            ),
            ConvertedHardwareSpec(
                name="Hand Max Safe Flexion Angle",
                metric_value=80.0,
                metric_unit="deg",
                converted_value=max_ang_val,
                converted_unit=max_ang_unit,
            ),
            ConvertedHardwareSpec(
                name="Hand Max Safe Angular Speed",
                metric_value=120.0,
                metric_unit="deg/s",
                converted_value=max_spd_val,
                converted_unit=max_spd_unit,
            ),
            ConvertedHardwareSpec(
                name="Nominal Flat Flex Resistance",
                metric_value=25.0,
                metric_unit="kOhm",
                converted_value=flat_res_val,
                converted_unit=flat_res_unit,
            ),
        ],
        rtl_preview_direction=get_text_direction(rtl_probe),
    )


@router.get(
    "/preferences",
    response_model=UserPreferencesRead,
    summary="Read authenticated user's persisted i18n preferences",
)
async def get_user_preferences(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserPreferencesRead:
    locale: SupportedLocale = "en-US" if current_user.preferred_locale == "en-US" else "uk-UA"
    units: UnitSystem = "imperial" if current_user.preferred_unit_system == "imperial" else "metric"
    return UserPreferencesRead(
        preferred_locale=locale,
        preferred_timezone=current_user.preferred_timezone,
        preferred_unit_system=units,
        updated_at=current_user.updated_at,
    )


@router.patch(
    "/preferences",
    response_model=UserPreferencesRead,
    summary="Update authenticated user's preferred locale, timezone, and unit system",
)
async def update_user_preferences(
    payload: UserPreferencesUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserPreferencesRead:
    if payload.preferred_locale is not None:
        current_user.preferred_locale = payload.preferred_locale
    if payload.preferred_timezone is not None:
        try:
            validate_timezone(payload.preferred_timezone)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
        current_user.preferred_timezone = payload.preferred_timezone
    if payload.preferred_unit_system is not None:
        current_user.preferred_unit_system = payload.preferred_unit_system

    await db.commit()
    await db.refresh(current_user)
    return await get_user_preferences(current_user)


@router.post(
    "/sort-preview",
    response_model=SortPreviewResponse,
    summary="Demonstrate locale-specific alphabetical collation (uk-UA vs en-US)",
)
async def preview_collation_sort(
    payload: SortPreviewRequest,
    _current_user: Annotated[User, Depends(get_current_user)],
) -> SortPreviewResponse:
    return SortPreviewResponse(
        locale=payload.locale,
        text_direction=get_text_direction(payload.locale),
        sorted_items=sort_texts_localized(payload.items, payload.locale),
    )
