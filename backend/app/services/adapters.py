"""Pluggable adapter protocols for Lab 3 ML training & optional LLM summarization.

Lab 2 ships deterministic offline stub implementations so the REST API contracts
and database persistence are 100% testable without external API keys or heavy ML
dependencies. Lab 3 swaps in real scikit-learn/PyTorch ONNX training and LLM SDK
clients implementing these exact protocols with zero schema or router changes.
"""

import hashlib
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class TrainingArtifactResult:
    artifact_format: str
    artifact_uri: str
    artifact_sha256: str
    adapter_name: str
    train_frame_count: int | None = None
    train_mae_deg: float | None = None
    train_rmse_deg: float | None = None
    train_r2: float | None = None
    best_lambda: float | None = None
    cv_mae_deg: float | None = None
    inference_latency_ms: float | None = None


@dataclass(frozen=True, slots=True)
class SummaryResult:
    llm_provider: str
    llm_model_name: str
    summary_text: str


class ModelTrainerProtocol(Protocol):
    async def train_candidate(
        self,
        *,
        version_tag: str,
        train_session_ids: list[UUID],
        architecture: str,
    ) -> TrainingArtifactResult: ...


class EpisodeSummarizerProtocol(Protocol):
    async def summarize_episode(
        self,
        *,
        session_title: str,
        duration_sec: float,
        mean_error_deg: float | None,
        max_error_deg: float | None,
        status: str,
        event_counts: dict[str, int],
    ) -> SummaryResult: ...


class StubModelTrainer:
    """Deterministic offline Lab 2 trainer seam (replaced by real ML trainer in Lab 3)."""

    adapter_name = "stub_offline_trainer_v1"

    async def train_candidate(
        self,
        *,
        version_tag: str,
        train_session_ids: list[UUID],
        architecture: str,
    ) -> TrainingArtifactResult:
        digest_input = f"{version_tag}:{architecture}:{sorted(str(s) for s in train_session_ids)}"
        sha256_hex = hashlib.sha256(digest_input.encode("utf-8")).hexdigest()
        return TrainingArtifactResult(
            artifact_format="onnx",
            artifact_uri=f"local://artifacts/models/{version_tag}.onnx",
            artifact_sha256=sha256_hex,
            adapter_name=self.adapter_name,
        )


class StubEpisodeSummarizer:
    """Deterministic offline read-only Lab 2 summarizer seam (replaced by LLM API in Lab 3)."""

    provider = "stub_offline"
    model_name = "dexmimic-stub-v1"

    async def summarize_episode(
        self,
        *,
        session_title: str,
        duration_sec: float,
        mean_error_deg: float | None,
        max_error_deg: float | None,
        status: str,
        event_counts: dict[str, int],
    ) -> SummaryResult:
        err_part = (
            f"mean replay error {mean_error_deg:.2f} deg (peak {max_error_deg:.2f} deg)"
            if mean_error_deg is not None and max_error_deg is not None
            else "no telemetry samples recorded yet"
        )
        events_part = (
            ", ".join(f"{k}={v}" for k, v in sorted(event_counts.items()))
            if event_counts
            else "none"
        )
        summary = (
            f"Episode '{session_title}' ({duration_sec:.1f}s, status={status}) achieved "
            f"{err_part}. Logged safety/fault events: {events_part}. "
            f"[Read-only text summary per MF-10; numerical motor targets untouched.]"
        )
        return SummaryResult(
            llm_provider=self.provider,
            llm_model_name=self.model_name,
            summary_text=summary,
        )


default_model_trainer: ModelTrainerProtocol = StubModelTrainer()
default_episode_summarizer: EpisodeSummarizerProtocol = StubEpisodeSummarizer()
