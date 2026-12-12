"""Deterministic checks against hand-written screen readings, never media or a model."""

from pathlib import Path

import pytest

from vidsnap.contracts import Evidence
from vidsnap.recipes.screen import align_steps, markdown_steps, render_markdown


def frame(number: int, text: str, *, seconds: float = 3.5) -> Evidence:
    return Evidence(
        id=f"frame-{number:03d}",
        modality="frame",
        start_seconds=seconds,
        end_seconds=seconds,
        content=text,
        artifact_path=Path("never-opened.jpg"),
    )


def test_markdown_uses_checklist_and_preserves_unseen_steps() -> None:
    steps = markdown_steps("# Setup\nIntro\n1. - OPEN\n2) [x] `Retries=3`\n- [ ] Deploy\n")
    assert steps == ["- OPEN", "Retries=3", "Deploy"]
    result = align_steps(steps, [frame(2, "Retries: 5\nOPEN")])
    assert result.schema_version == "vidsnap.screen/v1"
    assert result.frame_count == 1
    assert [row.status for row in result.steps] == ["review", "conflict", "unseen"]
    assert result.steps[1].citations[0].text == "Retries: 5"
    assert result.steps[1].citations[0].seconds == 3.5
    assert result.steps[1].citations[0].image == "images/frame-002.jpg"
    assert result.steps[-1].citations == []
    assert not result.all_matched


@pytest.mark.parametrize(
    ("claim", "line", "expected"),
    [
        ("Retries is set to 3", "Retries is set to 5", "conflict"),
        ("Retries=3", "Retries: 3", "match"),
        ("Retries=3", "Retries: 30", "conflict"),
        ("Retries=3", "Retries: -3", "conflict"),
        ("Retries=3", "Retries: 3.5", "conflict"),
        ("Retries=3", "Max retries: 3", "review"),
        ("Retries=3", "Retries\\nTimeout: 3", "review"),
        ("Retries=3", "Retry count: 5", "unseen"),
        ("Timeout=50 ms", "Timeout: 50s", "conflict"),
        ("Timeout=50 ms", "Timeout: 50ms", "match"),
        ("Timeout=50", "Timeout: 50 ms", "review"),
        ("Timeout=50", "Timeout: 50 or 90", "review"),
        ("Timeout=50", "Timeout: 50, Retries: 3", "review"),
        ("Model=v3", "Model: v2", "conflict"),
        ("Model=gpt-4.1", "Model: gpt-4.1", "match"),
        ("重试次数设置为３", "重试次数：5", "conflict"),
        ("重试次数=3", "重试次数: 3", "match"),
        ("Queue", "Dequeued", "unseen"),
        ("Save", "Autosave", "unseen"),
        ("Save", "Save changes", "review"),
        ("Save changes", "Save changes", "review"),
        ("切换模型", "切换模型", "review"),
        ("Retries=3", "", "unseen"),
    ],
)
def test_only_an_explicit_setting_can_match_or_conflict(
    claim: str, line: str, expected: str
) -> None:
    report = align_steps([claim], [frame(1, line.replace("\\n", "\n"))])
    assert report.steps[0].status == expected
    assert report.all_matched == (expected == "match")


def test_preserves_contradictory_sightings_in_chronological_order() -> None:
    report = align_steps(
        ["Retries=3"],
        [frame(8, "Retries: 5", seconds=8), frame(1, "Retries: 3", seconds=1)],
    )
    row = report.steps[0]
    assert row.status == "changed"
    assert [c.evidence_id for c in row.citations] == ["frame-001", "frame-008"]
    assert not report.all_matched


def test_duplicate_frames_do_not_vote_down_a_conflict() -> None:
    frames = [frame(i, "Retries: 3", seconds=i) for i in range(1, 9)]
    report = align_steps(["Retries=3"], [*frames, frame(9, "Retries: 5", seconds=9)])
    assert report.steps[0].status == "changed"
    assert [c.seconds for c in report.steps[0].citations] == [1, 9]


def test_does_not_claim_a_temporal_change_within_one_frame() -> None:
    result = align_steps(["Mode=fast"], [frame(1, "Mode: fast\nMode: slow")])
    assert result.steps[0].status == "review"


