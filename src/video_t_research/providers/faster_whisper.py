# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""faster-whisper speech-to-text provider.

The model is loaded lazily on the first transcription and can be explicitly
unloaded after the STT stage so Lite profiles never hold speech and vision
models in memory together. Offline mode forbids downloading weights: the model
must already be cached.
"""

from __future__ import annotations

import gc
from pathlib import Path
from typing import Any, ClassVar

from video_t_research.errors import ProviderUnavailable, TranscriptionError
from video_t_research.models import Transcription, TranscriptSegment, WordTiming
from video_t_research.settings import AppSettings


class FasterWhisperProvider:
    """Word-timestamped transcription with faster-whisper."""

    name = "faster-whisper"
    _MODEL_SIZES: ClassVar[set[str]] = {
        "tiny",
        "base",
        "small",
        "medium",
        "large-v1",
        "large-v2",
        "large-v3",
    }

    def __init__(
        self,
        settings: AppSettings,
        model: str = "base",
        *,
        device: str = "auto",
        compute_type: str = "auto",
    ) -> None:
        self.model = model
        self._settings = settings
        self._device = device
        self._compute_type = compute_type
        self._loaded: Any = None
        self._model_dir = settings.data_dir / "models" / "faster-whisper"

    def _load(self) -> Any:
        if self._loaded is not None:
            return self._loaded
        if self.model not in self._MODEL_SIZES and not Path(self.model).exists():
            raise ProviderUnavailable(
                f"Unknown faster-whisper model {self.model!r}.",
                hint="Use tiny, base, small, medium, or a local model directory.",
            )
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise ProviderUnavailable(
                "faster-whisper is not installed.",
                hint="Install the speech extra with: uv sync --extra stt",
            ) from exc

        device = self._device
        compute_type = self._compute_type
        if device == "auto":
            try:
                import ctranslate2

                device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
            except Exception:  # optional CUDA runtime probe
                device = "cpu"
        if compute_type == "auto":
            compute_type = "float16" if device == "cuda" else "int8"

        self._model_dir.mkdir(parents=True, exist_ok=True)
        try:
            self._loaded = WhisperModel(
                self.model,
                device=device,
                compute_type=compute_type,
                download_root=str(self._model_dir),
                local_files_only=self._settings.offline,
            )
        except Exception as exc:
            if self._settings.offline:
                raise ProviderUnavailable(
                    f"Speech model {self.model!r} is not cached and offline mode is on.",
                    hint=(
                        "Run once with offline mode off to download the model, or choose "
                        "an already-cached model in Settings."
                    ),
                ) from exc
            raise ProviderUnavailable(
                f"Could not load faster-whisper model {self.model!r}: {exc}"
            ) from exc
        return self._loaded

    def transcribe(self, audio_path: Path, language: str | None = None) -> Transcription:
        """Transcribe audio with word timestamps and voice-activity filtering."""
        resolved = Path(audio_path)
        if not resolved.is_file():
            raise TranscriptionError(f"Audio file not found: {resolved}")
        model = self._load()
        try:
            segments_iter, info = model.transcribe(
                str(resolved),
                language=language,
                task="transcribe",
                word_timestamps=True,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 400},
                beam_size=5,
                condition_on_previous_text=False,
            )
            segments: list[TranscriptSegment] = []
            for segment in segments_iter:
                words: list[WordTiming] = []
                raw_words = getattr(segment, "words", None) or []
                for word in raw_words:
                    text = str(getattr(word, "word", "")).strip()
                    start = getattr(word, "start", None)
                    end = getattr(word, "end", None)
                    if not text or start is None or end is None:
                        continue
                    words.append(
                        WordTiming(
                            text=text, start=max(0.0, float(start)), end=max(0.0, float(end))
                        )
                    )
                text = str(segment.text).strip()
                if not text:
                    continue
                no_speech = getattr(segment, "no_speech_prob", None)
                segments.append(
                    TranscriptSegment(
                        start=max(0.0, float(segment.start)),
                        end=max(0.0, float(segment.end)),
                        text=text,
                        words=words,
                        no_speech_prob=float(no_speech) if no_speech is not None else None,
                    )
                )
        except Exception as exc:
            raise TranscriptionError(f"Speech recognition failed: {exc}") from exc

        detected = getattr(info, "language", None) or language
        probability = getattr(info, "language_probability", None)
        return Transcription(
            segments=segments,
            language=str(detected) if detected else None,
            language_probability=float(probability) if probability is not None else None,
        )

    def unload(self) -> None:
        """Release loaded weights (used between pipeline stages on Lite)."""
        self._loaded = None
        gc.collect()
