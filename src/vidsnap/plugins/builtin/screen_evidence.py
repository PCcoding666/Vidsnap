"""A screen-specific implementation of sample_evidence, registered only by screen v1."""

from __future__ import annotations

from vidsnap.contracts import Evidence, ProviderUsage
from vidsnap.contracts.models import StrictModel
from vidsnap.plugins.base import ToolExecutionContext, ToolResult
from vidsnap.plugins.builtin.sample_evidence import SampleEvidenceArgs
from vidsnap.plugins.builtin.transcribe_audio import windows_within_duration
from vidsnap.plugins.manifest import PluginManifest
from vidsnap.video.screen import ScreenReader


class ScreenEvidencePlugin:
    manifest = PluginManifest(
        id="vidsnap.tool.screen_evidence", version="1.0.0", kind="tool", model_visible=True
    )
    name: str = "sample_evidence"
    input_model: type[StrictModel] = SampleEvidenceArgs

    def __init__(self, reader: ScreenReader) -> None:
        self.reader = reader

    async def execute(self, arguments: StrictModel, context: ToolExecutionContext) -> ToolResult:
        if not isinstance(arguments, SampleEvidenceArgs) or len(arguments.windows) != 1:
            raise ValueError("One screen window is required")
        windows_within_duration(arguments.windows, context.probe.duration_seconds)
        window = arguments.windows[0]
        candidates = await context.media.visual_candidates(context.source_path, context.probe)
        selected = context.sampler.select(
            [
                item
                for item in candidates
                if window.start_seconds <= item.timestamp < window.end_seconds
            ],
            max_frames=arguments.max_frames,
        )
        root = context.artifact_root / "frames"
        frames = await context.media.extract_frames(context.source_path, selected, root)
        if len(frames) > arguments.max_frames:
            raise ValueError("Too many screen frames")
        ids = []
        for frame in frames:
            if not window.start_seconds <= frame.timestamp < window.end_seconds:
                continue
            if (
                frame.path.is_symlink()
                or not frame.path.is_file()
                or not frame.path.resolve().is_relative_to(context.artifact_root.resolve())
            ):
                raise ValueError("Invalid screen artifact")
            content = await self.reader.read(frame.path)
            evidence = Evidence(
                id=context.evidence_sink.next_id("frame"),
                start_seconds=frame.timestamp,
                end_seconds=frame.timestamp,
                modality="frame",
                artifact_path=frame.path,
                content=content,
            )
            ids.append(context.evidence_sink.add(evidence))
        return ToolResult(
            status="completed",
            evidence_ids=tuple(ids),
            summary={"frame_count": len(ids)},
            usage=ProviderUsage(),
        )
