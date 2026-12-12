"""Fixed local screen evidence recipe. No prompts, remote models or ASR."""

from __future__ import annotations

import asyncio
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path

from pydantic import JsonValue

from vidsnap.contracts import (
    Evidence,
    HarnessPolicy,
    ProviderUsage,
    TerminalState,
    VideoGoal,
    VideoSource,
    default_loop_spec,
)
from vidsnap.contracts.screen import ScreenReport
from vidsnap.loop.run_bundle import RunBundle
from vidsnap.plugins.builtin.screen_evidence import ScreenEvidencePlugin
from vidsnap.plugins.registry import PluginRegistry
from vidsnap.recipes.screen import align_steps, check_steps, render_markdown
from vidsnap.runtime import HarnessKernel, RecipeIdentity, RunContext
from vidsnap.runtime.kernel import WallClockExceeded
from vidsnap.tasks.base import TaskVerification
from vidsnap.video.ports import FFmpegPort
from vidsnap.video.probe import MediaProbe
from vidsnap.video.sampling import AdaptiveSampler
from vidsnap.video.screen import (
    RapidScreenReader,
    ScreenMediaPort,
    ScreenReader,
    validate_recording,
    validate_window,
)


class ScreenTask:
    """The success of this task means a usable report, even when settings disagree."""

    goal = VideoGoal(objective="Locate on-screen text and compare explicit settings.")
    output_model: type[ScreenReport] = ScreenReport

    def __init__(self, steps: Sequence[str]) -> None:
        self.steps = check_steps(steps)

    async def request_final(
        self,
        model: None,
        evidence: Sequence[Evidence],
        probe: MediaProbe,
    ) -> tuple[ScreenReport, ProviderUsage]:
        return align_steps(self.steps, evidence), ProviderUsage()

    def parse_final(self, payload: dict[str, JsonValue]) -> ScreenReport:
        return ScreenReport.model_validate(payload)

    def verify(
        self, output: ScreenReport, evidence: Sequence[Evidence], probe: MediaProbe
    ) -> TaskVerification:
        frames = {item.id: item for item in evidence if item.modality == "frame"}
        gates = {
            "source_frames": bool(frames) and not output.synthetic,
            "all_steps_present": [row.step for row in output.steps] == self.steps,
            "frame_count": output.frame_count == len(frames),
            "screen_readings": output == align_steps(self.steps, evidence),
            "citations": all(
                cite.evidence_id in frames
                and frames[cite.evidence_id].artifact_path is not None
                and cite.seconds == frames[cite.evidence_id].start_seconds < probe.duration_seconds
                for row in output.steps
                for cite in row.citations
            ),
        }
        return TaskVerification(passed=all(gates.values()), gates=gates)


class ScreenPolicy:
    def __init__(self, start: float, end: float | None) -> None:
        self.start, self.end = start, end

    async def execute(
        self, context: RunContext[ScreenReport, None], kernel: HarnessKernel[ScreenReport, None]
    ) -> None:
        try:
            await asyncio.wait_for(self._run(context, kernel), context.policy.max_wall_seconds)
        except asyncio.TimeoutError as error:
            raise WallClockExceeded("wall-clock budget exceeded") from error

    async def _run(
        self, context: RunContext[ScreenReport, None], kernel: HarnessKernel[ScreenReport, None]
    ) -> None:
        await kernel.run_probe(context)
        if context.probe is None:
            raise ValueError("No video stream")
        kernel.record_iteration(context)
        kernel.ensure_frame_headroom(context)
        stop = self.end if self.end is not None else context.probe.duration_seconds
        await kernel.run_tool(
            context,
            "sample_evidence",
            {
                "windows": [{"start_seconds": self.start, "end_seconds": stop}],
                "max_frames": kernel.remaining_frame_budget(context),
            },
        )
        # Deterministic comparison must not create a provider request or spend tokens.
        context.output, _ = await context.task_adapter.request_final(
            None, context.evidence, context.probe
        )
        verification = kernel.verify(context)
        context.terminal_state = (
            TerminalState.SUCCEEDED if verification.passed else TerminalState.FAILED
        )


