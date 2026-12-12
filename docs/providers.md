# Providers

VidSnap keeps every model call behind typed provider ports. A provider is the
single place where your application talks to a model; the bounded harness loop,
the verifier, and the tool ports never see a raw client, an endpoint, or a
credential.

Two built-in providers ship with the package: `QwenProvider` for live runs
against the approved Qwen endpoint and `MockProvider` for offline work.
Anything that satisfies the runtime `ProviderProtocol` contract can be injected
instead.

## Keys by command

| Command | Synthesis | Speech recognition |
| --- | --- | --- |
| `demo` | Offline replay | Offline replay |
| `note` | Token Plan by default. Set `VIDSNAP_QWEN_ENDPOINT=dashscope` for a single-key setup. | `VIDSNAP_DASHSCOPE_API_KEY` |
| `recipe article` | DashScope by default. Use `--endpoint token-plan` for Token Plan. | `VIDSNAP_DASHSCOPE_API_KEY` |
| `analyze`, `recipe interview` | `VIDSNAP_QWEN_API_KEY` for the configured endpoint | `VIDSNAP_ASR_API_KEY`, otherwise the text key |

The note and article recipes use the typed [synthesis port](../src/vidsnap/eval/providers.py).
They read `VIDSNAP_QWEN_API_KEY` for Token Plan or `VIDSNAP_DASHSCOPE_API_KEY`
for DashScope. The respective fallbacks are `QWEN_API_KEY` and `DASHSCOPE_API_KEY`.
Audio goes to the native DashScope speech endpoint. A Token Plan key alone
cannot enable that service. The [note quick start](../README.md#quick-start)
uses one DashScope key. The general `VideoHarness` integration below has its
own speech key as shown in the last row.

## The provider boundary

The application chooses one provider before a run. The provider object is
passed in at construction time, and from that point on it is fixed. The agent
cannot choose or switch provider/model/base_url during a run. This is enforced
structurally: the request objects the provider receives
(`AgentStepRequest`) and the decisions it returns (`AgentDecision`,
`ToolPlan`) carry no provider, model, or base_url fields, so there is nothing
for a model response to influence even in principle.

```python
from vidsnap.providers import MockProvider
from vidsnap.harness import VideoHarness

harness = VideoHarness(provider=MockProvider())
# provider is now wired into the model, planner, and agent-model ports
```

`VideoHarness` accepts either `provider=` or the lower-level `model=` /
`planner=` ports, never both at once. Passing both raises `ValueError`. A
provider does not supply speech recognition; pass `recognizer=` explicitly or
audio transcription is skipped for that run.

## ProviderProtocol and ProviderIdentity

`ProviderProtocol` is a `typing.Protocol` (runtime checkable) that merges the
three model ports plus one read-only identity:

```python
from vidsnap.providers import ProviderIdentity, ProviderProtocol

class ProviderProtocol(AgentModelPort, ToolPlanningPort, VideoModelPort, Protocol):
    @property
    def identity(self) -> ProviderIdentity: ...
```

A complete provider must implement:

| Method | Purpose |
| --- | --- |
| `analyze_evidence(evidence, goal) -> ModelResponse` | Produce a schema-valid result for typed, captured evidence. |
| `plan_tools(probe, goal) -> ToolPlanResponse` | Choose a bounded subset of `transcribe_audio` / `sample_evidence`. |
| `decide_next(request) -> AgentDecisionResponse` | Return exactly one bounded tool-call batch or one final answer. |
| `identity` (read-only property) | The fixed `ProviderIdentity` used by discovery, selection, and audit. |

`ProviderIdentity` is a frozen dataclass with three fields: `id`, `model`, and
`base_url`. Each `ProviderIdentity` value is immutable once constructed, and the
application keeps the run-selected identity to record which provider served a
run.

## Built-in providers

### QwenProvider

QwenProvider is the reference provider. It subclasses `QwenCompatibleClient`,
which speaks the OpenAI-compatible chat-completions protocol against one of
two approved endpoints, with a semaphore capping model concurrency at two.
The model and endpoint are fixed when the client is constructed, from the
allow-list in `vidsnap.config` (`APPROVED_QWEN_MODELS`: `qwen3.8-max`,
`qwen3.8-flash`, `qwen3.8-omni-flash`; `ENDPOINT_BASE_URLS`: `token-plan`,
`dashscope`), selected with `VIDSNAP_QWEN_MODEL` and `VIDSNAP_QWEN_ENDPOINT`.
Nothing that arrives during a run can change them. The client reads only the
typed inputs each port receives and sends evidence images only as base64 data
URLs (JPEG, PNG, or WebP, at most 5 MB each), each preceded by a
`[frame-id @ MM:SS]` label so captions and timestamps stay bound to the frame
they describe.

```python
import os
from vidsnap.providers import QwenProvider
from vidsnap.harness import VideoHarness

provider = QwenProvider(api_key=os.environ["VIDSNAP_QWEN_API_KEY"])
harness = VideoHarness(provider=provider)
result = await harness.run(source, goal)
```

The key comes only from local environment variables (`VIDSNAP_QWEN_API_KEY`
or `QWEN_API_KEY`). Without a key, every port raises `ProviderUnavailable`,
which the harness maps to a truthful `BLOCKED` terminal state. A live model
response that is not a valid structured result raises `ProviderError` or
`AgentDecisionFormatError`, mapped to `FAILED`.

### Speech recognition

Speech recognition is not part of `QwenProvider`. The built-in recognizer,
`QwenAsrRecognizer`, runs `qwen-audio-3.1-asr-flash` and is built by `VideoHarness` and
the interview recipe from the same `HarnessConfig`. Token Plan serves text
models only, so it sends audio to a different endpoint than the text model:

| | Text model (`QwenProvider`) | Speech recognizer |
| --- | --- | --- |
| Endpoint | Token Plan | public DashScope native API (`https://dashscope.aliyuncs.com/api/v1`, path `services/aigc/multimodal-generation/generation`) |
| Key | `VIDSNAP_QWEN_API_KEY`, else `QWEN_API_KEY` | `VIDSNAP_ASR_API_KEY`, else the text-model key |
| Timeout | `HarnessConfig.request_timeout_seconds` (120 s) | the same value |

Both endpoints are constants in `vidsnap.config`. Neither is an argument or an
environment variable, and `HarnessConfig.base_url` still accepts only the Token
Plan URL. `QWEN_ASR_IDENTITY.base_url` is the speech endpoint; the run header
records the recognizer's id and model only.

Audio is sent as Base64 data URIs, never uploaded to object storage.

**The request.** `qwen-audio-3.1-asr-flash` is not served by the OpenAI-compatible
endpoint (`/compatible-mode/v1/chat/completions` answers 404 "Unsupported model ... for
OpenAI compatibility mode"), so the recognizer calls the native API:

```json
POST https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation
Authorization: Bearer <key>

{"model": "qwen-audio-3.1-asr-flash",
 "input": {"messages": [{"role": "user", "content": [
   {"type": "input_audio", "input_audio": {"data": "data:audio/mpeg;base64,..."}}]}]},
 "parameters": {"format": "mp3", "sample_rate": "16000"}}
```

`parameters.format` is required (omitting it is a 400 `UNSUPPORTED_FORMAT` "format is
empty") and must match the bytes: `wav`, `mp3` or `aac` from the segment's MIME type
(`audio/wav` and its aliases, `audio/mpeg` or `audio/mp3`, `audio/aac`); any other MIME type
is refused with a `validation` failure before a request is sent. `sample_rate` is a string:
the WAV header's own rate when the file is a PCM WAV, else `"16000"`, which is what the
harness extracts. The reply's `output.text` is the transcript, with `output.sentence.text` as
a fallback; a reply with neither is an `invalid_response` failure. `usage.duration` (seconds
of audio), `usage.input_tokens` and `usage.output_tokens` are read when present; the
evaluation recognizer reports the token counts in its `ProviderUsage`.

**Language.** `language_hints` is omitted, so the model detects the language. The provider
documents that the parameter may be left out when the language is not known in advance. The
same 7-second Chinese clip gave the same text with and without `["zh"]`, and a synthetic
English sentence was transcribed correctly without it (checked live on 2026-10-10 for MP3,
AAC and WAV input).

**Limits.** The provider documents at most 5 minutes of audio per request for this model,
and a 10 MB limit on Base64 input in its HTTP API reference (a general-guide page says 2 GB
per file; the 10 MB cap is kept here). Its model page lists a maximum input of 7,168 tokens
and a maximum output of 1,024 tokens. Measured live (2026-10-10): a 192 s clip used 2,461
input and 367 output tokens (about 13 and 2 per second), and 7 s clips about 20 input tokens
per second because of a fixed overhead. A 240 s segment would use about 3,000 input tokens,
under the limit. Dense speech in a long segment could approach the output limit; that has
not been tested.

**What is sent.** The harness extracts the video's audio through the media port as
16 kHz mono MP3 at 48 kbps (`libmp3lame`) and cuts it by duration into standalone
files of at most 240 s (`ASR_SEGMENT_SECONDS`), one request per file, with
`data:audio/mpeg;base64,...` in the request. Transcripts are joined in order with
a newline. If the installed FFmpeg has no LAME encoder, the files are ADTS AAC
(`.aac`, `audio/aac`) instead; the run records which. A final segment shorter than
1 s is merged into the others rather than sent alone, and the source video's
metadata (title, location) is not copied into the files.

| | Size |
| --- | --- |
| MP3, 48 kbps (sent) | about 6 KB per second, 360 KB per minute, 21.6 MB per hour |
| Base64 of that (on the wire) | about 480 KB per minute |
| A 240 s segment, Base64 | about 1.9 MB |
| WAV, 16 kHz mono 16-bit (before) | 32 KB per second, 1.9 MB per minute; 2.56 MB per minute as Base64 |

MP3 at 48 kbps is 5.3 times smaller than the WAV it replaces. A 192 s synthetic
clip went from 8.2 MB of Base64 WAV to 1.5 MB of Base64 MP3. The 240 s segment
length keeps 60 s under the provider's documented limits for
`qwen-audio-3.1-asr-flash` (at most 5 minutes and 10 MB per request, Base64 included); at this bitrate the
duration limit binds long before the size limit does. Each cut can cost the
decoder about 33 ms of audio at the start of a segment.

Only recognizers that set `accepts_compressed_audio = True` are sent compressed
audio; `QwenAsrRecognizer` and the evaluation recognizer do. A recognizer without
it, including the benchmark transcriber and a custom `local_fallback`, still gets
one mono WAV file with `audio/wav`, as before. A `QwenAsrRecognizer` with a
`local_fallback` sends compressed audio only when that fallback also declares it,
because the fallback is handed the same bytes and MIME type.

**WAV and the chunker.** `Base64AudioChunker` now applies only to WAV. Audio that
fits in one chunk (7,000,000 bytes by default, about 9.3 MB once Base64-encoded,
under the provider's documented 10 MB request limit) is sent unchanged. A
longer PCM WAV file is cut on sample-frame boundaries, and every piece gets its
own header with the original sample rate, channel count and bit depth, so each
request carries a valid WAV file. Longer audio in any other format cannot be
cut without a decoder, so the recognizer raises `ProviderError` (and uses the
explicit `local_fallback`, if one was given). Compressed audio is never cut by
bytes: it is sent whole, or refused with `ProviderError` if its Base64 form
would exceed 10 MB.

**What the trace records.** The `transcribe_audio` phase event carries
`audio_format` (`mp3`, `aac`, or `wav` for the whole-file fallback),
`audio_segments`, `audio_bytes` (file bytes sent, before Base64) and
`audio_segment_seconds` (`null` for WAV) in its existing summary payload. No
event kind was added. `vidsnap eval` counts MP3 and AAC artifacts in
`asr_upload_bytes`.

Format check (Bailian documentation snapshot, `asr-model.md` and the ASR HTTP API
reference): the documented `parameters.format` values include `wav`, `mp3` and `opus`, and
the documented Base64 MIME types are `audio/wav` and `audio/mpeg`. `aac` and `audio/aac`
are not among the documented examples, so they were checked with a live call on 2026-10-10:
7 seconds of ADTS AAC with `format` `aac` and `data:audio/aac;base64,...` was accepted and
gave the same transcript as the MP3 and WAV of the same clip. `m4a` is not used, so the
fallback is ADTS AAC rather than M4A.

### MockProvider

MockProvider is deterministic offline. It takes no configuration, depends on
nothing, and ignores every model input: `analyze_evidence` always returns
`VideoAnalysisResult(summary="mock", claims=[])`, `plan_tools` picks
`transcribe_audio` only when the probe reports audio, and `decide_next`
always returns one final answer. Its identity is
`ProviderIdentity(id="mock", model="mock", base_url="offline://mock")`.

```python
import asyncio
from vidsnap.providers import MockProvider, assert_provider_contract

async def main() -> None:
    await assert_provider_contract(MockProvider())

asyncio.run(main())
```

## Conformance checking

`assert_provider_contract` in `vidsnap.providers.testing` (also exported from
`vidsnap.providers`) is a deterministic, async conformance probe. It checks
that the object satisfies the runtime `ProviderProtocol`, that its identity is
a fully populated `ProviderIdentity`, and that all three ports return the
typed response objects with non-negative usage counters. The helper itself
uses fixed in-memory fixtures and contains no network logic, but the provider
methods it calls may perform network requests; use `MockProvider` or a fake
transport for offline tests.

```python
from vidsnap.providers import MockProvider, assert_provider_contract

async def test_my_provider_conforms() -> None:
    await assert_provider_contract(MyProvider())
```

A failing check raises `AssertionError` with the offending property. Run it in
your own test suite before shipping a provider.

## Injecting providers

### VideoHarness

```python
from vidsnap.providers import MockProvider
from vidsnap.harness import VideoHarness

provider = MockProvider()
harness = VideoHarness(provider=provider)

assert harness.model is provider        # VideoModelPort
assert harness.planner is provider      # ToolPlanningPort
assert harness.agent_model is provider  # AgentModelPort
```

`provider=` is mutually exclusive with `model=` and `planner=`; combining them
raises `ValueError` so a run can never mix two model stacks.

### InterviewRecipeRunner

```python
from vidsnap.providers import MockProvider
from vidsnap.recipes import InterviewRecipeRunner

runner = InterviewRecipeRunner(provider=MockProvider())
result = await runner.run(source, output_dir)
```

The runner wires the provider in as its `agent_model`. `provider=` and
`agent_model=` are mutually exclusive for the same reason. The recipe's goal,
budgets, and tool registry stay fixed recipe constants regardless of which
provider is injected.

Pass `run_dir=` to keep the run's RunBundle there whatever the outcome; the
result reports it as `run_path`. Without it the bundle lives in a private
temporary directory removed when `run()` returns. `vidsnap recipe interview`
always passes a directory under its runs root.

## Entry-point discovery

Provider entry points use an explicit allow-list. Third-party packages
advertise a zero-argument factory in the `vidsnap.providers` entry-point
group:

```toml
# in the provider package's pyproject.toml
[project.entry-points."vidsnap.providers"]
mock = "vidsnap.providers.mock:MockProvider"
```

Your application then names exactly which entry points may load:

```python
from vidsnap.providers import PROVIDER_ENTRY_POINT_GROUP, discover_allowed_providers

providers = discover_allowed_providers(["mock"])
# group is PROVIDER_ENTRY_POINT_GROUP == "vidsnap.providers"
```

Discovery loads only entry points whose name appears in the allow-list,
preserves entry-point order, and validates each candidate:

- the factory must be callable with zero arguments;
- the instance must satisfy the runtime `ProviderProtocol`;
- the identity must be a valid `ProviderIdentity` with non-empty
  `id`, `model`, and `base_url`;
- `identity.id` must equal the entry-point name.

Any violation raises `ValueError` naming the entry point. Discovery never
invokes a model port: no prompts are sent while listing providers.

## Trust model

Provider plugins are trusted code, not sandboxed content. Loading a provider
entry point executes the provider package's import-time code with your
application's full privileges, and a provider sees every typed request the
harness sends. The allow-list is an explicit selection mechanism that you
control, not a security boundary; audit a provider package before listing it.

Credentials are the one thing a provider identity may never carry. Custom
provider identities must not contain credentials: `id`, `model`, and
`base_url` name a provider, and secrets belong only in local environment
variables. The no-credentials guarantee covers built-in providers only; it
does not extend to third-party provider plugins, which are trusted code you
audit — the allow-list expresses your selection, not a credential-free
property.

Providers are also a separate extension axis from bounded tool plugins. Tool
plugins extend what evidence the loop may gather and are constrained by the
loop spec's allow-list; providers extend which model serves the three typed
ports. The two axes do not grant each other's capabilities: a provider can
never add tools, change budgets, or alter verifier rules, and a tool plugin
can never choose a model.

## Auditing and redaction

Provider-injected runs record their provider in the `RunBundle` manifest:
`id`, `model`, and `base_url`; legacy runs retain the legacy metadata
behavior. The URL is redacted before storage — `redact_provider_url`
preserves the scheme, host, port, and path while dropping userinfo, query
values, and fragments. Built-in providers keep credentials out of bundles: the
API key lives only in the provider client for the duration of a request, event
payloads are passed through key-based redaction before being appended to
`events.jsonl`, and no database or remote store is involved.

Each run's `run.started` event records the `id` and `model` of the provider
serving it when that is known: the built-in Qwen stack, or any port that
declares a `ProviderIdentity`. The URL is never repeated there, and exported
HTML traces omit the provider entirely.

When a call fails, a provider may raise
`ProviderError(message, failure=ProviderFailure(...))`, with `ProviderFailure`
from `vidsnap.contracts`, to record an allow-listed failure category, the HTTP
status, the request size, and any token counts the provider reported. The
built-in Qwen provider does this for its transport, HTTP-status, and
unusable-response failures. Without a record the kernel
categorizes the failure by exception type. See the
[trace format](trace-format.md) for the categories.

## What providers do not do

- Providers cannot change the model, endpoint, prompts, budgets, verifier, or
  terminal rules mid-run.
- BenchmarkProfile remains locked to qwen3.8-max, so benchmark evidence is
  always produced by the reference model even when other providers exist for
  application runs.
- Provider injection does not include speech recognition; ASR is a separate
  port you pass explicitly, and the built-in one uses its own endpoint and key
  (see [Speech recognition](#speech-recognition)).
