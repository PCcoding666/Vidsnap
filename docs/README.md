# VidSnap documentation

Start with [a recording and a checklist](../README.md#quick-start) or the
[中文指南](zh.md). Read a [sample note](sample-note.md), then try
`vidsnap demo` for a local replay with clickable evidence.

## Choose a workflow

| I want to… | Start here |
| --- | --- |
| Install the CLI with no server | [Offline demo](../README.md#30-second-demo) |
| Find a screen, align steps or check a setting | [Screen guide](screen-evidence.md) |
| Connect an agent | [MCP over stdio](screen-evidence.md#connect-an-agent) · [Python](screen-evidence.md#python) |
| Write notes in Chinese or English | [Video notes](../README.md#video-notes) |
| Make an illustrated article or interview draft | [More workflows](../README.md#more-workflows) |
| Check what leaves my computer | [Provider settings](providers.md) · [Data review](default-tools-and-data-review.md) |
| Understand a failure | [Troubleshooting](../README.md#troubleshooting) · [Traces and replay](../README.md#what-is-a-trace) |
| Move off the former web app | [Migration guide](migration-to-harness.md) |

## Developer guide

Build auditable video agents with bounded tools, plugins, and replayable traces.

- [Core, Plugin and Recipe](../README.md#how-to-extend) introduces the layers.
  Read the [note recipe](../src/vidsnap/recipes/note.py) and
  [shared execution path](../src/vidsnap/recipes/article.py) to follow a note
  from prompt to exported frames.
- The [plugin template](../examples/plugin-template/README.md) includes
  validation commands and offline tests. The plugin trust boundary is the
  Python process that loads the code.
- The [provider guide](providers.md) shows how to inject a typed provider into
  `VideoHarness`. The [runtime](../src/vidsnap/runtime/) enforces the budgets.
  The fixed policy runs transcribe_audio before sample_evidence for audio inputs.
  In agentic mode the model chooses only allowed tools and receives tool results.
- The [trace format](trace-format.md) explains the private RunBundle, run index,
  price table, failure categories and human reviews. Legacy results without
  events are summary-only and are never reconstructed.
- Install the optional server extra with `python -m pip install '.[server]'`
  from a source checkout. `vidsnap serve` exposes [the local analysis API](../src/vidsnap/api/).
  The note command runs directly in your shell.

## Evaluation

[Benchmark evidence](../README.md#benchmark-evidence) · [Methodology](benchmark-methodology.md) · [Status](benchmark-status.md) · [Task evaluation](eval.md)

Infrastructure validation is not evidence that Harness beats Direct.
The trust benchmark makes no live result claims. The editorial evaluation
uses separate tasks, graders and reports.

## Project

[Contributing](../CONTRIBUTING.md) · [Project links](../README.md#contributing) · [Roadmap](../ROADMAP.md) · [Good first issues](good-first-issues.md) · [Security](../SECURITY.md) · [Release checklist](release-checklist.md) · [Changelog](changelog.md)

Project topics include video-ai, agent-harness, multimodal, ai-agents,
video-analysis, llm-evaluation, python, observability and agent-runtime.
