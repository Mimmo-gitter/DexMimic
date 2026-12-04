"""Dual-mode read-only episode summarizer (MF-10, CR-7, BR-C-01).

When external LLM credentials (LLM_API_BASE_URL + LLM_API_KEY) are configured, invokes an
OpenAI-compatible chat completion endpoint with a strict read-only system prompt. Otherwise
(or upon network fallback), generates a detailed localized (uk-UA / en-US) analytical summary
without altering any numerical motor targets.
"""

from __future__ import annotations

import httpx

from app.core.config import settings
from app.core.i18n import SupportedLocale
from app.services.adapters import SummaryResult


class DualModeEpisodeSummarizer:
    """Supports external LLM API summarization and rich offline localized NLG."""

    async def summarize_episode(
        self,
        *,
        session_title: str,
        duration_sec: float,
        mean_error_deg: float | None,
        max_error_deg: float | None,
        status: str,
        event_counts: dict[str, int],
        locale: SupportedLocale = "uk-UA",
    ) -> SummaryResult:
        if settings.llm_api_key and settings.llm_api_base_url:
            llm_result = await self._try_external_llm(
                session_title=session_title,
                duration_sec=duration_sec,
                mean_error_deg=mean_error_deg,
                max_error_deg=max_error_deg,
                status=status,
                event_counts=event_counts,
                locale=locale,
            )
            if llm_result is not None:
                return llm_result

        return self._generate_offline_summary(
            session_title=session_title,
            duration_sec=duration_sec,
            mean_error_deg=mean_error_deg,
            max_error_deg=max_error_deg,
            status=status,
            event_counts=event_counts,
            locale=locale,
        )

    async def _try_external_llm(
        self,
        *,
        session_title: str,
        duration_sec: float,
        mean_error_deg: float | None,
        max_error_deg: float | None,
        status: str,
        event_counts: dict[str, int],
        locale: SupportedLocale,
    ) -> SummaryResult | None:
        lang_label = "Ukrainian" if locale == "uk-UA" else "English"
        prompt = (
            f"Write a concise 2-sentence plain-text summary in {lang_label} for robotic hand "
            f"demonstration '{session_title}': duration={duration_sec:.1f}s, status={status}, "
            f"mean_replay_error={mean_error_deg} deg, max_replay_error={max_error_deg} deg, "
            f"events={event_counts}. Do not invent numbers."
        )
        url = f"{settings.llm_api_base_url.rstrip('/')}/chat/completions"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {settings.llm_api_key}"},
                    json={
                        "model": settings.llm_model_name,
                        "messages": [
                            {
                                "role": "system",
                                "content": (
                                    "You summarize DexMimic telemetry logs "
                                    "strictly read-only (MF-10)."
                                ),
                            },
                            {"role": "user", "content": prompt},
                        ],
                        "temperature": 0.2,
                        "max_tokens": 180,
                    },
                )
            resp.raise_for_status()
            text = resp.json()["choices"][0]["message"]["content"].strip()
            if text:
                return SummaryResult(
                    llm_provider="external_llm",
                    llm_model_name=settings.llm_model_name,
                    summary_text=text,
                )
        except (httpx.HTTPError, KeyError, IndexError, ValueError):
            return None
        return None

    @staticmethod
    def _generate_offline_summary(
        *,
        session_title: str,
        duration_sec: float,
        mean_error_deg: float | None,
        max_error_deg: float | None,
        status: str,
        event_counts: dict[str, int],
        locale: SupportedLocale,
    ) -> SummaryResult:
        events_str = (
            ", ".join(f"{k}={v}" for k, v in sorted(event_counts.items()))
            if event_counts
            else ("відсутні" if locale == "uk-UA" else "none")
        )
        if locale == "uk-UA":
            err_text = (
                f"середня похибка відтворення {mean_error_deg:.2f}° (пікова {max_error_deg:.2f}°)"
                if mean_error_deg is not None and max_error_deg is not None
                else "відліки телеметрії ще не завантажені"
            )
            status_ua = (
                "валідна" if status == "valid" else "помилкова / виключена з навчання (BR-I-01)"
            )
            summary = (
                f"Епізод «{session_title}» ({duration_sec:.1f} с, статус: {status_ua}) зафіксував "
                f"{err_text}. Події безпеки та збоїв: {events_str}. "
                f"[Текстове резюме MF-10 (лише читання); числові цілі сервоприводів не змінюються.]"
            )
        else:
            err_text = (
                f"mean replay error {mean_error_deg:.2f} deg (peak {max_error_deg:.2f} deg)"
                if mean_error_deg is not None and max_error_deg is not None
                else "no telemetry samples recorded yet"
            )
            summary = (
                f"Episode '{session_title}' ({duration_sec:.1f}s, status={status}) achieved "
                f"{err_text}. Logged safety/fault events: {events_str}. "
                f"[Read-only text summary per MF-10; numerical motor targets untouched.]"
            )
        return SummaryResult(
            llm_provider="dexmimic_nlg_offline",
            llm_model_name=f"dexmimic-nlg-{locale}-v1",
            summary_text=summary,
        )
