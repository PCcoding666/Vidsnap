"""Bounded kernel and export acceptance using hand-built ports, without actual media."""

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from vidsnap.contracts.screen import ScreenReport
from vidsnap.recipes.screen_run import inspect_recording
from vidsnap.video.probe import ExtractedFrame, FFmpegMediaPort, MediaProbe
from vidsnap.video.sampling import FrameCandidate


class SampleMedia(FFmpegMediaPort):
    async def probe(self, source: Path) -> MediaProbe:
        return MediaProbe(duration_seconds=10, fps=20, width=500, height=500, has_audio=True)

    async def visual_candidates(self, source: Path, probe: MediaProbe) -> list[FrameCandidate]:
        return [
            FrameCandidate(timestamp=float(i), score=1, perceptual_hash=str(i))
            for i in (1, 4, 7, 9)
        ]

    async def extract_frames(
        self, source: Path, candidates: Sequence[FrameCandidate], output_dir: Path
    ) -> list[ExtractedFrame]:
        output_dir.mkdir(parents=True)
        frames = []
        for candidate in candidates:
            path = output_dir / f"record-{int(candidate.timestamp)}.jpg"
            path.write_text("placeholder")
            frames.append(ExtractedFrame(path, candidate.timestamp, candidate.perceptual_hash))
        return frames


class TextPort:
    async def read(self, path: Path) -> str:
        return {
            "record-1": "Retries: 3",
            "record-4": "Mode: fast",
            "record-7": "Retries: 5",
            "record-9": "End",
        }[path.stem]


@pytest.mark.asyncio
async def test_one_local_tool_cites_only_retained_frames_and_no_audio_or_models(
    tmp_path: Path,
) -> None:
    video = tmp_path / "private-recording.mp4"
    video.touch()
    out, bundle = tmp_path / "docs", tmp_path / "run" / "first"
    report = await inspect_recording(
        video,
        ["Retries=3", "Deploy"],
        out,
        bundle,
        media=SampleMedia(),
        reader=TextPort(),
        frames=4,
    )
    assert [s.status for s in report.steps] == ["changed", "unseen"]
    assert sorted(p.name for p in (out / "images").iterdir()) == ["frame-001.jpg", "frame-003.jpg"]
    assert (out / "images/frame-003.jpg").read_text() == "placeholder"
    assert "00:07.000" in (out / "evidence.md").read_text()
    assert ScreenReport.model_validate_json((out / "evidence.json").read_text()) == report
    assert ScreenReport.model_validate_json((bundle / "result.json").read_text()) == report
    events = (bundle / "events.jsonl").read_text()
    assert "Retries" not in events and "private-recording" not in events
    assert "model.request" not in events and "transcribe_audio" not in events
    assert "sample_evidence" in events and "recipe/screen" in events
    assert json.loads((bundle / "manifest.json").read_text())["terminal_state"] == "SUCCEEDED"
    with pytest.raises(ValueError):
        await inspect_recording(
            video, ["x"], out, tmp_path / "second", media=SampleMedia(), reader=TextPort()
        )
    assert not (tmp_path / "second").exists()


@pytest.mark.asyncio
async def test_failure_leaves_a_private_failed_run_and_no_export(tmp_path: Path) -> None:
    class Broken:
        async def read(self, path: Path) -> str:
            raise RuntimeError("MUST-NOT-LEAK")

    video = tmp_path / "v.mp4"
    video.touch()
    out, bundle = tmp_path / "out", tmp_path / "run"
    with pytest.raises(RuntimeError) as error:
        await inspect_recording(
            video, ["Mode=fast"], out, bundle, media=SampleMedia(), reader=Broken()
        )
    assert "MUST-NOT-LEAK" not in str(error.value)
    assert not out.exists()
    assert json.loads((bundle / "manifest.json").read_text())["terminal_state"] == "FAILED"
    assert "MUST-NOT-LEAK" not in (bundle / "events.jsonl").read_text()


@pytest.mark.asyncio
async def test_reserved_limit_does_not_scan_other_windows(tmp_path: Path) -> None:
    video = tmp_path / "v.mp4"
    video.touch()
    out, bundle = tmp_path / "docs", tmp_path / "run"
    report = await inspect_recording(
        video,
        ["Retries=3"],
        out,
        bundle,
        media=SampleMedia(),
        reader=TextPort(),
        start=5,
        end=9,
        frames=1,
    )
    assert report.frame_count == 1
    assert report.steps[0].status == "conflict"
    assert report.steps[0].citations[0].seconds == 7


@pytest.mark.asyncio
async def test_private_folders_and_a_tampered_reading_do_not_pass(
    tmp_path: Path,
) -> None:
    import os

    from vidsnap.eval.attribution import read_evidence
    from vidsnap.recipes.screen_run import ScreenTask

    video = tmp_path / "private.mp4"
    video.touch()
    out, bundle = tmp_path / "notes", tmp_path / "run"
    report = await inspect_recording(
        video, ["Mode=fast"], out, bundle, media=SampleMedia(), reader=TextPort()
    )
    task = ScreenTask(["Mode=fast"])
    evidence = read_evidence(bundle)
    probe = await SampleMedia().probe(video)
    assert task.verify(report, evidence, probe).passed
    report.steps[0].citations[0].text = "Mode: slow"
    assert not task.verify(report, evidence, probe).passed
    if os.name == "posix":
        assert out.stat().st_mode & 0o077 == 0
        assert bundle.stat().st_mode & 0o077 == 0
