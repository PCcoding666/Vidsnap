"""Local-only agent interface, errors and an entirely synthetic quick start."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from vidsnap.cli import app


def test_try_verification_without_video_model_or_output_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["verify", "--demo", "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert data["schema_version"] == "vidsnap.screen/v1"
    assert data["synthetic"] and not data["all_matched"]
    assert [row["status"] for row in data["steps"]] == ["match", "conflict", "unseen"]
    assert data["steps"][1]["citations"][0]["text"] == "Retries: 5"
    assert data["steps"][1]["citations"][0]["image"] is None
    strict = runner.invoke(app, ["verify", "--demo", "--strict"])
    assert strict.exit_code == 3
    assert "Retries: 5" in strict.stdout and "conflict" in strict.stdout
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("cmd", ["find", "verify", "align"])
def test_screen_help_describes_local_use(cmd: str) -> None:
    result = CliRunner().invoke(app, [cmd, "--help"])
    assert result.exit_code == 0
    assert "local" in result.stdout.lower()


def test_refuses_invalid_requests_before_starting_a_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("source.mp4").touch()
    Path("guide.md").write_text("- Mode=fast")
    Path("prior").mkdir()
    Path("prior/out").write_text("keep")
    for args in [
        ["verify"],
        ["verify", "source.mp4"],
        ["verify", "--demo", "source.mp4"],
        ["verify", "--demo", "--doc", "guide.md"],
        ["align", "source.mp4", "--steps", "guide.md", "-o", "prior"],
        ["align", "source.mp4", "--steps", "guide.md", "-o", "run/out"],
        ["find", "source.mp4", "Mode", "--frames", "97"],
        ["find", "source.mp4", "Mode", "--start", "4", "--end", "2"],
        ["find", "source.mp4", "Mode", "--start", "nan"],
        ["find", "guide.md", "Mode"],
        ["find", "source.mp4", "  "],
    ]:
        result = CliRunner().invoke(app, args)
        assert result.exit_code == 2, (args, result.output)
    assert not Path("run").exists()
    assert Path("prior/out").read_text() == "keep"


def test_real_commands_with_recorded_ports_produce_relocatable_agent_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.recipes.test_screen_run import SampleMedia, TextPort
    from vidsnap.recipes import screen_run

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(screen_run, "ScreenMediaPort", lambda **kwargs: SampleMedia())
    monkeypatch.setattr(screen_run, "RapidScreenReader", TextPort)
    monkeypatch.setattr(screen_run.shutil, "which", lambda _: "local")
    monkeypatch.delenv("VIDSNAP_RUNS_ROOT", raising=False)
    Path("session.mp4").touch()
    Path("steps.md").write_text("- Mode=fast\n- Retries=3")
    for name, args, exit_code in [
        ("verify", ["--doc", "steps.md", "--strict"], 3),
        ("find", ["Mode"], 0),
        ("align", ["--steps", "steps.md"], 0),
    ]:
        result = CliRunner().invoke(app, [name, "session.mp4", *args, "--json"])
        assert result.exit_code == exit_code, result.output
        data = json.loads(result.stdout)
        folder = Path("session-" + name)
        assert data == json.loads((folder / "evidence.json").read_text())
        assert data["steps"][0]["citations"][0]["seconds"] == 4
        assert (folder / data["steps"][0]["citations"][0]["image"]).is_file()
        assert "session.mp4" not in result.stdout
        if name == "verify":
            assert data["steps"][1]["status"] == "changed"
        if name == "find":
            assert data["steps"][0]["status"] == "review"
    records = [json.loads(line) for line in Path("run/index.jsonl").read_text().splitlines()]
    assert [r["command"] for r in records] == ["verify", "find", "align"]
    assert all(r["recipe"] == "recipe/screen" for r in records)
