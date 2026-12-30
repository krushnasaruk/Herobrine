"""The real local embedding and speech models; skipped where their files are not present."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from app.ai.stt import WHISPER_REPOSITORY, WHISPER_REVISION, build_stt_provider
from app.api.container import build_default_container
from app.core.config import Settings
from app.core.errors import ValidationAppError
from app.embeddings.providers.local_e5 import E5_FILES, E5_REPOSITORY, E5_REVISION
from tests.agent_scenario import job_of, submit
from tests.official_seed import seed_official

pytestmark = pytest.mark.integration

hub = pytest.importorskip("huggingface_hub")


def _need(repository: str, revision: str, filename: str) -> None:
    if not isinstance(hub.try_to_load_from_cache(repository, filename, revision=revision), str):
        pytest.skip("Local model not downloaded; run python -m app.ai.local_models.")


# Worded for this test; none of these sentences is in the organisers' history.
RETRIEVAL_CASES = [
    ("c006", "आमच्या भागात आठवडाभरापासून कचरा उचललेला नाही."),
    ("c008", "गटार तुंबल्याने घाण पाणी घरासमोर साचले आहे."),
    ("c003", "पानी की पाइपलाइन फूट गई है और पानी बह रहा है।"),
    ("c024", "मवेशियों के डॉक्टर उपलब्ध नहीं हैं।"),
    ("c001", "There is a deep hole in the road outside the school."),
    ("c021", "Passengers stand in the rain as the bus shelter has collapsed."),
]


async def test_real_e5_retrieves_relevant_cases_in_three_languages() -> None:
    _need(E5_REPOSITORY, E5_REVISION, E5_FILES[0])
    container = build_default_container(
        Settings.for_testing(persistence_backend="memory", embedding_provider="local_e5")
    )
    await seed_official(container, history=True)
    for category, query in RETRIEVAL_CASES:
        package = await container.historical_retrieval_service.retrieve_evidence(
            query_text=query, actor_id="test", category_code=category
        )
        assert package.results, query
        assert {hit.category_code for hit in package.results} == {category}, query
        assert package.embedding_model.endswith(f"@{E5_REVISION[:12]}")
        assert set(package.evidence_summary.source_case_ids) == {
            hit.historical_case_id for hit in package.results
        }
    # Something no authority handles finds no precedent at all.
    for unrelated in ("मला एक कविता लिहून दे.", "How do I bake a chocolate cake?"):
        package = await container.historical_retrieval_service.retrieve_evidence(
            query_text=unrelated, actor_id="test"
        )
        assert package.results == ()


# Same place and category, different problem. e5 scores the first pair above most true duplicates.
DIFFERENT_PROBLEMS = [
    (
        "c001",
        "The road near the police station is full of holes.",
        "The road near the post office is full of holes.",
    ),
    ("c009", "मंदिराजवळचा दिवा बंद आहे.", "बँकेजवळचा दिवा बंद आहे."),
    (
        "c004",
        "No water in our taps for four days.",
        "Tap water comes only at 3 am with very low pressure.",
    ),
]


@pytest.mark.parametrize(("category", "first", "second"), DIFFERENT_PROBLEMS)
async def test_real_e5_never_drops_a_field_visit_without_an_officer(
    category: str, first: str, second: str
) -> None:
    _need(E5_REPOSITORY, E5_REVISION, E5_FILES[0])
    container = build_default_container(
        Settings.for_testing(persistence_backend="memory", embedding_provider="local_e5")
    )
    await seed_official(container)
    await submit(container, category=category, description=first, user="1")
    other = await submit(container, category=category, description=second, user="2")
    await container.post_submission_workflow.run_due()
    steps = (await job_of(container, other)).checkpoint
    visited = steps.get("action", {}).get("outcome") == "executed"
    assert visited or steps["review"]["requires_human_review"] is True


@pytest.mark.skipif(sys.platform != "win32", reason="Uses the offline Windows voice.")
async def test_real_whisper_hears_the_words_and_refuses_silence(tmp_path: Path) -> None:
    _need(WHISPER_REPOSITORY, WHISPER_REVISION, "model.bin")
    speech, silence = tmp_path / "speech.wav", tmp_path / "silence.wav"
    script = (
        "Add-Type -AssemblyName System.Speech;"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        f"$s.SetOutputToWaveFile('{speech}');"
        "$s.Speak('The street light near the bus stand has been broken for ten days.');"
        "$s.Dispose()"
    )
    subprocess.run(  # noqa: S603 - fixed command, test-owned path
        ["powershell", "-NoProfile", "-Command", script],  # noqa: S607
        check=True,
        timeout=60,
    )
    data = speech.read_bytes()
    silence.write_bytes(data[:44] + b"\x00" * (len(data) - 44))
    provider = build_stt_provider(Settings.for_testing(stt_provider="local_whisper"))
    heard = await provider.transcribe(
        audio_bytes=data, filename="speech.wav", content_type="audio/wav"
    )
    assert not heard.is_mock
    assert heard.detected_language is not None and heard.detected_language.value == "en"
    text = heard.transcript.lower().replace("streetlight", "street light")
    assert "street light" in text and "bus" in text and "broken" in text
    with pytest.raises(ValidationAppError) as refused:
        await provider.transcribe(
            audio_bytes=silence.read_bytes(), filename="s.wav", content_type="audio/wav"
        )
    assert refused.value.code == "empty_transcript"
