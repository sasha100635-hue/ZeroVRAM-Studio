from __future__ import annotations

from pathlib import Path
from threading import Lock
from typing import Any

from app.paths import VOICE_MODELS_DIR
from services.voice_audio_service import (
    VoiceDependencyError,
)


class SpeechToTextService:
    def __init__(
        self,
        model_name: str = "base",
        device: str = "cpu",
        compute_type: str = "int8",
    ) -> None:
        self.model_name = (
            str(model_name).strip() or "base"
        )
        self.device = (
            "cuda"
            if str(device).casefold() == "cuda"
            else "cpu"
        )
        self.compute_type = (
            str(compute_type).strip() or "int8"
        )
        self._model: Any = None
        self._lock = Lock()

    def prepare(self) -> None:
        self._get_model()

    def _get_model(self):
        with self._lock:
            if self._model is not None:
                return self._model
            try:
                from faster_whisper import (
                    WhisperModel,
                )
            except ImportError as exc:
                raise VoiceDependencyError(
                    "Не установлен faster-whisper. "
                    "Дополнительные голосовые зависимости не входят в демо. "
                    "Список компонентов указан в requirements_voice.txt."
                ) from exc

            VOICE_MODELS_DIR.mkdir(
                parents=True,
                exist_ok=True,
            )
            self._model = WhisperModel(
                self.model_name,
                device=self.device,
                compute_type=self.compute_type,
                download_root=str(
                    VOICE_MODELS_DIR
                ),
            )
            return self._model

    def transcribe(
        self,
        audio_path: Path,
    ) -> str:
        if not audio_path.is_file():
            raise FileNotFoundError(
                f"Не найдена запись: {audio_path}"
            )

        model = self._get_model()
        segments, _info = model.transcribe(
            str(audio_path),
            language="ru",
            beam_size=3,
            vad_filter=True,
            vad_parameters={
                "min_silence_duration_ms": 350,
            },
            condition_on_previous_text=False,
        )
        text = " ".join(
            str(segment.text).strip()
            for segment in segments
            if str(segment.text).strip()
        )
        clean = " ".join(text.split())
        if not clean:
            raise RuntimeError(
                "Речь не распознана. "
                "Говори ближе к микрофону."
            )
        return clean
