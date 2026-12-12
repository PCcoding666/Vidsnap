"""Command-line entry point for VidSnap Harness."""

import asyncio
import dataclasses
import json
import os
import shutil
import uuid
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from vidsnap.benchmark.trust import TrustEvaluationInput, evaluate_trust
from vidsnap.config import APPROVED_QWEN_MODELS, ENDPOINT_BASE_URLS, HarnessConfig
from vidsnap.contracts import HarnessPolicy, TerminalState, VideoGoal, VideoSource
from vidsnap.contracts.screen import ScreenReport
from vidsnap.demo import replay_demo_run
from vidsnap.eval.cli import eval_app
from vidsnap.harness import VideoHarness
from vidsnap.plugins import PluginRegistry, ToolPlugin, discovery
from vidsnap.plugins.project import validate_plugin_project
from vidsnap.recipes.article import DEFAULT_GOAL, ArticleRecipeRunner
from vidsnap.recipes.note import note_system, run_note
from vidsnap.recipes.runner import InterviewRecipeRunner
from vidsnap.recipes.screen import demo_screen, markdown_steps
from vidsnap.recipes.screen_run import check_destination, inspect_recording
from vidsnap.trace.export import export_trace
from vidsnap.trace.pricing import LoadedPriceTable, load_price_table
from vidsnap.trace.run_index import (
    INDEX_FILE_NAME,
    RunReview,
    append_index_record,
    read_index,
    render_run_table,
    resolve_run_id,
    review_record,
    summarize_run,
)

app = typer.Typer(
    name="vidsnap",
    help="VidSnap Harness · Check on-screen settings or turn video into notes.",
    no_args_is_help=True,
)
benchmark_app = typer.Typer(help="Run fair Direct-vs-Harness benchmarks.")
app.add_typer(benchmark_app, name="benchmark")
trace_app = typer.Typer(help="Export truthful local run traces.")
app.add_typer(trace_app, name="trace")
recipe_app = typer.Typer(help="Run grounded editorial recipes.")
app.add_typer(recipe_app, name="recipe")
plugin_app = typer.Typer(help="Validate and test local plugin projects.")
app.add_typer(plugin_app, name="plugin")
runs_app = typer.Typer(help="List and review runs in the local run index.")
app.add_typer(runs_app, name="runs")
app.add_typer(eval_app, name="eval")


_RUNS_ROOT_HELP = (
    "Directory that keeps each RunBundle and the run index (index.jsonl); defaults to ./run."
)
_PRICE_TABLE_HELP = (
    "Your vidsnap.price-table/v1 JSON file; without it the run index records cost as null."
)


RunsRootOption = Annotated[
    Path, typer.Option("--runs-root", envvar="VIDSNAP_RUNS_ROOT", help=_RUNS_ROOT_HELP)
]
PriceTableOption = Annotated[
    Path | None,
    typer.Option("--price-table", envvar="VIDSNAP_PRICE_TABLE", help=_PRICE_TABLE_HELP),
]


# Fixed failure reasons VidSnap itself produces; free text from injected ports is never echoed.
_PRINTABLE_FAILURE_REASONS = frozenset(
    {
        "cancelled",
        "provider unavailable",
        "provider error",
        "unexpected kernel error",
        "policy exited without a terminal state",
        "result persistence failed",
        "wall-clock budget exceeded",
        "tool-call budget exceeded",
        "model-call budget exceeded",
        "iteration budget exceeded",
        "evidence-frame budget exceeded",
        "unexpected recipe runner error",
    }
)


def _prepare_runs_root(runs_root: Path) -> Path:
    """Create the runs root before any run starts; exit 2 when it cannot be written."""
    resolved = runs_root.expanduser().resolve()
    try:
        resolved.mkdir(parents=True, exist_ok=True)
        writable = os.access(resolved, os.W_OK | os.X_OK)
    except OSError:
        writable = False
    if not writable:
        typer.echo(f"runs root not writable: {resolved}; pass --runs-root", err=True)
        raise typer.Exit(code=2)
    return resolved


