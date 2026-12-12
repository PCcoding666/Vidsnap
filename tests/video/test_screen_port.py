"""Offline screen sampling and OCR boundary tests, with no media decoding or models."""

from pathlib import Path

import pytest

from vidsnap.video.probe import FFmpegError, MediaProbe
from vidsnap.video.screen import (
    ScreenMediaPort,
    choose_previews,
    frame_seconds,
    recognized_lines,
    validate_recording,
)


def test_spends_small_frame_budget_across_the_entire_window() -> None:
    # Repeated identical frames should not consume OCR budget. Keep the last scene.
    previews = [b"\x00\x00", b"\x00\x00", b"\x00\xff", b"\x00\x00", b"\xff\xff"]
    picked = choose_previews(previews, start=5, interval=0.5, budget=3)
    assert len(picked) == 3
    assert [c.timestamp for c in picked] == [5, 6, 7]
    assert len(choose_previews(previews * 100, start=0, interval=1, budget=10)) == 10
    assert len(choose_previews(previews[:2], start=0, interval=1, budget=2)) == 1
    assert len(choose_previews(previews, start=0, interval=1, budget=1)) == 1


def test_read_the_first_frame_pts_instead_of_the_requested_seek_time() -> None:
    msg = b"[Parsed_showinfo_1 @ x] n:  0 pts:  126 pts_time:4.2 fmt:yuvj\npts_time:4.25"
    assert frame_seconds(msg) == 4.2
    with pytest.raises(FFmpegError):
        frame_seconds(b"")


def test_only_join_unambiguous_boxes_on_one_line() -> None:
    def box(x: int, y: int, value: str, score: float = 0.99) -> list[object]:
        return [[[x, y], [x + 80, y], [x + 80, y + 20], [x, y + 20]], value, score]

    lines = recognized_lines(
        [
            box(10, 10, "Retries:"),
            box(100, 10, "5"),
            box(10, 60, "Timeout:"),
            box(120, 90, "60"),
            box(10, 120, "Incorrect: 3", 0.45),
            box(10, 160, "Password: remove-me"),
            box(10, 200, "Unrelated:"),
            box(700, 200, "3"),
        ]
    )
    assert "Retries: 5" in lines
    assert "Timeout: 60" not in lines and "Unrelated: 3" not in lines
    assert "remove-me" not in lines and "Incorrect" not in lines
    assert recognized_lines(None) == ""


def test_refuses_nonlocal_and_unsupported_sources(tmp_path: Path) -> None:
    for name in ("file.m3u8", "thing.txt", "frame.jpg", "pipe:0"):
        source = tmp_path / name
        source.touch()
        with pytest.raises(ValueError):
            validate_recording(source)
    with pytest.raises(ValueError):
        validate_recording(tmp_path)
    existing = tmp_path / "sample.MP4"
    existing.touch()
    assert validate_recording(existing) == existing.resolve()


@pytest.mark.asyncio
async def test_window_is_validated_before_scheduling_any_work() -> None:
    port = ScreenMediaPort(start=100, end=None, frames=12)
    probe = MediaProbe(duration_seconds=8.5, fps=20, width=500, height=500, has_audio=True)
    with pytest.raises(ValueError):
        await port.visual_candidates(Path("do-not-open.mp4"), probe)


def test_codec_noise_does_not_spend_the_ocr_budget() -> None:
    picked = choose_previews(
        [bytes([20] * 50), bytes([21] * 50), bytes([19] * 50), bytes([20] * 49 + [40])],
        start=0,
        interval=1,
        budget=24,
    )
    assert [p.timestamp for p in picked] == [0, 3]


def test_timestamp_must_come_from_filter_not_a_metadata_field() -> None:
    message = b"comment: pts_time:32\n[Parsed_showinfo_1 @ 0] n: 0 pts: 0 pts_time:0 fmt:yuv"
    assert frame_seconds(message) == 0


def test_bounded_second_look_is_numeric_and_requires_agreement() -> None:
    boxes = [
        [[[10, y], [90, y], [90, y + 20], [10, y + 20]], label, 0.98]
        for y, label in [(30, "Layers:"), (70, "Jobs:"), (110, "Other:")]
    ]

    def region(crop: tuple[int, int, int, int]) -> tuple[str, float]:
        _, top, right, _ = crop
        if top < 30:
            return "Layers: 8", 0.97
        if top < 70:
            return ("Jobs: 1" if right < 150 else "Jobs: 10"), 0.98
        return "Other: 9", 0.99

    assert recognized_lines(boxes, read_region=region) == "Layers: 8\nJobs:\nOther:"
    for text, score in [
        ("Layers: 5", 0.58),
        ("Different: 5", 0.99),
        ("Layers: unsafe", 0.99),
        ("Layers: 1 / 2", 0.99),
    ]:
        assert recognized_lines(boxes[:1], read_region=lambda _: (text, score)) == "Layers:"


def test_tail_cursor_motion_does_not_displace_a_mid_recording_setting_change() -> None:
    # Two independent screen regions. The cursor keeps moving on a static final page.
    previews = [
        bytes([page, 5 * index])
        for index, page in enumerate(
            [0, 0, 0, 0, 90, 90, 140, 140, 140, 140, 140, 140, 140, 140, 40, 40, 40, 40, 40, 40]
        )
    ]
    picked = choose_previews(previews, start=0, interval=0.5, budget=4)
    assert [item.timestamp for item in picked] == [0, 2, 3, 7]


def test_busy_intro_cannot_consume_all_later_coverage() -> None:
    previews = [bytes([x]) for x in [0, 255, 0, 255, 0, 15, 30, 45, 60, 75, 90, 105]]
    picked = choose_previews(previews, start=0, interval=1, budget=4)
    assert any(item.timestamp >= 6 for item in picked)
