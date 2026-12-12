"""Local, bounded screen-reading ports. No audio, URLs or runtime downloads."""

from __future__ import annotations

import asyncio
import importlib
import math
import re
import unicodedata
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Protocol

from vidsnap.contracts.screen import sensitive_line
from vidsnap.video.probe import ExtractedFrame, FFmpegError, FFmpegMediaPort, MediaProbe
from vidsnap.video.sampling import FrameCandidate

_PREVIEW_SIZE = 160 * 90
_MAX_PREVIEWS = 4096
_EXTENSIONS = {".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi"}
_PTS = re.compile(
    rb"^\[Parsed_showinfo_\d+ @ [^\]]+\]\s+n:\s*0\s+pts:\s*-?\d+\s+pts_time:\s*([0-9.eE+-]+)", re.M
)


def validate_recording(path: Path) -> Path:
    source = path.expanduser().resolve()
    if source.suffix.lower() not in _EXTENSIONS or not source.is_file():
        raise ValueError("Choose a local MP4, MOV, M4V, MKV, WebM or AVI recording.")
    if source.stat().st_size > 16 * 1024**3:
        raise ValueError("Recording exceeds 16 GiB.")
    return source


def validate_window(start: float, end: float | None, frames: int) -> None:
    if not math.isfinite(start) or start < 0 or not 1 <= frames <= 96:
        raise ValueError("Use a nonnegative start and a frame budget from 1 to 96.")
    if end is not None and (not math.isfinite(end) or end <= start or end - start > 7200):
        raise ValueError("End must follow start. Scan at most two hours at a time.")


