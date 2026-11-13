# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Wire-level tests for the three real HTTP provider adapters.

Every request goes to an httpx MockTransport, so the suite never reaches a
network. The tests cover success paths, streaming, schema fallbacks, malformed
payloads, and the error messages a user actually sees.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from video_t_research.errors import ConfigurationError, ProviderError, ProviderUnavailable
from video_t_research.providers.base import ImageInput
from video_t_research.providers.gemini import GeminiProvider
from video_t_research.providers.ollama import OllamaProvider, list_installed_models
from video_t_research.providers.openai_compat import OpenAICompatProvider
from video_t_research.providers.presets import ProviderPreset
from video_t_research.settings import AppSettings

SETTINGS = AppSettings(offline=False)
MESSAGES = [{"role": "user", "content": "Hello"}]
IMAGE = ImageInput(data=b"jpeg-bytes", mime_type="image/jpeg")
SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}}


def transport(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


def json_response(payload: object, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=payload)


# ---------------------------------------------------------------------------
# OpenAI-compatible
# ---------------------------------------------------------------------------


def _openai(
    handler: Callable[[httpx.Request], httpx.Response], **kwargs: object
) -> OpenAICompatProvider:
    return OpenAICompatProvider(
        SETTINGS,
        "test-model",
        base_url="https://api.test/v1",
        transport=transport(handler),
        **kwargs,
    )


def test_openai_requires_base_url() -> None:
    with pytest.raises(ConfigurationError, match="No base URL"):
        OpenAICompatProvider(SETTINGS, "m", provider="custom", base_url="")


def test_openai_complete_success_and_schema() -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return json_response({"choices": [{"message": {"content": "answer"}}]})

    provider = _openai(handler, api_key="secret-key")
    assert provider.complete(MESSAGES) == "answer"
    assert provider.complete(MESSAGES, json_schema=SCHEMA) == "answer"
    assert seen[1]["response_format"]["type"] == "json_schema"
    assert provider.supports_multi_image is True
    provider.close()


def test_openai_complete_without_schema_support_adds_hint() -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return json_response({"choices": [{"message": {"content": "ok"}}]})

    preset = ProviderPreset(
        name="custom",
        label="Custom",
        kind="local",
        base_url="http://127.0.0.1:1/v1",
        docs_url="",
        supports_json_schema=False,
    )
    provider = OpenAICompatProvider(
        AppSettings(offline=True),
        "m",
        preset=preset,
        transport=transport(handler),
    )
    assert provider.complete(MESSAGES, json_schema=SCHEMA) == "ok"
    assert seen[0]["response_format"] == {"type": "json_object"}
    assert "JSON schema" in seen[0]["messages"][0]["content"]


def test_openai_stream_skips_bad_lines() -> None:
    body = (
        "data: not-json\n\n"
        'data: {"choices": []}\n\n'
        'data: {"choices": [{"delta": {"content": "Hello"}}]}\n\n'
        'data: {"choices": [{"delta": {"content": " world"}}]}\n\n'
        "data: [DONE]\n\n"
    )

    provider = _openai(lambda _request: httpx.Response(200, text=body))
    assert "".join(provider.complete(MESSAGES, stream=True)) == "Hello world"


def test_openai_stream_error_status() -> None:
    provider = _openai(lambda _request: httpx.Response(500, text="broken"))
    with pytest.raises(ProviderError, match="HTTP 500"):
        list(provider.complete(MESSAGES, stream=True))


@pytest.mark.parametrize(
    ("status", "error"),
    [(401, ProviderUnavailable), (404, ProviderUnavailable), (500, ProviderError)],
)
def test_openai_status_errors(status: int, error: type[Exception]) -> None:
    provider = _openai(lambda _request: httpx.Response(status, text="detail"))
    with pytest.raises(error):
        provider.complete(MESSAGES)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"choices": []},
        {"choices": [{"message": {"content": None}}]},
    ],
)
def test_openai_malformed_completion(payload: object) -> None:
    provider = _openai(lambda _request: json_response(payload))
    with pytest.raises(ProviderError):
        provider.complete(MESSAGES)


