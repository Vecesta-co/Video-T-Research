# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Native Google Gemini adapter using the REST generateContent API.

The key is sent in the ``x-goog-api-key`` header, never in a URL, so it cannot
leak through request logs. Responses use ``responseJsonSchema`` when the model
supports structured output and fall back to a schema hint in the prompt.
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
from video_t_research.settings import AppSettings


class GeminiProvider:
    """Gemini client implementing LLM, vision, and embedding protocols."""

    name = "gemini"

    def __init__(
        self,
        settings: AppSettings,
        model: str,
        *,
        api_key: str | None,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        timeout: float = 300.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise ConfigurationError(
                "Gemini requires an API key.",
                hint="Add a Gemini key in Settings or set GEMINI_API_KEY.",
            )
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._client = build_http_client(
            settings,
            timeout=timeout,
            transport=transport,
            headers={"x-goog-api-key": api_key},
        )

    @property
    def supports_multi_image(self) -> bool:
        """Gemini models accept multiple inline images per request."""
        return True

    def _url(self, method: str) -> str:
        return f"{self.base_url}/models/{self.model}:{method}"

    def _raise_for_status(self, response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        detail = redact_text(response.text[:500].strip())
        if response.status_code in {401, 403}:
            raise ProviderUnavailable(
                "Gemini rejected the API key.",
                hint="Add a valid Gemini key in Settings or set GEMINI_API_KEY.",
            )
        if response.status_code == 404:
            raise ProviderUnavailable(
                f"Gemini model not found: {self.model}.",
                hint=(
                    "Check the model name in Settings. Current text models include "
                    "gemini-3.8-flash."
                ),
            )
        raise ProviderError(f"Gemini returned HTTP {response.status_code}: {detail}")

    def _contents(
        self, messages: Sequence[Message]
    ) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        system_parts: list[dict[str, Any]] = []
        contents: list[dict[str, Any]] = []
        for message in messages:
            if message["role"] == "system":
                system_parts.append({"text": message["content"]})
                continue
            role = "model" if message["role"] == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": message["content"]}]})
        system = {"parts": system_parts} if system_parts else None
        return contents, system

    def complete(
        self,
        messages: Sequence[Message],
        json_schema: dict[str, Any] | None = None,
        stream: bool = False,
    ) -> str | Iterator[str]:
        """Generate text, optionally streamed as SSE chunks."""
        contents, system = self._contents(messages)
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": 0.2},
        }
        if system is not None:
            payload["systemInstruction"] = system
        if json_schema is not None:
            payload["generationConfig"].update(
                {
                    "responseMimeType": "application/json",
                    "responseJsonSchema": json_schema,
                }
            )
        if stream:
            return self._stream(payload)
        response = self._post_with_schema_fallback("generateContent", payload, json_schema)
        return self._text_from_response(response)

    def _post_with_schema_fallback(
        self,
        method: str,
        payload: dict[str, Any],
        json_schema: dict[str, Any] | None,
    ) -> httpx.Response:
        try:
            response = self._client.post(self._url(method), json=payload)
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(
                f"Could not reach Gemini at {self.base_url}.",
                hint="Check your connection, or switch the slot to Ollama for offline use.",
            ) from exc
        if response.status_code == 400 and "responseJsonSchema" in response.text and json_schema:
            payload = dict(payload)
            config = dict(payload.get("generationConfig", {}))
            config.pop("responseJsonSchema", None)
            config["responseMimeType"] = "application/json"
            payload["generationConfig"] = config
            contents = payload.get("contents")
            if isinstance(contents, list) and contents:
                first = contents[0]
                if isinstance(first, dict):
                    parts = first.get("parts")
                    if isinstance(parts, list) and parts and isinstance(parts[0], dict):
                        parts[0]["text"] = (
                            f"{parts[0].get('text', '')}\n\n"
                            "Return only JSON matching this schema:\n"
                            f"{json_schema}"
                        )
            response = self._client.post(self._url(method), json=payload)
        self._raise_for_status(response)
        return response

    def _text_from_response(self, response: httpx.Response) -> str:
        data = response_json(response)
        text = self._extract_text(data)
        if text is None:
            raise ProviderError("Gemini returned no text content.")
        return text

    @staticmethod
    def _extract_text(data: dict[str, Any]) -> str | None:
        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            return None
        candidate = candidates[0]
        content = candidate.get("content") if isinstance(candidate, dict) else None
        parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(parts, list):
            return None
        chunks = [
            part["text"]
            for part in parts
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        ]
        return "".join(chunks) if chunks else None

    def _stream(self, payload: dict[str, Any]) -> Iterator[str]:
        try:
            with self._client.stream(
                "POST", self._url("streamGenerateContent"), params={"alt": "sse"}, json=payload
            ) as response:
                if response.status_code >= 400:
                    response.read()
                    self._raise_for_status(response)
                for line in response.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if not raw or raw == "[DONE]":
                        continue
                    try:
                        data = json.loads(raw)
                    except ValueError:
                        continue
                    if not isinstance(data, dict):
                        continue
                    text = self._extract_text(data)
                    if text:
                        yield text
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"Gemini stream failed: {exc}") from exc

    def describe(
        self,
        images: Sequence[ImageInput],
        prompt: str,
        json_schema: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Describe frames and return structured JSON."""
        if not images:
            raise ProviderError("Vision request contained no images.")
        parts: list[dict[str, Any]] = [{"text": prompt}]
        for image in images:
            parts.append(
                {
                    "inline_data": {
                        "mime_type": image.mime_type,
                        "data": base64.b64encode(image.data).decode("ascii"),
                    }
                }
            )
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0.1},
        }
        if json_schema is not None:
            payload["generationConfig"].update(
                {
                    "responseMimeType": "application/json",
                    "responseJsonSchema": json_schema,
                }
            )
        response = self._post_with_schema_fallback("generateContent", payload, json_schema)
        return parse_json_object(self._text_from_response(response))

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed texts with Gemini's batch embedding endpoint."""
        if not texts:
            return []
        output: list[list[float]] = []
        for start in range(0, len(texts), 100):
            batch = list(texts[start : start + 100])
            payload = {
                "requests": [
                    {
                        "model": f"models/{self.model}",
                        "content": {"parts": [{"text": text}]},
                    }
                    for text in batch
                ]
            }
            try:
                response = self._client.post(self._url("batchEmbedContents"), json=payload)
            except httpx.HTTPError as exc:
                raise ProviderUnavailable("Could not reach Gemini for embeddings.") from exc
            self._raise_for_status(response)
            data = response_json(response)
            embeddings = data.get("embeddings")
            if not isinstance(embeddings, list) or len(embeddings) != len(batch):
                raise ProviderError("Gemini returned an unexpected embedding payload.")
            for row in embeddings:
                values = row.get("values") if isinstance(row, dict) else None
                if not isinstance(values, list) or not values:
                    raise ProviderError("Gemini returned an empty embedding.")
                output.append([float(value) for value in values])
        return output

    def close(self) -> None:
        """Close the underlying HTTP connection pool."""
        self._client.close()
