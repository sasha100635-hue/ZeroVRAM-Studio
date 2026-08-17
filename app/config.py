from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from app.model_constants import DEFAULT_MODEL
from app.paths import SETTINGS_FILE

DEFAULT_SETTINGS: dict[str, Any] = {
    "app_name": "Yumiko",
    "ui_language": "en",
    "ollama_url": "http://127.0.0.1:11438",
    "selected_model": DEFAULT_MODEL,
    "system_prompt": "",
    "temperature": 0.75,
    "ollama_num_ctx": 16384,
    "ollama_num_predict": 2048,
    "chat_history_messages": 30,
    "proactive_enabled": True,
    "proactive_use_interval": False,
    "proactive_random_chance_percent": 4,
    "proactive_random_check_seconds": 60,
    "proactive_min_minutes": 8,
    "proactive_max_minutes": 25,
    "proactive_context_messages": 10,
    "proactive_max_tokens": 420,
    "proactive_quiet_hours_enabled": False,
    "proactive_quiet_start": 1,
    "proactive_quiet_end": 9,
    "proactive_notifications": True,
    "proactive_output_mode": "voice",
    "voice_enabled": True,
    "voice_background_enabled": True,
    "voice_models_prepared": False,
    "voice_show_transcript": False,
    "voice_stt_model": "base",
    "voice_stt_device": "cpu",
    "voice_stt_compute_type": "int8",
    "voice_record_sample_rate": 16000,
    "voice_tts_model": "v5_5_ru",
    "voice_tts_speaker": "baya",
    "voice_tts_sample_rate": 48000,
    "voice_output_device_key": "",
    "chat_tts_auto_enabled": False,
    "chat_tts_max_chars": 6000,
    "voice_preset": "anime",
    "voice_playback_rate_percent": 110,
    "voice_reply_max_tokens": 640,
    "voice_history_messages": 12,
    "long_context_autonomy_migration_v1": False,
    "background_opacity": 96,
    "memory_auto_capture": False,
    "memory_context_limit": 8,
    "chat_memory_v1_enabled": True,
    "chat_memory_v1_relevance_threshold": 2.5,
    "chat_memory_v1_character_budget": 4200,
    "chat_memory_v1_fact_limit": 6,
    "chat_memory_v1_diary_limit": 4,
    "chat_memory_v1_recent_important_limit": 3,
    "chat_memory_v1_legacy_limit": 0,
    "chat_memory_v1_legacy_social_readonly": False,
    "documents_rag_enabled": True,
    "documents_context_limit": 4,
    "documents_context_chars": 6000,
    "web_search_enabled": True,
    "web_search_provider": "duckduckgo",
    "brave_api_key": "",
    "web_search_results": 5,
    "web_fetch_pages": 3,
    "web_timeout": 15,
    "web_context_chars": 12000,
    "vision_enabled": True,
    "vision_model": DEFAULT_MODEL,
    "vision_fallback_model": DEFAULT_MODEL,
    "vision_max_images": 4,
    "vision_max_image_mb": 20,
    "brain_enabled": True,
    "brain_context_limit": 6,
    "brain_context_chars": 5000,
    "study_source_count": 5,
    "study_entry_count": 5,
    "study_auto_activate": True,
    "study_context_chars": 26000,
    "study_min_confidence_auto_activate": 55,
    "study_default_stale_days": 180,
    "setup_completed": False,
    "last_release_version": "",
    "crash_recovery_enabled": True,
    "auto_backup_before_restore": True,
    "comfyui_url": "http://127.0.0.1:8188",
    "media_enhance_prompt": True,
    "media_show_prompt_first": True,
    "media_default_variants": 1,
    "media_default_width": 1024,
    "media_default_height": 1024,
    "media_default_steps": 25,
    "media_default_frames": 81,
    "media_default_fps": 16,
    "media_image_profile_id": "",
    "media_video_profile_id": "",
    "media_unload_ollama_before_generation": True,
    "media_vram_release_wait_seconds": 2.0,
    "media_auto_analyze_generated_images": True,
    "media_auto_reaction_max_images": 3,
    "media_auto_reaction_temperature": 0.65,
    "media_auto_release_comfy_before_vision": True,
    "media_auto_vision_wait_seconds": 1.5,
    "media_ollama_urls": [
        "http://127.0.0.1:11434",
        "http://127.0.0.1:11435",
        "http://127.0.0.1:11436",
        "http://127.0.0.1:11437",
        "http://127.0.0.1:11438",
    ],
}


class AppConfig:
    def __init__(self, path: Path = SETTINGS_FILE) -> None:
        self.path = path
        self.data = deepcopy(DEFAULT_SETTINGS)
        self.load()

    def load(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.save()
            return

        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self.data.update(loaded)

            # v1.7.7 draft: one-time upgrade from the old conservative
            # defaults. Explicit non-default user values are preserved.
            if not bool(
                self.data.get(
                    "long_context_autonomy_migration_v1",
                    False,
                )
            ):
                if int(self.data.get("ollama_num_ctx", 8192)) == 8192:
                    self.data["ollama_num_ctx"] = 16384
                if int(
                    self.data.get("ollama_num_predict", 1024)
                ) == 1024:
                    self.data["ollama_num_predict"] = 2048
                if int(
                    self.data.get("chat_history_messages", 18)
                ) == 18:
                    self.data["chat_history_messages"] = 30
                self.data["long_context_autonomy_migration_v1"] = True

            # Model selection is user-controlled and is never overwritten on load.
            self.save()
        except (OSError, json.JSONDecodeError):
            self.data = deepcopy(DEFAULT_SETTINGS)
            self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value