def _load_prices(path: Path | None) -> LoadedPriceTable | None:
    """Validate a supplied price table before any run starts; exit 2 when invalid."""
    if path is None:
        return None
    try:
        return load_price_table(path.expanduser())
    except ValueError as error:
        typer.echo(f"Price table refused: {error}", err=True)
        raise typer.Exit(code=2) from None


def _index_run(
    run_path: Path | None,
    runs_root: Path,
    *,
    command: str,
    prices: LoadedPriceTable | None,
    outcome: str | None = None,
    outcome_reason: str | None = None,
) -> None:
    """Append the finished run to the run index; never change the run's outcome."""
    if run_path is None or not (run_path / "manifest.json").is_file():
        return
    try:
        append_index_record(
            runs_root,
            summarize_run(
                run_path,
                command=command,
                price_table=prices,
                outcome=outcome,
                outcome_reason=outcome_reason,
            ),
        )
    except (OSError, ValueError) as error:
        typer.echo(f"Run index not updated: {type(error).__name__}", err=True)


def _plugin_error() -> None:
    """Print one generic, redacted plugin CLI result and exit with code 2."""
    typer.echo(json.dumps({"status": "ERROR"}, ensure_ascii=True, separators=(",", ":")))
    raise typer.Exit(code=2) from None


def _normalize_json_schema(node: object) -> object:
    """Return a semantic copy of a JSON schema for equality comparison.

    Recursively drops ``title`` and ``description`` keys from mappings,
    recursively normalizes list items, and sorts only ``required`` name
    lists; a missing ``required`` list on an object schema is treated as
    empty. Every other value is preserved as-is.
    """
    if isinstance(node, dict):
        normalized: dict[str, object] = {}
        for key, value in node.items():
            if key in ("title", "description"):
                continue
            if key == "required" and isinstance(value, list):
                normalized[key] = sorted(value)
                continue
            normalized[key] = _normalize_json_schema(value)
        if normalized.get("type") == "object" and "required" not in normalized:
            normalized["required"] = []
        return normalized
    if isinstance(node, list):
        return [_normalize_json_schema(item) for item in node]
    return node


@plugin_app.command("validate")
def plugin_validate(project: Path = typer.Argument(...)) -> None:
    """Statically validate one local plugin project without any discovery."""
    try:
        validate_plugin_project(project)
    except Exception:
        _plugin_error()
    typer.echo(json.dumps({"status": "VALID"}, ensure_ascii=True, separators=(",", ":")))


@plugin_app.command("test")
def plugin_test(project: Path = typer.Argument(...)) -> None:
    """Validate statically, resolve the one allow-listed plugin, never execute it."""
    try:
        contract = validate_plugin_project(project)
        discovered = discovery.discover_allowed_plugins([contract.id])
        if len(discovered) != 1:
            raise ValueError("plugin discovery must return exactly one plugin")
        plugin = discovered[0]
        if not isinstance(plugin, ToolPlugin):
            raise ValueError("discovered plugin must satisfy the ToolPlugin protocol")
        manifest = plugin.manifest
        if (
            manifest.id != contract.id
            or manifest.version != contract.version
            or manifest.kind != contract.kind
            or manifest.provides != contract.capabilities.provides
            or manifest.requires != contract.capabilities.requires
        ):
            raise ValueError("plugin manifest does not match the project contract")
        declared_schema = _normalize_json_schema(contract.input_schema)
        produced_schema = _normalize_json_schema(plugin.input_model.model_json_schema())
        if declared_schema != produced_schema:
            raise ValueError("plugin input_model schema does not match the project contract")
        registry = PluginRegistry([contract.id])
        registry.register(plugin)
        registry.resolve()
    except Exception:
        _plugin_error()
    typer.echo(json.dumps({"status": "PASS"}, ensure_ascii=True, separators=(",", ":")))


@app.callback()
def root() -> None:
    """VidSnap Harness command group."""


