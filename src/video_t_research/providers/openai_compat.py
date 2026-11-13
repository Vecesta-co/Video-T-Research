# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""OpenAI-compatible adapter (OpenAI, NVIDIA, DeepSeek, LM Studio, llama.cpp, vLLM).

The adapter talks the Chat Completions wire format directly so it works with
any compatible server. Capabilities that differ between servers (JSON schema,
multi-image, embeddings) are declared by the preset and can be overridden.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator, Sequence
from typing import Any

import httpx

from video_t_research.errors import ConfigurationError, ProviderError, ProviderUnavailable
from video_t_research.logging import redact_text
from video_t_research.models import Message
from video_t_research.netguard import build_http_client, response_json
from video_t_research.providers.base import ImageInput
from video_t_research.providers.json_utils import parse_json_object
from video_t_research.providers.presets import ProviderPreset, preset_for
from video_t_research.settings import AppSettings


class OpenAICompatProvider:
    """Chat, vision, and embedding client for OpenAI-compatible servers."""

    def __init__(
        self,
        settings: AppSettings,
        model: str,
        *,
        provider: str = "openai",
        api_key: str | None = None,
        base_url: str | None = None,
        preset: ProviderPreset | None = None,
        timeout: float = 300.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.name = provider
        self.model = model
        self.preset = preset or preset_for(provider)
        self.base_url = (base_url or self.preset.base_url or "").rstrip("/")
        if not self.base_url:
            raise ConfigurationError(
                f"No base URL configured for provider {provider!r}.",
                hint="Set provider_base_urls in Settings, for example http://127.0.0.1:8000/v1.",
            )
        self.api_key = api_key
        headers: dict[str, str] = {}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self._client = build_http_client(
            settings, timeout=timeout, transport=transport, headers=headers
        )
        self._resolved_model: str | None = None

    @property
    def supports_multi_image(self) -> bool:
        """Whether the preset supports several image parts in one request."""
        return self.preset.supports_multi_image

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def _effective_model(self) -> str:
        if self.model and self.model not in {"auto", "local-model"}:
            return self.model
        if self._resolved_model:
            return self._resolved_model
        try:
            response = self._client.get(self._url("/models"), timeout=5.0)
            if response.status_code < 400:
                payload = response_json(response)
                data = payload.get("data")
                if isinstance(data, list):
                    for entry in data:
                        if isinstance(entry, dict) and isinstance(entry.get("id"), str):
                            self._resolved_model = entry["id"]
                            return self._resolved_model
        except (httpx.HTTPError, ProviderError, ConfigurationError):
            pass
        return self.model

    def _raise_for_status(self, response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        detail = redact_text(response.text[:500].strip())
        if response.status_code in {401, 403}:
            raise ProviderUnavailable(
                f"{self.preset.label} rejected the API key (HTTP {response.status_code}).",
                hint="Open Settings and add a valid key for this provider.",
            )
        if response.status_code == 404:
            raise ProviderUnavailable(
                f"{self.preset.label} model or endpoint not found: {self.model}.",
                hint="Check the model name in Settings or pull the model in your local server.",
            )
        raise ProviderError(
            f"{self.preset.label} returned HTTP {response.status_code}: "
            f"{detail or response.reason_phrase}"
        )

    def complete(
        self,
        messages: Sequence[Message],
        json_schema: dict[str, Any] | None = None,
        stream: bool = False,
    ) -> str | Iterator[str]:
        """Generate a completion, using structured output when requested."""
        payload: dict[str, Any] = {
            "model": self._effective_model(),
            "messages": [dict(message) for message in messages],
            "stream": stream,
            "temperature": 0.2,
        }

        prepared = list(messages)
        if json_schema is not None:
            if self.preset.supports_json_schema:
                payload["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "result",
                        "schema": json_schema,
                        "strict": False,
                    },
                }
            else:
                payload["response_format"] = {"type": "json_object"}
                prepared = _with_schema_hint(messages, json_schema)
                payload["messages"] = [dict(message) for message in prepared]

        if stream:
            return self._stream_chat(payload)
        try:
            response = self._client.post(self._url("/chat/completions"), json=payload)
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(
                f"Could not reach {self.preset.label} at {self.base_url}.",
                hint="Check the base URL, the local server, and your connection.",
            ) from exc
        self._raise_for_status(response)
        data = response_json(response)
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ProviderError(f"{self.preset.label} returned no choices.")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, list):
            content = "".join(
                str(part.get("text", "")) for part in content if isinstance(part, dict)
            )
        if not isinstance(content, str):
            raise ProviderError(f"{self.preset.label} returned no text content.")
        return content

    def _stream_chat(self, payload: dict[str, Any]) -> Iterator[str]:
        try:
            with self._client.stream(
                "POST", self._url("/chat/completions"), json=payload
            ) as response:
                if response.status_code >= 400:
                    response.read()
                    self._raise_for_status(response)
                for line in response.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    data_text = line[5:].strip()
                    if not data_text or data_text == "[DONE]":
                        if data_text == "[DONE]":
                            break
                        continue
                    try:
                        data = json.loads(data_text)
                    except json.JSONDecodeError:
                        continue
                    choices = data.get("choices")
                    if not isinstance(choices, list) or not choices:
                        continue
                    delta = choices[0].get("delta") if isinstance(choices[0], dict) else None
                    content = delta.get("content") if isinstance(delta, dict) else None
                    if isinstance(content, str) and content:
                        yield content
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"{self.preset.label} stream failed: {exc}") from exc

    def describe(
        self,
        images: Sequence[ImageInput],
        prompt: str,
        json_schema: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Send frames to a vision-capable chat model and parse its JSON."""
        if not images:
            raise ProviderError("Vision request contained no images.")
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for image in images:
            encoded = base64.b64encode(image.data).decode("ascii")
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{image.mime_type};base64,{encoded}"},
                }
            )
        messages = [{"role": "user", "content": content}]
        payload: dict[str, Any] = {
            "model": self._effective_model(),
            "messages": messages,
            "stream": False,
            "temperature": 0.1,
        }
        if json_schema is not None:
            if self.preset.supports_json_schema:
                payload["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "moment",
                        "schema": json_schema,
                        "strict": False,
                    },
                }
            else:
                payload["response_format"] = {"type": "json_object"}
                content[0]["text"] = (
                    f"{prompt}\n\nReturn only a JSON object matching this schema:\n"
                    f"{json.dumps(json_schema, ensure_ascii=False)}"
                )
        try:
            response = self._client.post(self._url("/chat/completions"), json=payload)
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(
                f"Could not reach {self.preset.label} at {self.base_url}."
            ) from exc
        self._raise_for_status(response)
        data = response_json(response)
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ProviderError(f"{self.preset.label} returned no vision choices.")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        raw = message.get("content") if isinstance(message, dict) else None
        if isinstance(raw, list):
            raw = "".join(str(part.get("text", "")) for part in raw if isinstance(part, dict))
        if not isinstance(raw, str):
            raise ProviderError(f"{self.preset.label} returned no vision text.")
        return parse_json_object(raw)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed texts with the configured embedding model."""
        if not texts:
            return []
        if not self.preset.supports_embeddings:
            raise ConfigurationError(
                f"{self.preset.label} does not expose an embeddings API in this configuration.",
                hint="Choose a different embedding provider in Settings.",
            )
        output: list[list[float]] = []
        for start in range(0, len(texts), 64):
            batch = list(texts[start : start + 64])
            response = self._client.post(
                self._url("/embeddings"),
                json={"model": self._effective_model(), "input": batch},
            )
            self._raise_for_status(response)
            data = response_json(response)
            rows = data.get("data")
            if not isinstance(rows, list):
                raise ProviderError(f"{self.preset.label} returned no embedding data.")
            ordered = sorted(
                (row for row in rows if isinstance(row, dict) and "embedding" in row),
                key=lambda row: int(row.get("index", 0)),
            )
            if len(ordered) != len(batch):
                raise ProviderError(f"{self.preset.label} returned the wrong number of embeddings.")
            for row in ordered:
                vector = row["embedding"]
                if not isinstance(vector, list) or not vector:
                    raise ProviderError(f"{self.preset.label} returned an empty embedding.")
                output.append([float(value) for value in vector])
        return output

    def close(self) -> None:
        """Close the underlying HTTP connection pool."""
        self._client.close()


def _with_schema_hint(messages: Sequence[Message], schema: dict[str, Any]) -> list[Message]:
    hint = (
        "Return only a JSON object matching this JSON schema. Do not wrap it in "
        f"markdown.\n{json.dumps(schema, ensure_ascii=False)}"
    )
    return [
        {"role": "system", "content": hint},
        *messages,
    ]
