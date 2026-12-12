"""Exercise note v1 through the public CLI, offline with synthetic media and replies."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from tests.ansi import strip_ansi
from vidsnap.cli import app
from vidsnap.eval.adapters import FakeMedia


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    for name in (
        "VIDSNAP_QWEN_API_KEY",
        "QWEN_API_KEY",
        "VIDSNAP_DASHSCOPE_API_KEY",
        "DASHSCOPE_API_KEY",
        "VIDSNAP_QWEN_MODEL",
        "VIDSNAP_QWEN_ENDPOINT",
        "VIDSNAP_RUNS_ROOT",
        "VIDSNAP_PRICE_TABLE",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(shutil, "which", lambda tool: f"/offline/{tool}")
    Path("One lesson.mp4").write_bytes(b"synthetic video placeholder")

    async def refuse(*args: object, **kwargs: object) -> None:
        pytest.fail("unexpected network access")

    monkeypatch.setattr(httpx.AsyncClient, "send", refuse)


def invoke(*options: str):
    return CliRunner().invoke(app, ["note", "One lesson.mp4", *options])


def test_note_is_discoverable_without_installing_a_server() -> None:
    result = CliRunner().invoke(app, ["note", "--help"])
    assert result.exit_code == 0, result.output
    help_text = strip_ansi(result.output)
    for term in ("notes.md", "--output-dir", "--runs-root", "--language"):
        assert term in help_text


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, "VIDSNAP_QWEN_API_KEY"),
        ({"VIDSNAP_QWEN_ENDPOINT": "dashscope"}, "VIDSNAP_DASHSCOPE_API_KEY"),
        ({"VIDSNAP_QWEN_ENDPOINT": "unregistered"}, "VIDSNAP_QWEN_ENDPOINT"),
        ({"VIDSNAP_QWEN_MODEL": "mock"}, "model"),
        ({"VIDSNAP_QWEN_MODEL": "qwen3.8-omni-flash"}, "dashscope"),
    ],
)
def test_invalid_configuration_never_starts_a_run(
    monkeypatch: pytest.MonkeyPatch, env: dict[str, str], expected: str
) -> None:
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    result = invoke()
    assert result.exit_code == 2
    assert expected in strip_ansi(result.output)
    assert not Path("run").exists()
    assert not Path("One lesson-notes").exists()


def test_missing_ffmpeg_is_actionable_before_a_paid_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIDSNAP_QWEN_API_KEY", "placeholder")
    monkeypatch.setattr(shutil, "which", lambda tool: None)
    result = invoke()
    assert result.exit_code == 2
    assert "ffmpeg" in result.output and "ffprobe" in result.output
    assert not Path("run").exists()


def test_existing_notes_are_never_overwritten(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIDSNAP_QWEN_API_KEY", "placeholder")
    target = Path("One lesson-notes")
    target.mkdir()
    draft = target / "notes.md"
    draft.write_text("my edits")
    result = invoke()
    assert result.exit_code == 2
    assert "--output-dir" in strip_ansi(result.output)
    assert draft.read_text() == "my edits"
    assert not Path("run").exists()


def test_notes_and_private_run_files_must_stay_separate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIDSNAP_QWEN_API_KEY", "placeholder")
    result = invoke("-o", "share", "--runs-root", "share/private")
    assert result.exit_code == 2
    assert "--runs-root" in strip_ansi(result.output)
    assert not Path("share").exists()


def simulate_run(
    monkeypatch: pytest.MonkeyPatch,
    *,
    citation: str = "frame-001",
    status: int = 200,
    body: str = "Choose the date column.",
    caption: str = "Filter menu",
) -> None:
    from vidsnap.recipes import note

    monkeypatch.setenv("VIDSNAP_DASHSCOPE_API_KEY", "do-not-echo")
    monkeypatch.setenv("VIDSNAP_QWEN_ENDPOINT", "dashscope")
    monkeypatch.setattr(
        note, "FFmpegMediaPort", lambda: FakeMedia(duration_seconds=160, has_audio=True)
    )
    monkeypatch.setattr("vidsnap.eval.adapters._FAKE_JPEG", b"synthetic-frame-" * 6)

    async def respond(
        self: httpx.AsyncClient, request: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        if "multimodal-generation" in request.url.path:
            return httpx.Response(200, request=request, json={"output": {"text": "Filter rows."}})
        if status != 200:
            return httpx.Response(status, request=request, text="do-not-echo")
        content = {
            "title": "Filter a table",
            "intro": "Keep the source sheet intact.",
            "takeaways": ["Use a filter view."],
            "sections": [
                {
                    "heading": "Select rows",
                    "body": body,
                    "figures": [
                        {"caption": caption, "timestamp_seconds": 80, "evidence_id": citation}
                    ],
                }
            ],
            "summary": "Check the visible rows.",
        }
        return httpx.Response(
            200, request=request, json={"choices": [{"message": {"content": json.dumps(content)}}]}
        )

    monkeypatch.setattr(httpx.AsyncClient, "send", respond)


def test_note_exports_the_captured_frame_with_its_actual_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    simulate_run(monkeypatch)
    result = invoke("--language", "en", "--runs-root", "private")
    assert result.exit_code == 0, result.output
    target = Path("One lesson-notes")
    assert "notes.md" in result.output
    markdown = (target / "notes.md").read_text()
    assert "# Filter a table" in markdown and "Use a filter view." in markdown
    assert "## Takeaways" in markdown and "Choose the date column." in markdown
    assert "![Filter menu](images/fig-01.jpg)" in markdown
    # The model supplied 80 seconds, but the first frame starts at 10 seconds.
    assert "00:00:10" in markdown and "00:01:20" not in markdown
    assert (target / "images/fig-01.jpg").read_bytes() == b"synthetic-frame-" * 6
    assert sorted(p.name for p in target.iterdir()) == ["images", "notes.md"]
    record = json.loads(Path("private/index.jsonl").read_text())
    assert record["command"] == "note" and record["terminal_state"] == "SUCCEEDED"
    assert record["recipe"] == "recipe/note"
    bundle = next(Path("private").glob("*/manifest.json")).parent
    header = json.loads((bundle / "events.jsonl").read_text().splitlines()[0])
    assert header["payload"]["recipe"] == {"id": "recipe/note", "version": "v1"}
    assert str(bundle.resolve()) in result.output
    assert "do-not-echo" not in result.output + markdown + (bundle / "events.jsonl").read_text()


def test_default_note_is_chinese_and_accepts_an_explicit_folder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    simulate_run(monkeypatch)
    result = invoke("-o", "my notes")
    assert result.exit_code == 0, result.output
    assert "## 核心要点" in Path("my notes/notes.md").read_text()


@pytest.mark.parametrize(("citation", "status"), [("frame-999", 200), ("frame-001", 401)])
def test_unverified_note_never_appears_as_a_finished_export(
    monkeypatch: pytest.MonkeyPatch, citation: str, status: int
) -> None:
    simulate_run(monkeypatch, citation=citation, status=status)
    result = invoke("-o", "draft")
    assert result.exit_code == 1, result.output
    assert "do-not-echo" not in result.output
    assert not Path("draft/notes.md").exists()
    record = json.loads(Path("run/index.jsonl").read_text())
    assert record["terminal_state"] != "SUCCEEDED"
    assert record["terminal_state"] in result.output
    assert "run/" in result.output


def test_untrusted_prose_cannot_insert_remote_images_or_html(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    simulate_run(
        monkeypatch,
        body="![ad](https://example.invalid/x)\n<img src=x>\n# Fake heading",
        caption="x](https://example.invalid/x) ![ad",
    )
    result = invoke("-o", "safe")
    assert result.exit_code == 0, result.output
    text = Path("safe/notes.md").read_text()
    assert "](https://" not in text and "<img" not in text
    assert "\n# Fake" not in text
    assert text.count("](images/fig-01.jpg)") == 1


def test_missing_frame_never_falls_back_to_an_uncaptured_image(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    simulate_run(monkeypatch)
    monkeypatch.setattr("vidsnap.eval.adapters._FAKE_JPEG", b"short")
    result = invoke("-o", "draft")
    assert result.exit_code == 1, result.output
    assert not Path("draft").exists()
    record = json.loads(Path("run/index.jsonl").read_text())
    assert record["bundle_terminal_state"] == "SUCCEEDED"
    assert record["terminal_state"] == "FAILED"
    assert "frames" in result.output


def test_token_plan_audio_needs_its_own_speech_key(monkeypatch: pytest.MonkeyPatch) -> None:
    simulate_run(monkeypatch)
    monkeypatch.delenv("VIDSNAP_QWEN_ENDPOINT")
    monkeypatch.delenv("VIDSNAP_DASHSCOPE_API_KEY")
    monkeypatch.setenv("VIDSNAP_QWEN_API_KEY", "placeholder")
    result = invoke("-o", "draft")
    assert result.exit_code == 1, result.output
    assert "VIDSNAP_DASHSCOPE_API_KEY" in result.output
    assert not Path("draft").exists()
    assert "placeholder" not in result.output


def test_unsupported_note_language_does_not_start_a_run() -> None:
    result = invoke("--language", "xx")
    assert result.exit_code == 2
    assert "--language" in strip_ansi(result.output)
    assert not Path("run").exists()


def test_missing_video_shows_usage_instead_of_a_cli_exception() -> None:
    result = CliRunner().invoke(app, ["note", "missing.mp4"])
    assert result.exit_code == 2
    assert "missing.mp4" in strip_ansi(result.output)
    assert not Path("run").exists()