def choose_previews(
    previews: list[bytes], *, start: float, interval: float, budget: int
) -> list[FrameCandidate]:
    """Balance timeline coverage with distinct UI changes, even on busy screens."""
    changes: list[tuple[int, int]] = []
    previous = b""
    for index, pixels in enumerate(previews):
        if pixels == previous:
            continue
        # Ignore one or two gray levels of codec noise, keeping tiny but clear changes.
        delta = sum(d for x, y in zip(pixels, previous) if (d := abs(x - y)) > 2)
        if previous and not delta:
            continue
        changes.append((index, delta))
        previous = pixels
    if len(changes) > budget:
        if budget == 1:
            changes = [max(changes, key=lambda p: p[1])]
        else:
            # Reserve half the budget for temporal coverage. A moving cursor at
            # the end must not displace an earlier, much stronger UI transition.
            chosen = {changes[0]}
            bins: dict[int, tuple[int, int]] = {}
            for item in changes[1:]:
                section = item[0] * (budget // 2) // len(previews)
                if section not in bins or bins[section][1] < item[1]:
                    bins[section] = item
            chosen.update(bins.values())
            for item in sorted(changes, key=lambda p: -p[1]):
                if len(chosen) == budget:
                    break
                chosen.add(item)
            changes = sorted(chosen)
    return [
        FrameCandidate(start + index * interval, score, f"preview-{index}", "motion")
        for index, score in changes
    ]


def frame_seconds(stderr: bytes) -> float:
    """Read the first decoded presentation time reported after an accurate seek."""
    match = _PTS.search(stderr)
    if match is not None:
        timestamp = float(match[1])
        if math.isfinite(timestamp) and timestamp >= 0:
            return timestamp
    raise FFmpegError("Missing presentation timestamp")


class ScreenMediaPort(FFmpegMediaPort):
    """Use a bounded low-resolution pass before decoding only selected frames."""

    def __init__(self, *, start: float, end: float | None, frames: int) -> None:
        validate_window(start, end, frames)
        super().__init__()
        self.start, self.end, self.frames = start, end, frames

    async def _run_with_stderr(self, *arguments: str) -> tuple[bytes, bytes]:
        command, *args = arguments
        if command not in ("ffprobe", "ffmpeg"):
            raise ValueError("Unknown media operation")
        process = await asyncio.create_subprocess_exec(
            command,
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi",
            *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            result = await asyncio.wait_for(process.communicate(), timeout=180)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if process.returncode != 0:
            raise FFmpegError("Local video decode failed")
        return result

    async def visual_candidates(self, source: Path, probe: MediaProbe) -> list[FrameCandidate]:
        stop = self.end if self.end is not None else probe.duration_seconds
        validate_window(self.start, stop, self.frames)
        if stop > probe.duration_seconds or not 0 < probe.width * probe.height <= 16_777_216:
            raise ValueError("Invalid screen dimensions or time window")
        duration = stop - self.start
        interval = max(0.5, duration / _MAX_PREVIEWS)
        data = await self._run(
            "ffmpeg",
            "-loglevel",
            "error",
            "-ss",
            f"{self.start:.6f}",
            "-t",
            f"{duration:.6f}",
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-an",
            "-sn",
            "-dn",
            "-vf",
            f"fps={1 / interval:.12f}:round=up,scale=160:90,format=gray",
            "-frames:v",
            str(_MAX_PREVIEWS),
            "-f",
            "rawvideo",
            "pipe:1",
        )
        previews = [data[i : i + _PREVIEW_SIZE] for i in range(0, len(data), _PREVIEW_SIZE)]
        return choose_previews(previews, start=self.start, interval=interval, budget=self.frames)

    async def extract_frames(
        self, source: Path, candidates: Sequence[FrameCandidate], output_dir: Path
    ) -> list[ExtractedFrame]:
        if len(candidates) > self.frames:
            raise ValueError("Frame limit exceeded")
        output_dir.mkdir(parents=True)
        result: list[ExtractedFrame] = []
        for index, candidate in enumerate(candidates):
            data, log = await self._run_with_stderr(
                "ffmpeg",
                "-hide_banner",
                "-nostats",
                "-loglevel",
                "info",
                "-ss",
                f"{candidate.timestamp:.6f}",
                "-copyts",
                "-start_at_zero",
                "-i",
                str(source),
                "-map",
                "0:v:0",
                "-an",
                "-sn",
                "-dn",
                "-map_metadata",
                "-1",
                "-vf",
                "scale=w='min(1920,iw)':h='min(1920,ih)':"
                "force_original_aspect_ratio=decrease,showinfo",
                "-frames:v",
                "1",
                "-q:v",
                "2",
                "-c:v",
                "mjpeg",
                "-f",
                "image2pipe",
                "pipe:1",
            )
            if not data:
                continue
            seconds = frame_seconds(log)
            if self.end is not None and seconds >= self.end:
                continue
            path = output_dir / f"capture-{index:03d}.jpg"
            with path.open("xb") as output:
                output.write(data)
            result.append(ExtractedFrame(path, seconds, candidate.perceptual_hash))
        return result


class ScreenReader(Protocol):
    async def read(self, path: Path) -> str:
        """Read only a captured frame. Return bounded lines without side effects."""


_Crop = tuple[int, int, int, int]
_RegionReader = Callable[[_Crop], tuple[str, float] | None]


def _expanded_value(text: str, box: list[Any], read_region: _RegionReader) -> str:
    """Two widths must independently recover the same number after an incomplete label."""
    x, y = box[0]
    right = box[1][0]
    height = box[2][1] - y
    if not 8 <= height <= 128:
        return text
    readings = []
    for width in (2, 4):
        result = read_region(
            (
                max(0, round(x - height * 0.15)),
                max(0, round(y - height * 0.2)),
                round(right + width * height),
                round(y + height * 1.2),
            )
        )
        if not result or not 0.90 <= result[1] <= 1:
            return text
        line = unicodedata.normalize("NFKC", result[0]).strip()
        if not line.startswith(text):
            return text
        value = line[len(text) :].strip()
        if not re.fullmatch(r"[+-]?\d{1,10}(?:\.\d{1,5})?", value):
            return text
        readings.append(value)
    return f"{text} {readings[0]}" if readings[0] == readings[1] else text


def recognized_lines(
    detections: list[Any] | None, *, read_region: _RegionReader | None = None
) -> str:
    """Bridge adjacent OCR boxes only when a label ends with a separator."""
    lines: list[tuple[str, list[Any]]] = []
    prior: tuple[float, float, float] | None = None
    for box, raw, score in (detections or [])[:160]:
        text = " ".join(unicodedata.normalize("NFKC", str(raw)).split())
        if not 0.85 <= float(score) <= 1 or not 0 < len(text) <= 500 or not text.isprintable():
            prior = None
            continue
        x, y = box[0]
        height = max(1, box[2][1] - y)
        if prior:
            right, top, h = prior
            if abs(y - top) < h * 0.4 and -0.1 * h <= x - right <= 4 * h:
                text = f"{lines.pop()[0]} {text}"
        lines.append((text, box))
        prior = (box[1][0], y, height) if text.endswith(("=", ":")) else None
    output = []
    retries = 2
    for line, region in lines:
        if sensitive_line(line) or len(line) > 500:
            continue
        if read_region and retries and len(line) <= 80 and line.endswith((":", "=")):
            retries -= 1
            line = _expanded_value(line, region, read_region)
        output.append(line)
    return "\n".join(output)


class RapidScreenReader:
    """One CPU reader per run, pinned to the weights shipped in the optional wheel."""

    def __init__(self) -> None:
        try:
            library = importlib.import_module("rapidocr_onnxruntime")
        except (ImportError, OSError) as error:
            raise ValueError("Install VidSnap with the [screen] extra for local OCR.") from error
        self._engine = library.RapidOCR(
            intra_op_num_threads=2,
            inter_op_num_threads=1,
            use_cls=False,
            text_score=0.85,
        )

    async def read(self, path: Path) -> str:
        return await asyncio.to_thread(self._read_image, path)

    def _read_image(self, path: Path) -> str:
        image = importlib.import_module("PIL.Image")
        with image.open(path) as frame:
            results, _ = self._engine(frame)

            def region(crop: _Crop) -> tuple[str, float] | None:
                if crop[2] > frame.width or crop[3] > frame.height or crop[2] <= crop[0]:
                    return None
                result, _ = self._engine(frame.crop(crop), use_det=False, use_cls=False)
                if not result:
                    return None
                return str(result[0][0]), float(result[0][1])

            return recognized_lines(results, read_region=region)
