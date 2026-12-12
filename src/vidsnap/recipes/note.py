"""Note v1. Share the article evidence pipeline, keep note writing and export distinct."""

from __future__ import annotations

import html
import tempfile
from pathlib import Path

from vidsnap.config import TOKEN_PLAN_BASE_URL, HarnessConfig
from vidsnap.contracts import TerminalState
from vidsnap.eval.attribution import read_evidence
from vidsnap.eval.providers import ENDPOINTS, HARNESS_MODELS, EndpointName, endpoint_key
from vidsnap.eval.render import make_frame_resolver
from vidsnap.eval.suite import EvalItem, ItemInputs, Language, SourceVideo
from vidsnap.eval.systems import BuildOptions, SystemSpec
from vidsnap.eval.tasks import ArticleOutput, ArticleTask
from vidsnap.eval.text import format_clock
from vidsnap.recipes.article import run_illustrated
from vidsnap.runtime import RecipeIdentity
from vidsnap.video.probe import FFmpegMediaPort

NOTE_RECIPE = RecipeIdentity(id="recipe/note", version="v1")


class NoteTask(ArticleTask):
    """Use the article schema and verifier with a fixed study-note writing brief."""

    def instructions(self, item: EvalItem, *, harness: bool) -> str:
        return (
            f"{item.inputs.goal}\n"
            "Write concise study notes in the order of the video. Give the main idea, "
            "concrete takeaways and a section per distinct step or concept. Include "
            "the reasoning and the example that demonstrates it. Finish with a recap. "
            "Preserve names, numbers and units. Use only the supplied transcript and "
            "frame evidence. For each illustration, copy the frame's evidence_id and "
            "start_seconds into timestamp_seconds, and describe what is visible. "
            "Include at least one illustration. Omit unsupported details. "
            "Use plain text in every field, without links, markup or HTML. "
            "Return one JSON object matching this shape:\n" + self.schema_hint(harness=True)
        )


def note_system() -> tuple[SystemSpec, BuildOptions]:
    """Fail before processing media if the selected system cannot run as configured."""
    config = HarnessConfig.from_env()
    endpoint: EndpointName = "token-plan" if config.base_url == TOKEN_PLAN_BASE_URL else "dashscope"
    profile = HARNESS_MODELS[config.model]
    if endpoint not in profile.endpoints:
        raise ValueError(f"{config.model} requires VIDSNAP_QWEN_ENDPOINT=dashscope")
    if not (endpoint_key(endpoint) or "").strip():
        key = ENDPOINTS[endpoint].key_variables[0]
        raise ValueError(f"Set {key} for {endpoint}, or try 'vidsnap demo' offline.")
    return SystemSpec(kind="harness", model=config.model), BuildOptions(
        endpoint=endpoint, timeout_seconds=900
    )


async def run_note(
    video: Path,
    output_dir: Path,
    run_dir: Path,
    *,
    language: Language,
    spec: SystemSpec,
    options: BuildOptions,
) -> TerminalState:
    """Only export verified results. Keep failed runs available for diagnosis."""
    goal = (
        "用简体中文整理这段视频的学习笔记。"
        if language == "zh"
        else "Write study notes in English."
    )
    item = EvalItem(
        item_id="recipe-note",
        status="needs_reference",
        source=SourceVideo(kind="owner", licence="owner, local recipe run", language=language),
        inputs=ItemInputs(goal=goal),
    )
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".vidsnap-", dir=output_dir.parent) as work:
        result = await run_illustrated(
            video,
            run_dir,
            NoteTask(),
            item,
            recipe=NOTE_RECIPE,
            spec=spec,
            options=options,
            media=FFmpegMediaPort(),
        )
        if result.terminal_state != TerminalState.SUCCEEDED:
            return result.terminal_state
        if result.output is None:
            raise ValueError("No verified notes")
        staged = Path(work) / "export"
        staged.mkdir()
        _render(result.output, language, run_dir, staged)
        if output_dir.exists() or output_dir.is_symlink():
            raise FileExistsError("Output already exists")
        staged.rename(output_dir)
    return TerminalState.SUCCEEDED


_MARKDOWN = str.maketrans({c: chr(92) + c for c in "\\[]()*_`#~|"})


def _plain(value: str) -> str:
    """Only the renderer may author links, images, block structure or HTML."""
    line = " ".join(value.splitlines())
    return html.escape(line, quote=False).translate(_MARKDOWN)


def _render(output: ArticleOutput, language: Language, run_dir: Path, folder: Path) -> None:
    """Time labels and images come from the same recorded frame, never a new extraction."""
    frames = {item.id: item for item in read_evidence(run_dir) if item.modality == "frame"}
    resolve = make_frame_resolver(list(frames.values()), media=None)
    headings = ("核心要点", "总结") if language == "zh" else ("Takeaways", "Summary")
    lines = [f"# {_plain(output.title)}", "", _plain(output.intro), ""]
    if output.takeaways:
        lines += [
            f"## {headings[0]}",
            "",
            *(f"- {_plain(point)}" for point in output.takeaways),
            "",
        ]
    count = 0
    for section in output.sections:
        lines += [f"## {_plain(section.heading)}", "", _plain(section.body), ""]
        for figure in section.figures:
            frame = frames.get(figure.evidence_id or "")
            if (
                frame is None
                or frame.artifact_path is None
                or not frame.artifact_path.resolve().is_relative_to(run_dir / "artifacts")
            ):
                raise ValueError("Missing frame evidence")
            count += 1
            name = f"images/fig-{count:02d}.jpg"
            if resolve(figure, folder / name) is None:
                raise ValueError("Could not export cited frame")
            stamp = format_clock(frame.start_seconds)
            caption = _plain(figure.caption)
            lines += [f"![{caption}]({name})", "", f"`{stamp}` {caption}", ""]
    lines += [f"## {headings[1]}", "", _plain(output.summary), ""]
    (folder / "notes.md").write_text("\n".join(lines), encoding="utf-8")