def test_openai_content_parts_are_joined() -> None:
    provider = _openai(
        lambda _request: json_response(
            {"choices": [{"message": {"content": [{"text": "a"}, {"text": "b"}]}}]}
        )
    )
    assert provider.complete(MESSAGES) == "ab"


def test_openai_describe_and_schema() -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return json_response({"choices": [{"message": {"content": '{"description": "chart"}'}}]})

    provider = _openai(handler)
    assert provider.describe([IMAGE], "Describe") == {"description": "chart"}
    assert provider.describe([IMAGE], "Describe", json_schema=SCHEMA) == {"description": "chart"}
    assert seen[0]["messages"][0]["content"][1]["image_url"]["url"].startswith(
        "data:image/jpeg;base64,"
    )
    assert seen[1]["response_format"]["type"] == "json_schema"
    with pytest.raises(ProviderError, match="no images"):
        provider.describe([], "Describe")


def test_openai_describe_malformed() -> None:
    provider = _openai(lambda _request: json_response({"choices": []}))
    with pytest.raises(ProviderError, match="no vision choices"):
        provider.describe([IMAGE], "Describe")


def test_openai_embed_success_and_validation() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        return json_response(
            {
                "data": [
                    {"index": index, "embedding": [float(index), 1.0]}
                    for index in range(len(payload["input"]))
                ]
            }
        )

    provider = _openai(handler)
    assert provider.embed([]) == []
    assert provider.embed(["a", "b"]) == [[0.0, 1.0], [1.0, 1.0]]


def test_openai_embed_rejects_bad_payloads() -> None:
    provider = _openai(lambda _request: json_response({"data": []}))
    with pytest.raises(ProviderError, match="wrong number"):
        provider.embed(["a"])

    provider = _openai(lambda _request: json_response({"data": [{"index": 0}]}))
    with pytest.raises(ProviderError, match="wrong number"):
        provider.embed(["a"])

    provider = _openai(lambda _request: json_response({"data": [{"index": 0, "embedding": []}]}))
    with pytest.raises(ProviderError, match="empty embedding"):
        provider.embed(["a"])

    provider = _openai(lambda _request: json_response({"data": "bad"}))
    with pytest.raises(ProviderError, match="no embedding data"):
        provider.embed(["a"])


def test_openai_embed_unsupported() -> None:
    preset = ProviderPreset(
        name="custom",
        label="Custom",
        kind="local",
        base_url="http://127.0.0.1:1/v1",
        docs_url="",
        supports_embeddings=False,
    )
    provider = OpenAICompatProvider(
        AppSettings(offline=True),
        "m",
        preset=preset,
        transport=transport(lambda _r: httpx.Response(200)),
    )
    with pytest.raises(ConfigurationError, match="does not expose"):
        provider.embed(["a"])


def test_openai_auto_model_is_discovered() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return json_response({"data": [{"id": "discovered-model"}]})
        return json_response({"choices": [{"message": {"content": "ok"}}]})

    provider = OpenAICompatProvider(
        SETTINGS, "auto", base_url="https://api.test/v1", transport=transport(handler)
    )
    assert provider.complete(MESSAGES) == "ok"
    assert provider._resolved_model == "discovered-model"


def test_openai_connection_failure_is_readable() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    provider = _openai(handler)
    with pytest.raises(ProviderUnavailable, match="Could not reach"):
        provider.complete(MESSAGES)


# ---------------------------------------------------------------------------
# Gemini
# ---------------------------------------------------------------------------


def _gemini(handler: Callable[[httpx.Request], httpx.Response]) -> GeminiProvider:
    return GeminiProvider(
        SETTINGS,
        "gemini-test",
        api_key="gemini-key",
        base_url="https://gemini.test/v1beta",
        transport=transport(handler),
    )


