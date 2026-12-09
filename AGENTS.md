# Repository Guidelines

Public instructions for any coding agent working in this repository. Follow them exactly. If a requested change conflicts with this document, surface the conflict instead of proceeding silently.

## Architecture

VidSnap Harness is a Python src-layout package. All runtime code lives in src/vidsnap/, organized around these components:

- contracts — typed public contracts shared across every module. This is the integration surface of the project.
- Core runtime — the bounded loop that orchestrates a run. It executes only registered tools and plugins through contracts, under declared budgets. It calls model/provider capabilities only through typed ports — never raw clients, endpoints, or credentials.
- Local video ports — file-system-backed ports for local video and subtitle ingestion. These are the only components that touch user media.
- Providers — model adapters behind typed provider ports. Qwen qwen3.8-max on Token Plan is the default/reference; the model and endpoint are chosen before a run from a fixed allow-list (`APPROVED_QWEN_MODELS`, `ENDPOINT_BASE_URLS` in `config.py`) via `VIDSNAP_QWEN_MODEL` and `VIDSNAP_QWEN_ENDPOINT`, never from a request, a prompt or model output; the bundled Qwen provider enforces concurrency of at most two; keys come only from local environment variables. An application may inject a conforming ProviderProtocol before a run; provider, model, or base_url cannot be switched during a run.
- Bounded tools and plugins — the capability layer. Tools and plugins are registered explicitly, validated against allow-lists, and constrained by explicit budgets. Neither spawns shells, browsers, or network connections on its own.
- Recipes — versioned task packages with fixed goals and budgets, implemented as typed Python models plus their adapters, runners, and renderers — not merely declarative data.
- RunBundles — write-once run artifacts recording immutable, auditable events plus outputs. They are never committed to the repository.
- API adapter — thin adapter exposing the core runtime; it holds no business logic.
- Benchmark and prompts — benchmark definitions and prompt templates. Benchmark profiles under benchmarks/ are documentation only.
- Offline trace/replay — every run records immutable events; traces replay offline against recorded fixtures with no network and no model calls.

Dependency direction: contracts depend on nothing; tools and plugins implement contract interfaces; providers implement the typed provider ports; the core runtime depends on contracts and the typed provider ports, calling model/provider capabilities only through them; the API adapter depends on the core runtime; trace/replay depends only on contracts and event records. Nothing depends on the API adapter.

## Scope and boundaries

VidSnap Harness is a local, single-user harness for bounded video analysis runs with Qwen as the locked default/reference provider behind typed provider ports (a conforming ProviderProtocol is injectable before a run). It intentionally excludes:

- Users, authentication, accounts, multi-tenancy, or SaaS integration.
- Databases, queues, Redis, Celery, or OSS persistence.
- Frontend code, job queues, or server-side or shared run history. The CLI's local, append-only run index (`<runs-root>/index.jsonl`), rebuildable from RunBundles and never written by the API adapter, is in scope.
- Arbitrary prompt/model/provider proxy endpoints.

Stay within this scope. Changes outside it require an explicit, separate decision; do not fold them into unrelated work.

## Tests

- Add or update tests before changing production behavior.
- Tests must be offline and deterministic: no network, no model calls, no real media. Use recorded fixtures and offline replay.
- Preserve compatibility: public contracts, recipe and RunBundle formats, CLI behavior, and conformance checks change only through an explicit, versioned, tested change — never silently.
- Keep changes minimal and scoped to the task; no drive-by refactors.
- Preserve user/source data: never modify, move, or delete user data or fixtures as a side effect of a change or cleanup.
- Every change must pass the exact public gates:
  - ruff format --check src tests scripts
  - ruff check .
  - mypy src
  - python -m pytest -q
  - python -m build
  - vidsnap conformance
  - python scripts/secret_scan.py
  - git diff --check

Four-space Python indentation and strict typed public contracts are enforced by these gates.

## Security

Never commit, publish, or embed in artifacts or fixtures: credentials, API keys, cookies, .env files, media, datasets, RunBundles, run indexes (`index.jsonl`), benchmark results, or raw provider requests/responses.

- Keys come only from local environment variables; never log them, serialize them into traces, or hard-code them.
- Never weaken, bypass, or rewrite gates, conformance checks, or security tooling to make a change pass.

## Allowed patterns

- Typed ports: model and video access only behind explicit typed interfaces.
- Allow-lists: tools, paths, commands, and URL schemes validated against explicit lists.
- Explicit budgets: step, time, token, and size limits declared up front and enforced by the core runtime.
- Immutable, auditable events: append-only run records that replay offline.
- Provider pinning: Qwen (qwen3.8-max on Token Plan) as the default/reference, with the model and endpoint selectable only from the allow-list in `config.py` through local environment variables; a conforming ProviderProtocol may be injected by the application before a run; concurrency of at most two, enforced by the bundled Qwen provider (custom providers may differ); environment-variable key sourcing; no provider, model, or base_url switching during a run.

## Forbidden patterns

- Arbitrary shell, browser, URL, model, prompt, or provider execution — anything not routed through an allow-listed, budgeted tool.
- Silent contract changes: altering contracts, formats, defaults, or conformance behavior without tests and a versioned change.
- Networked unit tests: any test requiring network, model endpoints, or credentials.
- SaaS, accounts, databases, queues, frontend code, job state, or server-side or shared run history (the local CLI run index is the only permitted cross-run record).


## Issue 流程

1. **方案与复核**（`plan-proposed`）。方案写在 issue 正文。已有 issue 模板继续使用。`issues: opened` 触发 `.github/workflows/issue-notify.yml` 通知 Grok Bot（secrets：`GROKBOT_ISSUE_WEBHOOK_URL`、`GROKBOT_ISSUE_WEBHOOK_AUTH`）。复核评论以 `<!-- grokbot:plan-review v1 verdict=… -->` 开头。指令见 `docs/agents/grok-bot-prompt.md`。
2. **开工**（`in-progress`）。维护者回复「开工」后，从最新 `origin/vidsnap_slim` 开分支，跑公开门禁（ruff / mypy / pytest / build / conformance / secret_scan），向 `vidsnap_slim` 开 PR（`Closes #<n>`）。
3. **审查**（`in-review`）。Harness CI 与独立审查。
4. **合并**（`ready-to-merge`）。维护者确认后 squash 合并。`vidsnap_slim` 上 Harness CI 结束后 `deploy-notify.yml` 通知 Grok Bot 只读跟进（`<!-- grokbot:deploy v1 status=… -->`）。

阶段标签：`plan-proposed`、`in-progress`、`in-review`、`ready-to-merge`。不要提交密钥、媒体、RunBundle 或原始 provider 响应。