def _analysis_config(model: str | None, endpoint: str | None) -> HarnessConfig | None:
    """The environment's config with the CLI's model/endpoint choice applied.

    Returns ``None`` when neither was given so the harness keeps its own defaults.
    """
    if model is None and endpoint is None:
        return None
    try:
        config = HarnessConfig.from_env()
        if model is not None:
            config = dataclasses.replace(config, model=model)
        if endpoint is not None:
            if endpoint not in ENDPOINT_BASE_URLS:
                raise ValueError("endpoint must be one of: " + ", ".join(ENDPOINT_BASE_URLS))
            config = dataclasses.replace(config, base_url=ENDPOINT_BASE_URLS[endpoint])
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    return config


def _analysis_policy(run_dir: Path, mode: str, tools: str | None) -> HarnessPolicy:
    """A per-run policy that can only narrow the published LoopSpec."""
    fields: dict[str, object] = {"output_dir": run_dir, "tool_mode": mode}
    if tools is not None:
        fields["allowed_tools"] = tuple(part.strip() for part in tools.split(",") if part.strip())
    try:
        return HarnessPolicy.model_validate(fields)
    except ValidationError as error:
        raise typer.BadParameter(
            "--mode must be fixed or agentic and --tools a subset of "
            "transcribe_audio,sample_evidence"
        ) from error


_ScreenOutput = Annotated[
    Path | None, typer.Option("--output-dir", "-o", help="New export folder.")
]
_ScreenStart = Annotated[float, typer.Option("--start", min=0, help="First second, inclusive.")]
_ScreenEnd = Annotated[float | None, typer.Option("--end", help="Last second, exclusive.")]
_ScreenFrames = Annotated[int, typer.Option("--frames", min=1, max=96, help="Maximum OCR frames.")]
_ScreenJson = Annotated[bool, typer.Option("--json", help="Emit only the report JSON on stdout.")]


def _checklist(file: Path) -> list[str]:
    try:
        if file.suffix.lower() not in (".md", ".txt") or not file.is_file():
            raise typer.BadParameter("Use a local .md or .txt checklist.")
        with file.open("rb") as stream:
            text = stream.read(65_537)
        if len(text) > 65_536:
            raise typer.BadParameter("Checklist exceeds 64 KiB.")
        return markdown_steps(text.decode("utf-8-sig"))
    except (OSError, UnicodeError, ValueError):
        raise typer.BadParameter("Use 1–100 short UTF-8 steps without credentials.") from None


def _screen_command(
    command: str,
    video: Path,
    steps: list[str],
    output: Path | None,
    root: Path,
    start: float,
    end: float | None,
    frames: int,
    as_json: bool,
    strict: bool = False,
) -> None:
    target = (output or Path(f"{video.stem}-{command}")).expanduser()
    root = root.expanduser().resolve()
    run = root / str(uuid.uuid4())
    try:
        check_destination(target, root)
        report = asyncio.run(
            inspect_recording(video, steps, target, run, start=start, end=end, frames=frames)
        )
    except ValueError as error:
        if isinstance(error, ValidationError):
            raise typer.BadParameter("Invalid screen input.") from None
        raise typer.BadParameter(str(error)) from None
    except (RuntimeError, OSError):
        _index_run(run, root, command=command, prices=None, outcome="FAILED")
        typer.echo(
            "Screen scan failed. Check FFmpeg, local OCR, the time range and output permissions.",
            err=True,
        )
        if (run / "manifest.json").is_file():
            typer.echo(f"Private run: {run}", err=True)
        raise typer.Exit(code=1) from None
    _index_run(run, root, command=command, prices=None)
    typer.echo(f"Report: {target / 'evidence.md'}\nPrivate run: {run}", err=True)
    _show_screen(report, as_json, strict)


def _show_screen(report: ScreenReport, as_json: bool, strict: bool) -> None:
    if as_json:
        typer.echo(report.model_dump_json())
    else:
        if report.synthetic:
            typer.echo("Synthetic demo · hand-written readings, no video or OCR")
        else:
            typer.echo(f"{report.frame_count} sampled frames · inspect images before acting")
        for row in report.steps:
            typer.echo(f"{row.status:9}  {row.step}")
            for cite in row.citations:
                typer.echo(f"           {cite.seconds:8.3f}s  {cite.text}")
        if any(row.status == "unseen" for row in report.steps):
            typer.echo("Unseen means no candidate was found in this sample.")
    if strict and not report.all_matched:
        raise typer.Exit(code=3)


