from __future__ import annotations

import re
from threading import Lock
from typing import Any

from services.voice_audio_service import (
    VoiceDependencyError,
    play_audio_to_device,
    resolve_output_device,
)


class TextToSpeechService:
    def __init__(
        self,
        model_id: str = "v5_5_ru",
        speaker: str = "baya",
        sample_rate: int = 48000,
        playback_rate_percent: int = 110,
        output_device_key: str = "",
    ) -> None:
        self.model_id = (
            str(model_id).strip() or "v5_5_ru"
        )
        self.speaker = (
            str(speaker).strip() or "baya"
        )
        self.sample_rate = max(
            8000,
            int(sample_rate),
        )
        self.playback_rate_percent = max(
            80,
            min(
                130,
                int(playback_rate_percent),
            ),
        )
        self.output_device_key = str(
            output_device_key
        ).strip()
        self._model: Any = None
        self._lock = Lock()

    def prepare(self) -> None:
        self._get_model()

    def _get_model(self):
        with self._lock:
            if self._model is not None:
                return self._model
            try:
                import torch
            except ImportError as exc:
                raise VoiceDependencyError(
                    "Не установлен PyTorch. "
                    "Дополнительные голосовые зависимости не входят в демо. "
                    "Список компонентов указан в requirements_voice.txt."
                ) from exc

            loaded = torch.hub.load(
                repo_or_dir=(
                    "snakers4/silero-models"
                ),
                model="silero_tts",
                language="ru",
                speaker=self.model_id,
                trust_repo=True,
            )
            model = (
                loaded[0]
                if isinstance(loaded, tuple)
                else loaded
            )
            if hasattr(model, "to"):
                model.to("cpu")
            self._model = model
            return model

    @staticmethod
    def _chunks(
        text: str,
        max_chars: int = 420,
    ) -> list[str]:
        clean = " ".join(str(text).split())
        if not clean:
            return []

        sentences = re.split(
            r"(?<=[.!?…])\s+",
            clean,
        )
        chunks: list[str] = []
        current = ""
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            candidate = (
                f"{current} {sentence}".strip()
            )
            if (
                current
                and len(candidate) > max_chars
            ):
                chunks.append(current)
                current = sentence
            else:
                current = candidate
        if current:
            chunks.append(current)

        result: list[str] = []
        for chunk in chunks:
            while len(chunk) > max_chars:
                split_at = chunk.rfind(
                    " ",
                    0,
                    max_chars,
                )
                if split_at < 80:
                    split_at = max_chars
                result.append(
                    chunk[:split_at].strip()
                )
                chunk = chunk[split_at:].strip()
            if chunk:
                result.append(chunk)
        return result

    def synthesize(self, text: str):
        try:
            import numpy as np
        except ImportError as exc:
            raise VoiceDependencyError(
                "Не установлен numpy. "
                "Дополнительные голосовые зависимости не входят в демо. "
                "Список компонентов указан в requirements_voice.txt."
            ) from exc

        chunks = self._chunks(text)
        if not chunks:
            raise ValueError(
                "Нечего озвучивать."
            )

        model = self._get_model()
        audio_parts = []
        pause = np.zeros(
            int(self.sample_rate * 0.12),
            dtype=np.float32,
        )

        with self._lock:
            for index, chunk in enumerate(chunks):
                audio = model.apply_tts(
                    text=chunk,
                    speaker=self.speaker,
                    sample_rate=self.sample_rate,
                )
                if hasattr(audio, "detach"):
                    audio = (
                        audio.detach()
                        .cpu()
                        .numpy()
                    )
                audio = np.asarray(
                    audio,
                    dtype=np.float32,
                ).reshape(-1)
                if audio.size:
                    audio_parts.append(audio)
                    if index < len(chunks) - 1:
                        audio_parts.append(pause)

        if not audio_parts:
            raise RuntimeError(
                "Silero не создал звук."
            )
        return np.concatenate(audio_parts)

    @staticmethod
    def _resample_for_output(
        audio,
        source_rate: int,
        effective_rate: int,
        output_rate: int,
    ):
        del source_rate
        try:
            import numpy as np
        except ImportError as exc:
            raise VoiceDependencyError(
                "Не установлен numpy. "
                "Дополнительные голосовые зависимости не входят в демо. "
                "Список компонентов указан в requirements_voice.txt."
            ) from exc

        source = np.asarray(
            audio,
            dtype=np.float32,
        ).reshape(-1)
        if source.size < 2:
            return source

        target_length = max(
            1,
            int(
                round(
                    source.size
                    * float(output_rate)
                    / float(effective_rate)
                )
            ),
        )
        if target_length == source.size:
            return source

        source_positions = np.linspace(
            0.0,
            1.0,
            num=source.size,
            endpoint=True,
            dtype=np.float64,
        )
        target_positions = np.linspace(
            0.0,
            1.0,
            num=target_length,
            endpoint=True,
            dtype=np.float64,
        )
        return np.interp(
            target_positions,
            source_positions,
            source,
        ).astype(np.float32)

    def speak(self, text: str) -> None:
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise VoiceDependencyError(
                "Не установлен sounddevice. "
                "Дополнительные голосовые зависимости не входят в демо. "
                "Список компонентов указан в requirements_voice.txt."
            ) from exc

        audio = self.synthesize(text)
        effective_rate = max(
            8000,
            int(
                self.sample_rate
                * self.playback_rate_percent
                / 100
            ),
        )
        (
            output_index,
            output_rate_value,
            _output_label,
        ) = resolve_output_device(
            self.output_device_key
        )
        output_rate = max(
            8000,
            int(round(output_rate_value)),
        )
        playback_audio = self._resample_for_output(
            audio,
            self.sample_rate,
            effective_rate,
            output_rate,
        )

        del output_index
        play_audio_to_device(
            playback_audio,
            output_rate,
            self.output_device_key,
        )

    def stop(self) -> None:
        try:
            import sounddevice as sd
        except ImportError:
            return
        sd.stop()
