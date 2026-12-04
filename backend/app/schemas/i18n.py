from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.i18n import SupportedLocale, UnitSystem


class LocaleMetadataRead(BaseModel):
    locale: str
    language: str
    charset: str
    text_direction: Literal["ltr", "rtl"]
    decimal_separator: str
    date_format: str
    time_format: str


class ConvertedHardwareSpec(BaseModel):
    name: str
    metric_value: float
    metric_unit: str
    converted_value: float
    converted_unit: str


class LocaleContextResponse(BaseModel):
    metadata: LocaleMetadataRead
    unit_system: UnitSystem
    timestamps: dict[str, str]
    localized_messages: dict[str, str]
    sample_hardware_specs: list[ConvertedHardwareSpec]
    rtl_preview_direction: Literal["ltr", "rtl"]


class UserPreferencesRead(BaseModel):
    preferred_locale: SupportedLocale
    preferred_timezone: str
    preferred_unit_system: UnitSystem
    updated_at: datetime


class UserPreferencesUpdate(BaseModel):
    preferred_locale: SupportedLocale | None = None
    preferred_timezone: str | None = Field(default=None, min_length=1, max_length=64)
    preferred_unit_system: UnitSystem | None = None


class SortPreviewRequest(BaseModel):
    items: list[str] = Field(..., min_length=1, max_length=200)
    locale: SupportedLocale = "uk-UA"


class SortPreviewResponse(BaseModel):
    locale: SupportedLocale
    charset: str = "UTF-8"
    text_direction: Literal["ltr", "rtl"]
    sorted_items: list[str]