@app.command()
def find(
    video: Path,
    query: str,
    output_dir: _ScreenOutput = None,
    start: _ScreenStart = 0,
    end: _ScreenEnd = None,
    frames: _ScreenFrames = 48,
    as_json: _ScreenJson = False,
    runs_root: RunsRootOption = Path("run"),
) -> None:
    """Find visible text in a local recording. Use words shown on the screen."""
    _screen_command("find", video, [query], output_dir, runs_root, start, end, frames, as_json)


@app.command()
def align(
    video: Path,
    steps: Annotated[Path, typer.Option("--steps", help="Markdown or text checklist.")],
    output_dir: _ScreenOutput = None,
    start: _ScreenStart = 0,
    end: _ScreenEnd = None,
    frames: _ScreenFrames = 48,
    as_json: _ScreenJson = False,
    runs_root: RunsRootOption = Path("run"),
) -> None:
    """Pair checklist items with local screenshots. Keep steps with no evidence."""
    _screen_command(
        "align", video, _checklist(steps), output_dir, runs_root, start, end, frames, as_json
    )


@app.command()
def verify(
    video: Path | None = typer.Argument(None),
    doc: Path | None = typer.Option(None, "--doc", help="Checklist with one field=value per line."),
    demo: bool = typer.Option(False, "--demo", help="Try synthetic readings without a key or OCR."),
    strict: bool = typer.Option(False, "--strict", help="Exit 3 unless every field matches."),
    output_dir: _ScreenOutput = None,
    start: _ScreenStart = 0,
    end: _ScreenEnd = None,
    frames: _ScreenFrames = 48,
    as_json: _ScreenJson = False,
    runs_root: RunsRootOption = Path("run"),
) -> None:
    """Compare settings with local OCR readings. Try 'vidsnap verify --demo'."""
    if demo:
        if video or doc or output_dir or start or end is not None or frames != 48:
            raise typer.BadParameter("Use --demo on its own, with optional --strict or --json.")
        _show_screen(demo_screen(), as_json, strict)
        return
    if video is None or doc is None:
        raise typer.BadParameter("Supply VIDEO and --doc guide.md, or try --demo.")
    _screen_command(
        "verify", video, _checklist(doc), output_dir, runs_root, start, end, frames, as_json, strict
    )


@app.command()
def note(
    video: Path = typer.Argument(..., exists=True, readable=True, dir_okay=False),
    output_dir: Path | None = typer.Option(
        None,
        "--output-dir",
        "-o",
        help="New folder for notes.md and images/ (default: <stem>-notes).",
    ),
    language: str = typer.Option("zh", "--language", help="Output language: zh or en."),
    runs_root: RunsRootOption = Path("run"),
    price_table: PriceTableOption = None,
) -> None:
    """Turn a local video into Markdown notes with timestamped frames.

    Set VIDSNAP_QWEN_API_KEY for Token Plan and VIDSNAP_DASHSCOPE_API_KEY
    for speech. To use a single DashScope key, set VIDSNAP_QWEN_ENDPOINT=dashscope.
    """
    if language not in ("zh", "en"):
        raise typer.BadParameter("--language must be zh or en")
    target = (output_dir or Path(f"{video.stem}-notes")).expanduser()
    if target.exists() or target.is_symlink():
        raise typer.BadParameter("Choose a new folder with --output-dir. Existing files are kept.")
    target = target.resolve()
    root = runs_root.expanduser().resolve()
    if root.is_relative_to(target) or target.is_relative_to(root):
        raise typer.BadParameter("Keep --runs-root separate from --output-dir.")
    try:
        spec, options = note_system()
    except ValueError as error:
        raise typer.BadParameter(str(error)) from None
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise typer.BadParameter("Install ffmpeg and ffprobe and put both on PATH.")
    prices = _load_prices(price_table)
    run_dir = _prepare_runs_root(root) / str(uuid.uuid4())
    typer.echo(f"Creating notes in {language} with {spec.model} ({options.endpoint})...", err=True)
    reason = None
    try:
        state = asyncio.run(
            run_note(
                video.resolve(),
                target,
                run_dir,
                language="en" if language == "en" else "zh",
                spec=spec,
                options=options,
            )
        )
    except (OSError, ValueError):
        state = TerminalState.FAILED
        reason = "Could not write notes. Check output permissions and captured frames."
    _index_run(
        run_dir, root, command="note", prices=prices, outcome=state.value, outcome_reason=reason
    )
    if (run_dir / "manifest.json").is_file():
        typer.echo(f"Run: {run_dir}")
    if state != TerminalState.SUCCEEDED:
        if state == TerminalState.BLOCKED:
            reason = "Check provider access. Audio requires VIDSNAP_DASHSCOPE_API_KEY."
        typer.echo(
            f"{state.value}: {reason or 'No verified note exported. Inspect the run trace.'}",
            err=True,
        )
        raise typer.Exit(code=1)
    typer.echo(f"Notes: {target / 'notes.md'}")