def test_gemini_requires_key() -> None:
    with pytest.raises(ConfigurationError, match="requires an API key"):
        GeminiProvider(SETTINGS, "m", api_key=None)


def _gemini_text(text: str) -> dict[str, object]:
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


def test_gemini_complete_system_schema_and_stream() -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        if "streamGenerateContent" in str(request.url):
            body = (
                "data: not-json\n\n"
                'data: {"candidates": []}\n\n'
                f"data: {json.dumps(_gemini_text('Hel'))}\n\n"
                f"data: {json.dumps(_gemini_text('lo'))}\n\n"
            )
            return httpx.Response(200, text=body)
        return json_response(_gemini_text("answer"))

    provider = _gemini(handler)
    messages = [
        {"role": "system", "content": "Be brief"},
        {"role": "assistant", "content": "Earlier"},
        {"role": "user", "content": "Now"},
    ]
    assert provider.complete(messages, json_schema=SCHEMA) == "answer"
    assert seen[0]["systemInstruction"]["parts"][0]["text"] == "Be brief"
    assert seen[0]["contents"][0]["role"] == "model"
    assert provider.complete(messages, stream=True)
    assert "".join(provider.complete(messages, stream=True)) == "Hello"
    assert provider.supports_multi_image is True


def test_gemini_schema_fallback_retries_without_schema() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(400, text="unknown responseJsonSchema")
        return json_response(_gemini_text("fallback"))

    provider = _gemini(handler)
    assert provider.complete(MESSAGES, json_schema=SCHEMA) == "fallback"
    assert calls == 2


def test_gemini_status_errors() -> None:
    for status, error in [
        (401, ProviderUnavailable),
        (404, ProviderUnavailable),
        (500, ProviderError),
    ]:
        provider = _gemini(lambda _request, status=status: httpx.Response(status, text="detail"))
        with pytest.raises(error):
            provider.complete(MESSAGES)


def test_gemini_malformed_text() -> None:
    for payload in ({}, {"candidates": []}, {"candidates": [{"content": {"parts": []}}]}):
        provider = _gemini(lambda _request, payload=payload: json_response(payload))
        with pytest.raises(ProviderError, match="no text"):
            provider.complete(MESSAGES)


def test_gemini_describe_and_embed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "batchEmbedContents" in str(request.url):
            payload = json.loads(request.content)
            return json_response(
                {"embeddings": [{"values": [1.0, 2.0]} for _ in payload["requests"]]}
            )
        return json_response(_gemini_text('{"description": "slide"}'))

    provider = _gemini(handler)
    assert provider.describe([IMAGE], "Describe", json_schema=SCHEMA) == {"description": "slide"}
    assert provider.embed([]) == []
    assert provider.embed(["a", "b"]) == [[1.0, 2.0], [1.0, 2.0]]
    with pytest.raises(ProviderError, match="no images"):
        provider.describe([], "Describe")


def test_gemini_embed_validation() -> None:
    provider = _gemini(lambda _request: json_response({"embeddings": []}))
    with pytest.raises(ProviderError, match="unexpected embedding"):
        provider.embed(["a"])

    provider = _gemini(lambda _request: json_response({"embeddings": [{"values": []}]}))
    with pytest.raises(ProviderError, match="empty embedding"):
        provider.embed(["a"])


def test_gemini_connection_failure() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    with pytest.raises(ProviderUnavailable, match="Could not reach Gemini"):
        _gemini(handler).complete(MESSAGES)


# ---------------------------------------------------------------------------
# Ollama
# ---------------------------------------------------------------------------


def _ollama(handler: Callable[[httpx.Request], httpx.Response]) -> OllamaProvider:
    return OllamaProvider(
        AppSettings(offline=True),
        "test-model",
        base_url="http://127.0.0.1:11434",
        transport=transport(handler),
    )


