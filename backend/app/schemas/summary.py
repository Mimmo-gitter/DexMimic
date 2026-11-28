from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class EpisodeSummaryCreate(BaseModel):
    llm_provider: str = Field(default="stub_offline", min_length=2, max_length=64)
    llm_model_name: str = Field(default="dexmimic-stub-v1", min_length=2, max_length=64)
    summary_text: str | None = Field(
        default=None,
        description=(
            "Provide custom summary text or omit to invoke the pluggable LLM summarizer adapter."
        ),
    )


class EpisodeSummaryUpdate(BaseModel):
    llm_provider: str | None = Field(default=None, min_length=2, max_length=64)
    llm_model_name: str | None = Field(default=None, min_length=2, max_length=64)
    summary_text: str = Field(..., min_length=5)


class EpisodeSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    session_id: UUID
    llm_provider: str
    llm_model_name: str
    summary_text: str
    generated_by: UUID
    generated_at: datetime