@app.command()
def analyze(
    video: Path = typer.Argument(..., exists=True, readable=True),
    goal: str = typer.Option("Summarize the video.", "--goal", min=1),
    output_dir: Path | None = typer.Option(None, "--output-dir"),
    runs_root: RunsRootOption = Path("run"),
    price_table: PriceTableOption = None,
    mode: str = typer.Option(
        "fixed",
        "--mode",
        help="fixed: probe, transcribe, sample, synthesize, verify. "
        "agentic: the model chooses each bounded tool call; the harness keeps the budgets.",
    ),
    tools: str | None = typer.Option(
        None,
        "--tools",
        help="Comma-separated subset of the default tools "
        "(transcribe_audio,sample_evidence). Never adds a tool.",
    ),
    model: str | None = typer.Option(
        None, "--model", help="One of: " + ", ".join(APPROVED_QWEN_MODELS) + "."
    ),
    endpoint: str | None = typer.Option(
        None, "--endpoint", help="One of: " + ", ".join(ENDPOINT_BASE_URLS) + "."
    ),
) -> None:
    """Analyze one local video through the bounded evidence harness.

    The RunBundle goes to --output-dir, or to a new directory under the runs
    root; either way the finished run is appended to the run index.
    """
    prices = _load_prices(price_table)
    if output_dir is None:
        resolved_root = _prepare_runs_root(runs_root)
        run_dir = resolved_root / str(uuid.uuid4())
    else:
        resolved_root = runs_root.expanduser().resolve()
        run_dir = output_dir
    config = _analysis_config(model, endpoint)
    policy = _analysis_policy(run_dir, mode, tools)
    harness = VideoHarness() if config is None else VideoHarness(config)
    result = asyncio.run(
        harness.run(
            VideoSource(path=video),
            VideoGoal(objective=goal),
            policy,
        )
    )
    _index_run(result.run_path, resolved_root, command="analyze", prices=prices)
    typer.echo(
        json.dumps(
            {
                "terminal_state": result.terminal_state.value,
                "run_path": str(result.run_path),
                "claims": [claim.model_dump(mode="json") for claim in result.claims],
            },
            ensure_ascii=True,
        )
    )


