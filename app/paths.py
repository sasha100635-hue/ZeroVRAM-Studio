from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
ASSETS_DIR = ROOT_DIR / "assets"
CONFIG_DIR = ROOT_DIR / "config"
DATA_DIR = ROOT_DIR / "data"
LOGS_DIR = ROOT_DIR / "logs"
BACKUPS_DIR = ROOT_DIR / "backups"

SETTINGS_FILE = CONFIG_DIR / "app_settings.json"
BACKGROUND_FILE = ASSETS_DIR / "yumiko_background.png"
AVATAR_FILE = ASSETS_DIR / "yumiko_avatar.png"

MEDIA_DIR = DATA_DIR / "media"
MEDIA_WORKFLOWS_DIR = MEDIA_DIR / "workflows"
MEDIA_OUTPUT_DIR = MEDIA_DIR / "outputs"
MEDIA_PROFILES_FILE = MEDIA_DIR / "profiles.json"
MEDIA_REFERENCES_DIR = MEDIA_DIR / "references"
MEDIA_REFERENCES_FILE = MEDIA_DIR / "references.json"


VOICE_DIR = DATA_DIR / "voice"
VOICE_TMP_DIR = VOICE_DIR / "tmp"
VOICE_MODELS_DIR = VOICE_DIR / "models"
