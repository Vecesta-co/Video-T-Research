# Providers

Video-T-Research has four independent capability slots. Each slot can use a
different provider and model, and every provider call goes through the same
offline guard, timeout policy, JSON repair, and error mapping.

| Slot | Protocol | Used for |
| --- | --- | --- |
| `stt` | `STTProvider.transcribe(audio_path, language)` | Word-timestamped speech-to-text |
| `vision` | `VisionProvider.describe(images, prompt, json_schema)` | Frame descriptions, on-screen text, visual entities |
| `reasoning` | `LLMProvider.complete(messages, json_schema, stream)` | Chapters, reports, answers, provider tests |
| `embedding` | `EmbeddingProvider.embed(texts)` | Moment vectors, topic segmentation, hybrid retrieval |

There is no required cloud service. The default configuration is fully local:

```text
stt       -> faster-whisper (profile-sized model)
vision    -> Ollama (profile-sized qwen3-vl)
reasoning -> Ollama (profile-sized qwen3)
embedding -> Ollama (nomic-embed-text)
```

`auto` means exactly that. An explicit provider or model always wins. If
`VTR_FAKE_PROVIDERS=1` is set, all four slots resolve to deterministic fakes for
tests, demos, and Playwright; the fakes never open a network connection.

## Profiles and default local models

`profiles.yaml` maps detected hardware to model sizes and resource limits.
`doctor` recommends a profile, and `models pull` installs its Ollama models.

| Profile | Speech | Vision | Reasoning | Embedding | Frames/min | Max frames |
| --- | --- | --- | --- | --- | ---: | ---: |
| Lite | tiny | `qwen3-vl:2b` | `qwen3:1.7b` | `nomic-embed-text` | 1 | 120 |
| Standard | base | `qwen3-vl:4b` | `qwen3:4b` | `nomic-embed-text` | 2 | 300 |
| Pro | small | `qwen3-vl:8b` | `qwen3:8b` | `nomic-embed-text` | 4 | 600 |
| Max | medium | `qwen3-vl:30b` | `qwen3:32b` | `nomic-embed-text` | 6 | 1200 |

Lite unloads the speech model before vision starts, so STT and vision weights are
not held in memory at the same time. Larger profiles may keep models resident.

## Provider matrix

| ID | Kind | Vision | Reasoning | Embeddings | STT | JSON schema | Multi-image |
| --- | --- | :---: | :---: | :---: | :---: | :---: | :---: |
| `ollama` | Local | yes | yes | yes | via faster-whisper | yes | yes |
| `openai` | Cloud | yes | yes | yes | no | yes | yes |
| `gemini` | Cloud | yes | yes | yes | no | yes, with prompt fallback | yes |
| `nvidia` | Cloud | yes | yes | yes | no | yes | yes |
| `deepseek` | Cloud | yes | yes | no | no | prompt JSON mode | no |
| `lmstudio` | Local | yes | yes | yes | no | depends on model | depends on model |
| `llamacpp` | Local | yes | yes | yes | no | depends on model | depends on model |
| `vllm` | Local | yes | yes | yes | no | depends on model | depends on model |
| `custom` | Either | yes | yes | yes | no | depends on server | depends on server |
| `faster-whisper` | Local | no | no | no | yes | n/a | n/a |
| `fake` | Test | yes | yes | yes | yes | yes | yes |

For LM Studio, llama.cpp, vLLM, and custom servers, "yes" describes the adapter's
wire support. The model you load must expose that capability. DeepSeek has no
embeddings endpoint in this application and sends a single image per request;
structured output falls back to a JSON-object hint and local validation.

## Built-in defaults

Model names are defaults, not restrictions. Override any slot in Settings, the
config file, or environment variables.

| Provider | Base URL | Reasoning default | Vision default | Embedding default | Key |
| --- | --- | --- | --- | --- | --- |
| Ollama | `http://127.0.0.1:11434` | profile `qwen3` | profile `qwen3-vl` | `nomic-embed-text` | none |
| OpenAI | `https://api.openai.com/v1` | `gpt-5-mini` | `gpt-5-mini` | `text-embedding-3-small` | `OPENAI_API_KEY` |
| Gemini | `https://generativelanguage.googleapis.com/v1beta` | `gemini-3.8-flash` | `gemini-3.8-flash` | `gemini-embedding-001` | `GEMINI_API_KEY` |
| NVIDIA NIM | `https://integrate.api.nvidia.com/v1` | `meta/llama-3.3-70b-instruct` | `meta/llama-3.2-11b-vision-instruct` | `nvidia/llama-3.2-nv-embedqa-1b-v2` | `NVIDIA_API_KEY` |
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-flash` | `deepseek-flash` | not supported | `DEEPSEEK_API_KEY` |
| LM Studio | `http://127.0.0.1:1234/v1` | first model from `/models` | same | same | optional |
| llama.cpp | `http://127.0.0.1:8080/v1` | first model from `/models` | same | same | optional |
| vLLM | `http://127.0.0.1:8000/v1` | first model from `/models` | same | same | optional |
| Custom | none | explicit model required | explicit model required | explicit model required | optional |