@recipe_app.command("article")
def recipe_article(
    video: Path = typer.Argument(..., exists=True, readable=True),
    output_dir: Path = typer.Option(..., "--output-dir", help="Where article.md and images/ go."),
    goal: str = typer.Option(DEFAULT_GOAL, "--goal", min=1),
    runs_root: RunsRootOption = Path("run"),
    price_table: PriceTableOption = None,
    model: str = typer.Option(
        "qwen3.8-max", "--model", help="One of: " + ", ".join(APPROVED_QWEN_MODELS) + "."
    ),
    endpoint: str = typer.Option(
        "dashscope",
        "--endpoint",
        help="dashscope (key: VIDSNAP_DASHSCOPE_API_KEY) or token-plan (VIDSNAP_QWEN_API_KEY).",
    ),
    timeout: float = typer.Option(
        900.0,
        "--timeout",
        min=10.0,
        max=900.0,
        help="Per-request model timeout in seconds. Synthesis for a 26-minute video "
        "measured 290-360 s, so the default is the loop's 900 s wall budget.",
    ),
) -> None:
    """Turn one local video into an illustrated article whose figures cite frames.

    Runs the same bounded loop, prompt, gates and renderer as `vidsnap eval`'s
    t1 task. The RunBundle goes under the runs root and is indexed.
    """
    if endpoint not in ("dashscope", "token-plan"):
        raise typer.BadParameter("--endpoint must be dashscope or token-plan")
    try:
        runner = ArticleRecipeRunner(
            system=f"harness+{model}",
            endpoint=endpoint,  # type: ignore[arg-type]
            timeout_seconds=timeout,
        )
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    prices = _load_prices(price_table)
    resolved_root = _prepare_runs_root(runs_root)
    run_dir = resolved_root / str(uuid.uuid4())
    result = asyncio.run(
        runner.run(video, goal, output_dir.expanduser().resolve(), run_dir=run_dir)
    )
    _index_run(result.run_path, resolved_root, command="recipe article", prices=prices)
    typer.echo(
        json.dumps(
            {
                "terminal_state": result.terminal_state.value,
                "run_path": str(result.run_path),
                "article": str(result.article_path) if result.article_path else None,
                "figures": result.figures,
            },
            ensure_ascii=True,
        )
    )


@app.command()
def demo(output_dir: Path = typer.Option(Path("vidsnap-demo"), "--output-dir")) -> None:
    """Replay the packaged synthetic demo run into a fresh output directory."""
    resolved = output_dir.expanduser().resolve()
    try:
        report = replay_demo_run(resolved)
    except (FileExistsError, ValueError) as error:
        typer.echo(f"Demo refused: {error}")
        raise typer.Exit(code=2) from None
    typer.echo("Loaded VidSnap packaged synthetic replay (not live model generation)")
    typer.echo("Goal: Summarize a synthetic 20-second demo clip with grounded observations")
    typer.echo(f"Replayed {report.counts.steps} agent steps")
    typer.echo(f"Tool Calls: {report.budget.tool_calls}")
    typer.echo(f"Loaded {report.counts.evidence} evidence items")
    typer.echo(f"Verified {report.counts.claims_grounded}/{report.counts.claims_total} claims")
    typer.echo("Verification: passed")
    typer.echo("Budget respected")
    typer.echo(f"Final Artifact: {resolved / 'run' / 'result.json'}")
    typer.echo(f"Notes: {resolved / 'notes.md'}")
    typer.echo("Trace exported")
    typer.echo(f"Trace: {resolved / 'trace.html'}")


@recipe_app.command("interview")
def recipe_interview(
    video: Path = typer.Argument(..., exists=True, readable=True),
    output_dir: Path = typer.Option(..., "--output-dir"),
    runs_root: RunsRootOption = Path("run"),
    price_table: PriceTableOption = None,
    keep_bundle: Annotated[
        bool,
        typer.Option(
            "--keep-bundle/--no-keep-bundle",
            help=(
                "Keep the RunBundle (audio, frames, transcripts, result) under the runs "
                "root and index the run. --no-keep-bundle uses a temporary bundle that is "
                "removed when the command ends, and writes no index line."
            ),
        ),
    ] = True,
) -> None:
    """Produce the grounded interview record for one local video.

    By default the run's RunBundle is kept under the runs root whatever the
    outcome, its location is printed as run_path, and the run is appended to
    the run index.
    """
    prices = _load_prices(price_table)
    resolved_video = video.expanduser().resolve()
    resolved_output = output_dir.expanduser().resolve()
    if resolved_output.exists() and (
        not resolved_output.is_dir() or any(resolved_output.iterdir())
    ):
        typer.echo(f"Output directory is not empty: {resolved_output}", err=True)
        raise typer.Exit(code=2)
    resolved_root = _prepare_runs_root(runs_root) if keep_bundle else None
    run_dir = resolved_root / str(uuid.uuid4()) if resolved_root is not None else None
    result = asyncio.run(
        InterviewRecipeRunner().run(
            VideoSource(path=resolved_video), resolved_output, run_dir=run_dir
        )
    )
    if resolved_root is not None:
        _index_run(
            result.run_path,
            resolved_root,
            command="recipe interview",
            prices=prices,
            outcome=result.terminal_state.value,
            outcome_reason=result.failure_reason,
        )
    payload: dict[str, object] = {"terminal_state": result.terminal_state.value}
    artifacts = result.artifacts
    succeeded = False
    if result.terminal_state is TerminalState.SUCCEEDED and artifacts is not None:
        succeeded = True
        payload["artifacts"] = [
            str(artifacts.transcript_path),
            str(artifacts.article_path),
            str(artifacts.brief_path),
            str(artifacts.trace_path),
        ]
    if result.run_path is not None:
        payload["run_path"] = str(result.run_path)
    if result.failure_reason in _PRINTABLE_FAILURE_REASONS:
        payload["failure_reason"] = result.failure_reason
    typer.echo(json.dumps(payload, ensure_ascii=True))
    if not succeeded:
        raise typer.Exit(code=1)


