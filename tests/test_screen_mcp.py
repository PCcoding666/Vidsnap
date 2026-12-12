"""The local host chooses both roots. An agent cannot direct reads or writes elsewhere."""

from pathlib import Path

import pytest

from tests.recipes.test_screen_run import SampleMedia, TextPort
from vidsnap.screen_mcp import ScreenWorkspace, screen_demo


def test_synthetic_tool_exposes_no_paths() -> None:
    report = screen_demo()
    assert report["synthetic"] is True and report["all_matched"] is False
    assert "report_dir" not in report


@pytest.mark.asyncio
async def test_agent_scope_and_bounded_output(tmp_path: Path) -> None:
    media, exports = tmp_path / "allowed", tmp_path / "generated"
    media.mkdir()
    outside = tmp_path / "private.mp4"
    outside.touch()
    (media / "escape.mp4").symlink_to(outside)
    (media / "guide.mp4").touch()
    tool = ScreenWorkspace(media, exports, media=SampleMedia(), reader=TextPort())
    for source in (
        "../private.mp4",
        str(outside),
        "https://example.org/f.mp4",
        "escape.mp4",
        "missing.mp4",
        "./../private.mp4",
        "file:private.mp4",
        "not-a-video",
    ):
        with pytest.raises(ValueError) as error:
            await tool.screen_evidence(source, ["Save"])
        assert str(outside) not in str(error.value)
    for steps in [[], ["x"] * 101, ["password=hidden"]]:
        with pytest.raises(ValueError):
            await tool.screen_evidence("guide.mp4", steps)
    assert not exports.exists()
    result = await tool.screen_evidence("guide.mp4", ["Mode=fast", "Retries=3"])
    assert [item["status"] for item in result["steps"]] == ["match", "changed"]
    report_dir = Path(result["report_dir"])
    assert report_dir.is_relative_to(exports)
    assert (report_dir / "evidence.md").is_file()
    assert (report_dir / result["steps"][0]["citations"][0]["image"]).is_file()
    assert str(media) not in str(result)
    again = await tool.screen_evidence("guide.mp4", ["Mode=fast"], frames=2)
    assert result["report_dir"] != again["report_dir"]


def test_never_mix_outputs_into_agent_source_scope(tmp_path: Path) -> None:
    for output in (tmp_path, tmp_path / "generated", tmp_path.parent):
        with pytest.raises(ValueError):
            ScreenWorkspace(tmp_path, output)