Local OpenAI-compatible servers use `local-model` as a placeholder; the adapter
asks `/models` for the first served model when one is available. An explicit
model in Settings skips that lookup.

Provider documentation used for these defaults:

- Ollama API: <https://docs.ollama.com/api>
- Ollama library: <https://ollama.com/library>
- OpenAI Chat Completions: <https://platform.openai.com/docs/api-reference/chat>
- Gemini API: <https://ai.google.dev/gemini-api/docs>
- NVIDIA NIM: <https://docs.api.nvidia.com/nim/reference/llm-apis>
- DeepSeek API: <https://api-docs.deepseek.com/>
- LM Studio server: <https://lmstudio.ai/docs/app/api/endpoints/openai>
- llama.cpp server: <https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md>
- vLLM OpenAI server: <https://docs.vllm.ai/en/latest/serving/openai_compatible_server.html>

## Ollama

Install Ollama from <https://ollama.com/download>, start it, and pull the models
for your profile.

```bash
ollama serve
ollama pull qwen3-vl:4b
ollama pull qwen3:4b
ollama pull nomic-embed-text
```

Or let the CLI do it:

```bash
vtr doctor
vtr models pull --profile standard
```

`doctor` reports the detected hardware, the recommended profile, which models
are already present, and the exact `ollama pull` commands still needed. It works
on a machine without Ollama too: the Ollama check becomes a warning with an
install hint instead of a crash. `vtr models pull` runs the same profile model
set through the `ollama` executable.

Environment options:

```bash
# Custom Ollama endpoint (either form is accepted).
VTR_OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_HOST=127.0.0.1:11434

# Pin a model per slot.
VTR_VISION__PROVIDER=ollama
VTR_VISION__MODEL=qwen3-vl:8b
VTR_REASONING__PROVIDER=ollama
VTR_REASONING__MODEL=qwen3:8b
VTR_EMBEDDING__PROVIDER=ollama
VTR_EMBEDDING__MODEL=nomic-embed-text
```

The Ollama adapter uses `/api/chat` for text and vision, `/api/embed` for
embeddings (with a legacy `/api/embeddings` fallback), and structured output via
the `format` field. On the Lite profile it asks Ollama to unload the model after
use with `keep_alive: 0`.

## OpenAI

```bash
OPENAI_API_KEY=sk-...
VTR_REASONING__PROVIDER=openai
VTR_REASONING__MODEL=gpt-5-mini
```

The adapter talks to the Chat Completions endpoint with `response_format`
`json_schema`, base64 data URLs for frames, and `/embeddings` for vectors. It
does not use the Responses API or upload media to a Files endpoint.

## Google Gemini

```bash
GEMINI_API_KEY=...
VTR_REASONING__PROVIDER=gemini
VTR_REASONING__MODEL=gemini-3.8-flash
```

Gemini uses the native `generateContent` and `streamGenerateContent` REST API.
The key is sent in `x-goog-api-key`, never in a URL. Structured output requests
use `responseJsonSchema`; if a model rejects that field, the adapter retries with
`responseMimeType: application/json` plus a schema hint in the prompt. Embeddings
use `batchEmbedContents`.

## NVIDIA NIM

```bash
NVIDIA_API_KEY=nvapi-...
VTR_REASONING__PROVIDER=nvidia
VTR_REASONING__MODEL=meta/llama-3.3-70b-instruct
```

NVIDIA is an OpenAI-compatible provider with its own base URL and model catalog.
Use the model IDs shown in the NVIDIA API catalog.

## DeepSeek

```bash
DEEPSEEK_API_KEY=sk-...
VTR_REASONING__PROVIDER=deepseek
VTR_REASONING__MODEL=deepseek-flash
```

DeepSeek uses the OpenAI-compatible chat endpoint. It does not expose embeddings
in this app, and its structured output path uses JSON mode plus a schema hint
rather than strict JSON schema. Choose another provider for the embedding slot.

## LM Studio, llama.cpp, and vLLM

Start the server's OpenAI-compatible endpoint, then select the provider:

```bash
# LM Studio, default port 1234
VTR_REASONING__PROVIDER=lmstudio
VTR_REASONING__MODEL=local-model

# llama.cpp server, default port 8080
VTR_VISION__PROVIDER=llamacpp
VTR_VISION__MODEL=local-model

# vLLM, default port 8000
VTR_EMBEDDING__PROVIDER=vllm
VTR_EMBEDDING__MODEL=local-model
```

