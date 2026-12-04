from uuid import uuid4

from app.services.adapters import StubEpisodeSummarizer, StubModelTrainer


async def test_stub_model_trainer_is_order_independent_and_deterministic() -> None:
    trainer = StubModelTrainer()
    s1, s2 = uuid4(), uuid4()

    r1 = await trainer.train_candidate(
        version_tag="v0.4.0",
        train_session_ids=[s1, s2],
        architecture="mlp_6dof_v1",
    )
    r2 = await trainer.train_candidate(
        version_tag="v0.4.0",
        train_session_ids=[s2, s1],
        architecture="mlp_6dof_v1",
    )

    assert r1 == r2
    assert r1.artifact_format == "onnx"
    assert r1.artifact_uri == "local://artifacts/models/v0.4.0.onnx"
    assert len(r1.artifact_sha256) == 64
    assert r1.adapter_name == "stub_offline_trainer_v1"


async def test_stub_episode_summarizer_with_metrics_and_empty_state() -> None:
    summarizer = StubEpisodeSummarizer()

    res_with_metrics = await summarizer.summarize_episode(
        session_title="Grasp Trial #1",
        duration_sec=12.34,
        mean_error_deg=2.3718,
        max_error_deg=4.16,
        status="valid",
        event_counts={"wireless_drop": 1, "contact_halt": 2},
    )
    assert res_with_metrics.llm_provider == "stub_offline"
    assert "mean replay error 2.37 deg (peak 4.16 deg)" in res_with_metrics.summary_text
    assert "contact_halt=2, wireless_drop=1" in res_with_metrics.summary_text
    assert "MF-10" in res_with_metrics.summary_text

    res_empty = await summarizer.summarize_episode(
        session_title="Empty Trial",
        duration_sec=5.0,
        mean_error_deg=None,
        max_error_deg=None,
        status="valid",
        event_counts={},
    )
    assert "no telemetry samples recorded yet" in res_empty.summary_text
    assert "Logged safety/fault events: none." in res_empty.summary_text
