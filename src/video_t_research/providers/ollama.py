# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Ollama adapter for chat, vision, and embeddings.

Ollama's native API is used directly: ``/api/chat`` accepts base64 images and a
JSON schema in ``format``; ``/api/embed`` supports batches. All calls go through
the offline guard transport.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import httpx

from video_t_research.errors import OfflineModeError, ProviderError, ProviderUnavailable
from video_t_research.logging import redact_text
from video_t_research.models import Message
from video_t_research.netguard import build_http_client, response_json
from video_t_research.providers.base import ImageInput
from video_t_research.providers.json_utils import parse_json_object
from video_t_research.settings import AppSettings


class OllamaProvider:
    """Ollama client implementing LLM, vision, and embedding protocols."""

    name = "ollama"

    def __init__(
        self,
        settings: AppSettings,
        model: str,
        *,
        base_url: str | None = None,
        timeout: float = 300.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.model = model
        self.base_url = (base_url or "http://127.0.0.1:11434").rstrip("/")
        self._client = build_http_client(settings, timeout=timeout, transport=transport)

    @property
    def supports_multi_image(self) -> bool:
        """Qwen3-VL and current Ollama vision models accept multiple images."""
        return True

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def _handle_error(self, response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        detail = redact_text(response.text[:400].strip())
        if response.status_code == 404:
            raise ProviderUnavailable(
                f"Ollama model or endpoint not found ({self.model}).",
                hint=f"Run: ollama pull {self.model}",
            )
        raise ProviderError(
            f"Ollama returned HTTP {response.status_code}: {detail or response.reason_phrase}"
        )

    def complete(
        self,
        messages: Sequence[Message],
        json_schema: dict[str, Any] | None = None,
        stream: bool = False,
    ) -> str | Iterator[str]:
        """Generate a chat completion, optionally streamed."""
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [dict(message) for message in messages],
            "stream": stream,
            "options": {"temperature": 0.2},
        }
        if json_schema is not None:
            payload["format"] = json_schema
        if stream:
            return self._stream_chat(payload)
        try:
            response = self._client.post(self._url("/api/chat"), json=payload)
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(
                f"Could not reach Ollama at {self.base_url}.",
                hint="Start Ollama with `ollama serve` and run `Video-T-Research doctor`.",
            ) from exc
        self._handle_error(response)
        data = response_json(response)
        message = data.get("message")
        if not isinstance(message, dict):
            raise ProviderError("Ollama returned a response without a message.")
        content = message.get("content")
        if not isinstance(content, str):
            raise ProviderError("Ollama returned a message without text content.")
        return content

    def _stream_chat(self, payload: dict[str, Any]) -> Iterator[str]:
        try:
            with self._client.stream("POST", self._url("/api/chat"), json=payload) as response:
                if response.status_code >= 400:
                    response.read()
                    self._handle_error(response)
                for line in response.iter_lines():
                    if not line.strip():
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    message = data.get("message")
                    if isinstance(message, dict):
                        content = message.get("content")
                        if isinstance(content, str) and content:
                            yield content
                    if data.get("done"):
                        break
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"Ollama stream failed: {exc}") from exc

    def describe(
        self,
        images: Sequence[ImageInput],
        prompt: str,
        json_schema: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Describe frames together, returning structured JSON."""
        if not images:
            raise ProviderError("Vision request contained no images.")
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [base64.b64encode(image.data).decode("ascii") for image in images],
                }
            ],
            "stream": False,
            "options": {"temperature": 0.1},
        }
        if json_schema is not None:
            payload["format"] = json_schema
        try:
            response = self._client.post(self._url("/api/chat"), json=payload)
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"Could not reach Ollama at {self.base_url}.") from exc
        self._handle_error(response)
        data = response_json(response)
        message = data.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise ProviderError("Ollama returned a vision response without text.")
        return parse_json_object(str(message["content"]))

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed texts in one or more batches."""
        if not texts:
            return []
        output: list[list[float]] = []
        for start in range(0, len(texts), 16):
            batch = list(texts[start : start + 16])
            response = self._client.post(
                self._url("/api/embed"),
                json={"model": self.model, "input": batch, "truncate": True},
            )
            if response.status_code == 404:
                return self._legacy_embed(texts)
            self._handle_error(response)
            data = response_json(response)
            embeddings = data.get("embeddings")
            if not isinstance(embeddings, list) or len(embeddings) != len(batch):
                raise ProviderError("Ollama returned an unexpected embedding payload.")
            for vector in embeddings:
                if not isinstance(vector, list) or not vector:
                    raise ProviderError("Ollama returned an empty embedding vector.")
                output.append([float(value) for value in vector])
        return output

    def _legacy_embed(self, texts: Sequence[str]) -> list[list[float]]:
        output: list[list[float]] = []
        for text in texts:
            response = self._client.post(
                self._url("/api/embeddings"),
                json={"model": self.model, "prompt": text},
            )
            self._handle_error(response)
            data = response_json(response)
            vector = data.get("embedding")
            if not isinstance(vector, list) or not vector:
                raise ProviderError("Ollama returned an empty legacy embedding.")
            output.append([float(value) for value in vector])
        return output

    def unload(self) -> None:
        """Ask Ollama to evict this model from memory (used on Lite)."""
        try:
            self._client.post(
                self._url("/api/generate"),
                json={"model": self.model, "keep_alive": 0, "prompt": ""},
                timeout=10.0,
            )
        except httpx.HTTPError:
            return

    def close(self) -> None:
        """Close the underlying HTTP connection pool."""
        self._client.close()


def list_installed_models(
    base_url: str = "http://127.0.0.1:11434",
    timeout: float = 2.0,
    *,
    settings: AppSettings | None = None,
) -> list[str]:
    """Return installed Ollama model names, or an empty list when unreachable.

    When ``settings`` is supplied the request goes through the offline guard, so
    a user-configured remote Ollama host cannot be contacted in offline mode.
    """
    effective = settings or AppSettings()
    try:
        with build_http_client(effective, timeout=timeout) as client:
            response = client.get(f"{base_url.rstrip('/')}/api/tags")
            response.raise_for_status()
    except (httpx.HTTPError, OfflineModeError):
        return []
    payload = response.json()
    models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        return []
    names = []
    for model in models:
        if isinstance(model, dict) and isinstance(model.get("name"), str):
            names.append(model["name"])
    return names


def ollama_unreachable_hint(base_url: str) -> str:
    """Return a human-readable hint for a missing Ollama runtime."""
    return (
        f"Could not reach Ollama at {base_url}. Install Ollama from https://ollama.com/download, "
        "run `ollama serve`, then `ollama pull qwen3-vl:4b`."
    )


def ensure_audio_path(audio_path: Path) -> Path:
    """Validate an audio path before sending it to a provider."""
    resolved = Path(audio_path)
    if not resolved.is_file():
        raise ProviderError(f"Audio file not found: {resolved}")
    return resolved