def test_speech_and_absent_images_cannot_substitute_for_screen_pixels() -> None:
    speech = Evidence(
        id="transcript-001",
        modality="transcript",
        content="Retries=3",
        start_seconds=0,
        end_seconds=5,
    )
    unattached = frame(1, "Retries=3").model_copy(update={"artifact_path": None})
    result = align_steps(["Retries=3"], [speech, unattached])
    assert result.frame_count == 0
    assert result.steps[0].status == "unseen"


def test_rendering_untrusted_screen_text_cannot_insert_links_or_images() -> None:
    result = align_steps(
        ["Click [now](https://example.org)"],
        [frame(1, "Click [now](https://example.org) <img onerror=x>")],
    )
    rendered = render_markdown(result)
    assert "](https:" not in rendered and "<img" not in rendered
    assert "(images/frame-001.jpg)" in rendered
    assert "00:03.500" in rendered
    with pytest.raises(ValueError):
        align_steps(["click"], [frame(1, "click").model_copy(update={"id": "../secret"})])


def test_markdown_bounds_are_not_silent_truncations() -> None:
    assert markdown_steps("Mode=fast\n\nRetries=3") == ["Mode=fast", "Retries=3"]
    for value in ["", "# just a heading", "x" * 501, "- Step\n" * 101, " " * 65537]:
        with pytest.raises(ValueError):
            markdown_steps(value)


def test_agent_json_round_trips_without_accepting_false_success() -> None:
    from vidsnap.contracts.screen import ScreenReport

    report = align_steps(["Retries=3"], [frame(1, "Retries=5")])
    assert ScreenReport.model_validate_json(report.model_dump_json()) == report
    with pytest.raises(ValueError):
        ScreenReport.model_validate({**report.model_dump(), "all_matched": True})


def test_separate_label_and_value_cannot_be_guessed() -> None:
    report = align_steps(["Retries=3"], [frame(1, "Retries:\n3\nRetries: unknown value")])
    assert report.steps[0].status == "review"


def test_redacts_sensitive_assignments_and_rejects_control_characters() -> None:
    for step in ["Password=please-remove", "Click\nOpen", "\x1b[31mx", "x" * 501]:
        with pytest.raises(ValueError):
            align_steps([step], [])
    result = align_steps(["Password"], [frame(1, "Password: please-remove")])
    assert result.steps[0].status == "unseen"
    assert "please-remove" not in result.model_dump_json()


def test_whole_query_beats_a_common_word_and_same_frame_appears_once() -> None:
    report = align_steps(
        ["Chat Trigger", "Create Workflow", "AI Agent", "Click Save", "选择模型"],
        [
            frame(1, "chat\nCreate account\nSave\nSave changes\n选择模型"),
            frame(2, "When chat trigger runs\nChat Trigger\nAIAgent", seconds=6),
        ],
    )
    assert [c.text for c in report.steps[0].citations] == ["Chat Trigger"]
    assert report.steps[1].status == "unseen"
    assert report.steps[2].citations[0].text == "AIAgent"
    assert [c.text for c in report.steps[3].citations] == ["Save"]
    assert report.steps[4].status == "review"


def test_return_to_original_setting_includes_last_observation() -> None:
    frames = [
        frame(1, "Retries: 3", seconds=0),
        frame(2, "Retries: 5", seconds=1),
        frame(3, "Retries: 3", seconds=2),
    ]
    row = align_steps(["Retries=3"], frames).steps[0]
    assert row.status == "changed"
    assert [c.seconds for c in row.citations] == [0, 1, 2]


def test_simultaneous_disagreement_is_ambiguous_even_with_earlier_snapshot() -> None:
    row = align_steps(
        ["Retries=3"],
        [frame(1, "Retries: 3", seconds=1), frame(2, "Retries: 5\nRetries: 3", seconds=3)],
    ).steps[0]
    assert row.status == "review"


def test_numeric_format_does_not_invent_a_different_value() -> None:
    report = align_steps(
        ["Temperature=0.70", "Wait=+3.0 s"], [frame(1, "Temperature: 0.7\nWait: 3s")]
    )
    assert report.all_matched


def test_partial_reading_does_not_turn_an_earlier_unknown_value_into_a_match() -> None:
    row = align_steps(
        ["Layers=12"], [frame(1, "Layers:", seconds=0), frame(2, "Layers: 12", seconds=3)]
    ).steps[0]
    assert row.status == "review"
    assert [item.text for item in row.citations] == ["Layers:", "Layers: 12"]
