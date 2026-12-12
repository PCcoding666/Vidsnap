# VidSnap

**Check a tutorial against the screen recording. Give your AI agent the frame to cite.**

[中文指南](docs/zh.md) · [Try it locally](#30-second-demo) · [MCP setup](docs/screen-evidence.md#connect-an-agent) · [Python](docs/screen-evidence.md#python) · [Video notes](#video-notes)

Your guide says `Retries=3`. The recording shows **5**. VidSnap finds the
screen, reports the mismatch and saves the screenshot next to the instruction.

| Checklist | Screen reading | What to do |
| --- | --- | --- |
| `Mode=fast` | `match` · 00:00 · fast | Check the cited frame |
| `Retries=3` | **`conflict` · 00:03 · 5** | Correct the guide |
| `Region=west` | `unseen` | Look again in a narrower window |
| `Workers=2` | `changed` · 00:00 · 2 → 00:06 · 4 | Review both states |
| Apply changes | `review` · 00:06 | A visible label alone can't prove a click |

This is the [reproducible example](#quick-start). The screen tools run locally
with FFmpeg and OCR. No API key, audio upload or hosted account is needed.

<details>
<summary>Inside the AI workflow</summary>

Video → Agent → Tools → Evidence → Verified Output → Replayable Trace

Build auditable video agents with bounded tools, plugins, and replayable traces.
VidSnap checks references and explicit settings. Your agent or a person
reviews what the screenshots mean.

</details>

## 30-second demo

With [uv](https://docs.astral.sh/uv/), try the matcher directly from GitHub.

```sh
uvx --from git+https://github.com/PCcoding666/Vidsnap.git vidsnap verify --demo
```

This runs on two hand-written screen readings. It never opens a video. To
install with pip, use a source checkout with Git and Python 3.10+.

```sh
git clone --depth 1 https://github.com/PCcoding666/Vidsnap.git
cd Vidsnap
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
vidsnap verify --demo
vidsnap --help
```

## Quick Start

Install [FFmpeg](https://ffmpeg.org/download.html) with `ffprobe` on your PATH.
From the checkout, generate a nine-second settings walkthrough and scan it.

```sh
python -m pip install '.[screen]'
python examples/screen_demo.py
vidsnap verify vidsnap-example/workflow.mp4 --doc vidsnap-example/guide.md
```

Open **`workflow-verify/evidence.md`**. Check the screenshot at 00:03.
For your own clip, write one visible label or `field=value` per line in `guide.md`.
Use recordings you have permission to process and remove secrets first.

## What VidSnap does

```sh
vidsnap find recording.mp4 "Chat Trigger"
vidsnap align recording.mp4 --steps guide.md
vidsnap verify recording.mp4 --doc guide.md --strict --json
```

Each command writes Markdown, versioned JSON and only the cited images to a
fresh folder. `--strict` returns 3 when any step needs attention.
[Read the statuses and limits](docs/screen-evidence.md).

## Why VidSnap exists

Why not another video summarizer? A transcript can tell you what the presenter
said. The screenshot shows which value was visible a few seconds later.
OCR can misread it, so VidSnap keeps the frame and its presentation time.

## What is a trace

Run `vidsnap demo` to replay a separate synthetic note and its private trace.

```sh
vidsnap trace export vidsnap-demo/run -o walkthrough.html
```

## How to extend

[Core](src/vidsnap/runtime/) · [Plugin template](examples/plugin-template/README.md) · [Recipe source](src/vidsnap/recipes/) · [Provider guide](docs/providers.md)

## Video notes

Want an illustrated summary? [Preview a note](docs/sample-note.md) or open
`vidsnap-demo/notes.md` after the offline replay. For a real recording, this
separate workflow sends frames and text to Qwen and audio to DashScope.
Provider charges may apply. In Bash or Zsh, enter a DashScope key at the hidden prompt.

```sh
export VIDSNAP_QWEN_ENDPOINT=dashscope
printf 'DashScope key (hidden) '
read -rs VIDSNAP_DASHSCOPE_API_KEY
export VIDSNAP_DASHSCOPE_API_KEY
vidsnap note "lecture.mp4" --language en
```

Open `lecture-notes/notes.md`. Omit `--language en` for Chinese. Use a fresh
output directory with `-o`. The `note` command checks structure and references.
It does not run OCR checks against prose.

## Provider options

The note recipe reads local environment variables before it starts. It uses
`qwen3.8-max` by default. It never reads a key from the video, a command-line
argument or a checked-in config file.

| `VIDSNAP_QWEN_ENDPOINT` | Key for writing notes | Key for audio |
| --- | --- | --- |
| `token-plan` (default) | `VIDSNAP_QWEN_API_KEY` | `VIDSNAP_DASHSCOPE_API_KEY` |
| `dashscope` | `VIDSNAP_DASHSCOPE_API_KEY` | Same DashScope key |

The note and article recipes also recognize `QWEN_API_KEY` and
`DASHSCOPE_API_KEY` as fallbacks for their respective endpoints.
`VIDSNAP_QWEN_MODEL` can also select `qwen3.8-flash` or, on DashScope,
`qwen3.8-omni-flash`. The selected model and endpoint stay fixed through the run.
For `analyze` and `recipe interview`, see [their separate speech key](docs/providers.md#speech-recognition).

## Working with your notes

Keep `notes.md` and `images/` together when moving a note into a notebook.
You can rename the enclosing folder. Check numbers, names, captions and
omitted steps against the source. Sampling can miss a short slide. A valid
frame reference alone cannot establish that its caption is accurate.

The private run folder can include the entire audio track in segments, frame
images, transcript text and model-written content. The local index includes
paths and goals. Keep these out of shared folders and version control. Use
`--runs-root` or `VIDSNAP_RUNS_ROOT` to put them elsewhere. The export folder
and the private run directory must be separate.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| `No such command 'note'` | Activate the new environment, run `python -m pip install .` in this checkout and check `vidsnap --help`. |
| Missing executable | Check `ffmpeg -version` and `ffprobe -version` in the same terminal. |
| Folder already exists | Use a fresh `-o` folder. To repeat the demo, use `vidsnap demo --output-dir demo-2`. |
| `BLOCKED` or provider access failure | Check the endpoint, the matching key and audio access in the table above. |
| `FAILED`, `PARTIAL` or `EXHAUSTED` | Inspect the printed run directory with `vidsnap trace export`. Check the failed step or budget before retrying. |

`vidsnap note` exits with 0 after exporting a note, 2 on invalid setup or
arguments, and 1 on a run or export failure. Failed runs can still leave a
private record. Only local files are accepted. No hosted account or server
is needed to run the CLI.

## More workflows

| Goal | Command |
| --- | --- |
| Illustrated Chinese article | `vidsnap recipe article talk.mp4 --output-dir article` |
| Interview transcript and editorial draft | `vidsnap recipe interview interview.mp4 --output-dir interview` |
| Structured analysis | `vidsnap analyze talk.mp4 --goal "List the steps"` |
| Installation and contract checks | `vidsnap conformance` |

The article command keeps its existing DashScope default. The [CLI guide](docs/README.md)
covers plugins, recipes, Python integration and the optional localhost adapter.
For development, run `python -m pip install -e '.[server,dev]'` from a source checkout.

### How the AI run stays bounded

The fixed policy runs transcribe_audio before sample_evidence when audio is
present. In `analyze --mode agentic`, the model chooses only allowed tools and receives tool results
under the same runtime budgets. A plugin crosses a trust boundary because it
runs with your process permissions. Install only code you trust. Older results
without step records remain summary-only and are never reconstructed.

## Benchmark evidence

The offline [benchmark methodology](docs/benchmark-methodology.md) describes
`vidsnap benchmark evaluate INPUT_JSON --output REPORT_JSON`. Its scope is
narrow. Infrastructure validation is not evidence that Harness beats Direct.

> benchmark infrastructure ready; current results are not statistically meaningful.

This guide makes no live result claims. The [task evaluation guide](docs/eval.md)
covers separate experiments for editorial tasks.

## Contributing

[Contributing](CONTRIBUTING.md) · [Roadmap](ROADMAP.md) · [Security](SECURITY.md) · [Maintainers](MAINTAINERS.md) · [Changelog](docs/changelog.md) · [MIT license](LICENSE)
