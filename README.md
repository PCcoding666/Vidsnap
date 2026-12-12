# VidSnap

**Turn a local video into Markdown notes with key frames and timestamps.**

[中文指南](docs/zh.md) · [Sample note](docs/sample-note.md) · [Installation](#30-second-demo) · [Troubleshooting](#troubleshooting) · [Developer docs](docs/README.md)

```sh
vidsnap note lecture.mp4 --language en
```

Open **`lecture-notes/notes.md`** in your editor. Each illustration sits beside
the explanation it supports. The time below it comes from the captured frame,
so you can jump back to the same moment in your player.

<details>
<summary>Inside the AI workflow</summary>

Video → Agent → Tools → Evidence → Verified Output → Replayable Trace

Build auditable video agents with bounded tools, plugins, and replayable traces.
The note recipe uses a fixed sequence. Its checks cover structure and evidence
references. Review the writing and captions before sharing.

</details>

## 30-second demo

Install from this repository with **Python 3.10+** and Git. The distribution is
`vidsnap-harness` and the command is `vidsnap`. Use this source checkout for
the new `note` command. The v0.1.1 release predates it.

```sh
git clone --depth 1 https://github.com/PCcoding666/Vidsnap.git
cd Vidsnap
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
vidsnap --help
vidsnap demo
```

After installation the demo runs offline without a key, FFmpeg or a video.
Open **[the sample](docs/sample-note.md)** or `vidsnap-demo/notes.md` locally.
Click a time in the demo to inspect its synthetic evidence. Open
`vidsnap-demo/trace.html` to see the steps behind the notes.

## Quick Start

For your own recording, install **FFmpeg** with `ffprobe` on your PATH.
Live runs send sampled images and text to Qwen and audio to DashScope for
transcription. Provider charges may apply. Use media you have permission to process.

This Bash or Zsh example selects **DashScope** for both tasks. Paste your key
at the hidden prompt. Replace `lecture.mp4` with a local file.

```sh
export VIDSNAP_QWEN_ENDPOINT=dashscope
printf 'DashScope key (hidden) '
read -rs VIDSNAP_DASHSCOPE_API_KEY
export VIDSNAP_DASHSCOPE_API_KEY
vidsnap note "lecture.mp4" --language en
```

Omit `--language en` for Chinese. To choose a new folder, add `-o my-notes`.
The default provider setting is Qwen on Token Plan. See [key options](#provider-options)
for the two-key setup.

## What VidSnap does

| From one video | Where to look |
| --- | --- |
| Main idea, takeaways, sections and recap | `lecture-notes/notes.md` |
| Cited screenshots with relative links | `lecture-notes/images/` |
| Private transcript, sampled frames, run log and structured result | `run/<id>/` |
| Local list of runs | `vidsnap runs list` |

## Why VidSnap exists

Why not another video summarizer? When a tutorial shows a setting for two
seconds, a paragraph about it can leave out the exact control. A saved frame
and a time to revisit give you a way to check the instructions.

## What is a trace

A trace records the tools, evidence references, checks and outcome of one run.
Try this with the demo. For your video, substitute the directory printed after
`Run`. The HTML opens offline.

```sh
vidsnap trace export vidsnap-demo/run -o walkthrough.html
```

## How to extend

[Core](src/vidsnap/runtime/) · [Plugin template](examples/plugin-template/README.md) · [Recipe source](src/vidsnap/recipes/) · [Provider guide](docs/providers.md)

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