@runs_app.command("list")
def runs_list(runs_root: RunsRootOption = Path("run")) -> None:
    """Print every indexed run, oldest first, with its latest review."""
    resolved_root = runs_root.expanduser().resolve()
    try:
        contents = read_index(resolved_root)
    except OSError as error:
        reason = error.strerror or type(error).__name__
        typer.echo(f"Cannot read run index {resolved_root / INDEX_FILE_NAME}: {reason}", err=True)
        raise typer.Exit(code=2) from None
    if not any(record.get("record") == "run" for record in contents.records):
        typer.echo(f"No runs indexed in {resolved_root / INDEX_FILE_NAME}")
    else:
        typer.echo(render_run_table(contents.records))
    if contents.invalid_lines:
        typer.echo(f"Skipped {contents.invalid_lines} unreadable index line(s).", err=True)


@runs_app.command("review")
def runs_review(
    run: Annotated[
        str,
        typer.Argument(
            help="Run id, bundle path or folder name, or a unique prefix of 8+ characters."
        ),
    ],
    edit_minutes: Annotated[
        float | None,
        typer.Option("--edit-minutes", min=0, help="Minutes spent editing the output."),
    ] = None,
    published: Annotated[
        bool | None,
        typer.Option("--published/--not-published", help="Whether the output was published."),
    ] = None,
    factual_errors: Annotated[
        int | None,
        typer.Option("--factual-errors", min=0, help="Factual errors found in the output."),
    ] = None,
    images_replaced: Annotated[
        int | None,
        typer.Option("--images-replaced", min=0, help="Images replaced by hand."),
    ] = None,
    note: Annotated[str | None, typer.Option("--note", help="Free-text review note.")] = None,
    runs_root: RunsRootOption = Path("run"),
) -> None:
    """Append one human review of an indexed run; fields left out stay null."""
    try:
        review = RunReview(
            edit_minutes=edit_minutes,
            published=published,
            factual_errors=factual_errors,
            images_replaced=images_replaced,
            note=note,
        )
    except ValidationError as error:
        fields = sorted({str(item["loc"][0]) for item in error.errors() if item["loc"]})
        reason = (
            f"invalid {', '.join(fields)}" if fields else "a review must record at least one field"
        )
        typer.echo(f"Review refused: {reason}", err=True)
        raise typer.Exit(code=2) from None
    resolved_root = runs_root.expanduser().resolve()
    index_path = resolved_root / INDEX_FILE_NAME
    try:
        run_id = resolve_run_id(read_index(resolved_root).records, run)
    except LookupError as error:
        typer.echo(f"Review refused: {error.args[0]}", err=True)
        raise typer.Exit(code=2) from None
    except OSError:
        typer.echo(f"Review refused: cannot read run index: {index_path}", err=True)
        raise typer.Exit(code=2) from None
    try:
        append_index_record(resolved_root, review_record(run_id, review))
    except OSError:
        typer.echo(f"Review refused: run index not writable: {index_path}", err=True)
        raise typer.Exit(code=2) from None
    typer.echo(
        json.dumps(
            {"status": "REVIEWED", "run_id": run_id, "index": str(index_path)},
            ensure_ascii=True,
        )
    )