def test_ollama_complete_stream_and_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        if payload["stream"]:
            body = (
                '{"message": {"content": "Hi"}, "done": false}\n'
                "not json\n"
                '{"message": {"content": " there"}, "done": false}\n'
                '{"done": true}\n'
            )
            return httpx.Response(200, text=body)
        return json_response({"message": {"content": "answer"}})

    provider = _ollama(handler)
    assert provider.complete(MESSAGES) == "answer"
    assert "".join(provider.complete(MESSAGES, stream=True)) == "Hi there"
    assert provider.supports_multi_image is True

    provider = _ollama(lambda _request: httpx.Response(404, text="missing"))
    with pytest.raises(ProviderUnavailable, match="not found"):
        provider.complete(MESSAGES)
    provider = _ollama(lambda _request: httpx.Response(500, text="bad"))
    with pytest.raises(ProviderError, match="HTTP 500"):
        provider.complete(MESSAGES)


@pytest.mark.parametrize(
    "payload",
    [{}, {"message": {}}, {"message": {"content": 3}}],
)
def test_ollama_malformed_completion(payload: object) -> None:
    provider = _ollama(lambda _request: json_response(payload))
    with pytest.raises(ProviderError):
        provider.complete(MESSAGES)


def test_ollama_describe() -> None:
    provider = _ollama(
        lambda _request: json_response(
            {"message": {"content": '{"description": "chart", "entities": []}'}}
        )
    )
    assert provider.describe([IMAGE], "Describe", json_schema=SCHEMA) == {
        "description": "chart",
        "entities": [],
    }
    with pytest.raises(ProviderError, match="no images"):
        provider.describe([], "Describe")
    provider = _ollama(lambda _request: json_response({"message": {}}))
    with pytest.raises(ProviderError, match="without text"):
        provider.describe([IMAGE], "Describe")


def test_ollama_embed_and_legacy_fallback() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/api/embed"):
            payload = json.loads(request.content)
            return json_response({"embeddings": [[1.0, 2.0] for _ in payload["input"]]})
        return json_response({"embedding": [3.0, 4.0]})

    provider = _ollama(handler)
    assert provider.embed([]) == []
    assert provider.embed(["a", "b"]) == [[1.0, 2.0], [1.0, 2.0]]
    assert provider._legacy_embed(["a"]) == [[3.0, 4.0]]


def test_ollama_legacy_fallback_on_404() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/api/embed"):
            return httpx.Response(404, text="missing")
        return json_response({"embedding": [1.0]})

    assert _ollama(handler).embed(["a"]) == [[1.0]]


def test_ollama_embed_validation() -> None:
    provider = _ollama(lambda _request: json_response({"embeddings": []}))
    with pytest.raises(ProviderError, match="unexpected embedding"):
        provider.embed(["a"])
    provider = _ollama(lambda _request: json_response({"embeddings": [[]]}))
    with pytest.raises(ProviderError, match="empty embedding"):
        provider.embed(["a"])


def test_ollama_connection_failure_and_unload() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    provider = _ollama(handler)
    with pytest.raises(ProviderUnavailable, match="Could not reach Ollama"):
        provider.complete(MESSAGES)
    with pytest.raises(ProviderUnavailable, match="stream failed"):
        list(provider.complete(MESSAGES, stream=True))
    provider.unload()
    provider.close()


def test_ollama_list_models_is_guarded() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return json_response({"models": [{"name": "qwen3:4b"}, {"bad": True}]})

    original = httpx.HTTPTransport

    class Patched(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            return handler(request)

        def close(self) -> None:
            return None

    import video_t_research.providers.ollama as ollama_module

    original_builder = ollama_module.build_http_client

    def builder(settings: AppSettings, **kwargs: object) -> httpx.Client:
        return original_builder(settings, transport=Patched(), **kwargs)

    try:
        ollama_module.build_http_client = builder  # type: ignore[assignment]
        assert list_installed_models("http://127.0.0.1:11434") == ["qwen3:4b"]
        assert list_installed_models("https://remote.example") == []
    finally:
        ollama_module.build_http_client = original_builder  # type: ignore[assignment]
        assert original is httpx.HTTPTransport