All three use the OpenAI-compatible adapter. If the configured model is
`local-model`, the adapter asks `/models` for the first served model. Vision and
JSON-schema support depend on the loaded model and server build; the UI's
provider test reports connection and model errors without hiding them.

## Custom OpenAI-compatible endpoint

Set a base URL and a model, then optionally add a key:

```bash
VTR_REASONING__PROVIDER=custom
VTR_REASONING__MODEL=my-model
VTR_CUSTOM_BASE_URL=https://llm.example/v1
VTR_CUSTOM_API_KEY=...
```

The same base URL can be saved under `provider_base_urls` in the user config.
The URL must be reachable under the current offline setting. A custom provider
is not automatically trusted: the offline guard still applies, and images are
sent only when the selected model is used for the vision slot.

## Speech-to-text

The only production STT adapter is local faster-whisper.

```bash
uv sync --extra stt
```

The default profile sizes are `tiny`, `base`, `small`, and `medium`. You can also
use `large-v1`, `large-v2`, `large-v3`, or a local model directory. Models are
cached under `<data_dir>/models/faster-whisper`.

With `offline: true` (the default), faster-whisper is loaded with
`local_files_only=True`; an uncached model fails with a clear message instead of
silently downloading weights. Disable offline mode once to download the model,
then turn it back on. Transcription uses word timestamps, voice-activity
filtering, and `condition_on_previous_text=False` to reduce repeated text.

There is no cloud STT adapter yet. A provider chosen for `stt` must be
`faster-whisper`, `auto`, or `fake`; everything else is rejected during slot
resolution.

## API keys

Keys are resolved in this order:

1. Environment variables.
2. The operating system keyring.
3. A fallback file next to the user config file, created with owner-only
   permissions (`keys.json`, mode `0600` where the platform supports it).

Canonical environment names:

| Provider | Environment variable |
| --- | --- |
| OpenAI | `OPENAI_API_KEY` |
| Gemini | `GEMINI_API_KEY` |
| NVIDIA | `NVIDIA_API_KEY` |
| DeepSeek | `DEEPSEEK_API_KEY` |
| LM Studio | `LMSTUDIO_API_KEY` |
| llama.cpp | `LLAMACPP_API_KEY` |
| vLLM | `VLLM_API_KEY` |
| Custom | `VTR_CUSTOM_API_KEY` |

Keys are never written to the config file, job artifacts, the SQLite catalog, or
logs. Provider errors that might echo a request are redacted before they reach
the console or UI. The Settings screen shows only a masked hint when a key is
present. There is no analytics, telemetry, or update check.

## Offline mode and network policy

`offline` defaults to `true`.

- Every HTTP provider client uses the guarded httpx transport. In offline mode,
  requests to non-loopback hosts raise an offline error before any bytes leave
  the machine. Loopback hosts (`127.0.0.1`, `::1`, `localhost`) are allowed, so
  Ollama, LM Studio, llama.cpp, and vLLM work normally.
- To use a cloud provider, explicitly set `VTR_OFFLINE=false`.
- URL ingest accepts only `http://` and `https://` URLs without embedded
  credentials. It resolves DNS and rejects loopback, private, link-local,
  multicast, reserved, and unspecified addresses unless the hostname is listed in
  `allow_private_hosts`. URL ingest also requires offline mode to be off.
- yt-dlp is invoked as an argument list, not through a shell. The resolver is a
  best-effort SSRF control; a downloader is still treated as untrusted.
- There is no telemetry. Provider calls happen only when a pipeline stage or
  provider test needs them.

## Structured output and retries

Prompts and JSON schemas are packaged under `src/video_t_research/prompts/`.
Provider output is parsed defensively: markdown fences are stripped, the first
balanced JSON object is extracted, and trailing commas and curly quotes are
repaired. Parsed data is then validated with Pydantic. Vision requests retry each
Moment (two attempts by default) and fall back to one-frame-at-a-time calls when
a provider cannot send multiple images. A Moment that still fails is left without
a visual description and a warning is recorded; the job does not fail unless the
whole stage has no usable output.

All transcript, on-screen text, and frame content is treated as untrusted data in
prompts. The vision schema constrains the response to descriptions, visible text,
content type, entities, and numbers.

## Adding a provider

1. Implement the relevant protocol in `providers/` (`STTProvider`,
   `VisionProvider`, `LLMProvider`, or `EmbeddingProvider`).
2. Build its HTTP client with `netguard.build_http_client` so offline mode is
   enforced.
3. Add a `ProviderPreset` and wire construction in `providers/registry.py`.
4. Add a contract test with a mock transport; never let tests need a live key.
5. Document any model-specific limits here and in `doctor` hints.

Keep adapters thin: translate the vendor wire format, raise the shared domain
errors, and leave chunking, prompt assembly, and validation to the pipeline.