@app.command()
def manifest(run_dir: Path = typer.Argument(..., exists=True, file_okay=False)) -> None:
    """Print the redacted manifest from a completed local RunBundle."""
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.is_file():
        raise typer.BadParameter("run directory does not contain manifest.json")
    typer.echo(manifest_path.read_text(encoding="utf-8"))


@trace_app.command("export")
def trace_export(
    source: Annotated[Path, typer.Argument(exists=True, file_okay=False)],
    output: Annotated[Path, typer.Option("--output", "-o", help="Destination HTML file.")],
    include_thumbnails: Annotated[
        bool,
        typer.Option(
            "--include-thumbnails",
            help="Embed bounded bundle-local images; never enabled by default.",
        ),
    ] = False,
) -> None:
    """Render one RunBundle, legacy result dir, or benchmark case to offline HTML."""
    exported = export_trace(source.resolve(), output.resolve(), include_thumbnails)
    typer.echo(str(exported))


@app.command()
def serve() -> None:
    """Serve the stateless local FastAPI adapter on 127.0.0.1 by default."""
    try:
        import uvicorn
    except ImportError as error:
        raise typer.BadParameter("install the 'server' extra to use vidsnap serve") from error
    from vidsnap.api import DEFAULT_HOST, create_app

    uvicorn.run(create_app(), host=DEFAULT_HOST, port=8000)


@app.command()
def conformance() -> None:
    """Run offline package conformance checks when the release module is available."""
    try:
        from vidsnap.conformance import run_conformance
    except ImportError:
        typer.echo("Conformance checks are not installed yet.", err=True)
        raise typer.Exit(code=1) from None
    report = run_conformance()
    typer.echo(json.dumps(report.model_dump(mode="json"), ensure_ascii=True))
    if not report.passed:
        raise typer.Exit(code=1)


def _benchmark_availability(operation: str) -> dict[str, str | bool]:
    """Expose an honest offline-safe benchmark availability result."""
    config = HarnessConfig.from_env()
    if not config.api_key:
        return {
            "status": "BLOCKED_LIVE_BENCHMARK",
            "operation": operation,
            "reason": "No local provider credential is configured; no live benchmark was run.",
            "provider_configured": False,
        }
    return {
        "status": "NOT_YET_SUPERIOR",
        "operation": operation,
        "reason": (
            "A local dataset manifest and evaluator are required before a live comparison can run."
        ),
        "provider_configured": True,
    }


@benchmark_app.command("run")
def benchmark_run() -> None:
    """Report whether a safe live benchmark invocation is currently possible."""
    typer.echo(json.dumps(_benchmark_availability("run"), ensure_ascii=True))


@benchmark_app.command("compare")
def benchmark_compare() -> None:
    """Report whether a measured local Direct-vs-Harness comparison is available."""
    typer.echo(json.dumps(_benchmark_availability("compare"), ensure_ascii=True))


@benchmark_app.command("evaluate")
def benchmark_evaluate(
    input_json: Annotated[
        Path,
        typer.Argument(
            metavar="INPUT_JSON",
            help="Trust evaluation input: sealed manifest and paired outcomes.",
        ),
    ],
    output: Annotated[Path, typer.Option("--output", help="Destination trust report JSON.")],
) -> None:
    """Evaluate trust metrics offline from one sealed manifest and its outcomes."""
    try:
        raw = input_json.read_text(encoding="utf-8")
        parsed = TrustEvaluationInput.model_validate(json.loads(raw))
        report = evaluate_trust(parsed.manifest, parsed.outcomes)
        destination = output.expanduser().resolve()
        text = json.dumps(
            report.model_dump(mode="json"),
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        destination.write_text(text + "\n", encoding="utf-8")
    except (ValueError, OSError) as error:
        typer.echo(f"benchmark evaluate refused: {type(error).__name__}", err=True)
        raise typer.Exit(code=2) from None
    typer.echo(
        json.dumps(
            {"status": "EVALUATED", "output": str(destination)},
            ensure_ascii=True,
            separators=(",", ":"),
        )
    )


def main() -> None:
    """Run the VidSnap Harness command line application."""
    app()