def _export(
    report: ScreenReport, evidence: Sequence[Evidence], run_dir: Path, target: Path
) -> None:
    """Export only referenced captures, never re-decode the source."""
    target.parent.mkdir(parents=True, exist_ok=True)
    frames = {item.id: item.artifact_path for item in evidence}
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".vidsnap-") as work:
        staged = Path(work) / "export"
        staged.mkdir(mode=0o700)
        (staged / "images").mkdir()
        for row in report.steps:
            for cite in row.citations:
                path = frames[cite.evidence_id]
                if (
                    cite.image is None
                    or path is None
                    or path.is_symlink()
                    or not path.resolve().is_relative_to(run_dir / "artifacts")
                ):
                    raise ValueError("Missing captured screen evidence")
                if not (staged / cite.image).exists():
                    shutil.copyfile(path, staged / cite.image)
        (staged / "evidence.md").write_text(render_markdown(report), encoding="utf-8")
        (staged / "evidence.json").write_text(
            report.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
        if target.is_symlink() or target.exists():
            raise ValueError("Choose a new output folder.")
        staged.rename(target)


def check_destination(output_dir: Path, run_root: Path) -> None:
    if output_dir.exists() or output_dir.is_symlink():
        raise ValueError("Choose a new output folder. Existing files are kept.")
    out, run = output_dir.resolve(), run_root.resolve()
    if out.is_relative_to(run) or run.is_relative_to(out):
        raise ValueError("Keep the output folder and private run folder separate.")


async def inspect_recording(
    video: Path,
    steps: Sequence[str],
    output_dir: Path,
    run_dir: Path,
    *,
    start: float = 0.0,
    end: float | None = None,
    frames: int = 48,
    media: FFmpegPort | None = None,
    reader: ScreenReader | None = None,
) -> ScreenReport:
    """Check up to 100 short steps in one bounded local pass. Requires fresh folders."""
    source = validate_recording(video)
    validate_window(start, end, frames)
    task = ScreenTask(steps)
    target = output_dir.expanduser()
    run = run_dir.expanduser()
    check_destination(target, run)
    if run.exists() or run.is_symlink():
        raise ValueError("Choose a new run directory.")
    if media is None:
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            raise ValueError("Install FFmpeg and ffprobe and put both on PATH.")
        media = ScreenMediaPort(start=start, end=end, frames=frames)
    plugin = ScreenEvidencePlugin(reader or RapidScreenReader())
    registry = PluginRegistry(allowed_ids=(plugin.manifest.id,))
    registry.register(plugin)
    kernel: HarnessKernel[ScreenReport, None] = HarnessKernel(
        policy=ScreenPolicy(start, end), registry=registry
    )
    run.mkdir(mode=0o700, parents=True)
    bundle = RunBundle.create(run, loop_spec=default_loop_spec(), provider_url="")
    context: RunContext[ScreenReport, None] = RunContext(
        source=VideoSource(path=source),
        policy=HarnessPolicy(
            max_iterations=1,
            max_model_calls=0,
            max_tool_calls=1,
            max_evidence_frames=frames,
            allowed_tools=("sample_evidence",),
        ),
        bundle=bundle,
        task_adapter=task,
        task_model=None,
        media=media,
        sampler=AdaptiveSampler(video_kind="screencast"),
        result_writer=bundle.write_result,
        recipe=RecipeIdentity(id="recipe/screen", version="v1"),
    )
    result = await kernel.run(context)
    if result.terminal_state != TerminalState.SUCCEEDED or result.output is None:
        raise RuntimeError(
            "Screen scan failed. Check local video decoding, window (at most two hours) "
            "and the private trace."
        )
    _export(result.output, context.evidence, bundle.path, target)
    return result.output
