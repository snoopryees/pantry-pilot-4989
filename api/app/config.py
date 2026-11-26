from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Anchored to this file so the database is found whichever directory the server starts from.
DEFAULT_DATABASE_PATH = Path(__file__).resolve().parents[1] / "pantry.db"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    gemini_api_key: str = ""
    gemini_model: str = "gemma-4-26b-a4b-it"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"
    llm_local_only: bool = False
    # Looks at a haul photo the grocery detector found nothing in (services/haul_vision.py).
    # Gemini models that read images and draw boxes, tried in order (a busy model answers 503);
    # uses GEMINI_API_KEY.
    haul_vision_models: str = "gemini-flash-lite-latest,gemini-3.5-flash-lite,gemini-flash-latest"

    # https://<project-ref>.supabase.co. Without it every request that needs a user gets a 503.
    supabase_url: str = ""

    allowed_origins: str = "http://localhost:5173,https://localhost:5173"
    off_user_agent: str = "PantryPilot/0.1 (BCIT COMP 4989 student project)"
    # The receipt reader's weights folder. Empty = the first of receipt_reader.MODEL_DIRS installed.
    receipt_model_dir: str = ""
    # The receipt reader Space (ml/receipt_reader/space): with a URL, receipts are read there
    # instead of here, which is how a deployed API without torch reads them. The token is the
    # Space's READER_TOKEN secret.
    receipt_reader_url: str = ""
    receipt_reader_token: str = ""
    database_url: str = f"sqlite:///{DEFAULT_DATABASE_PATH.as_posix()}"

    # Web Push (VAPID). The public key goes to browsers; the private key signs each push and
    # lives only in api/.env. Without them, push is off: /me/push/key is a 503 and the daily
    # job (python -m app.notify) sends nothing.
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    # Push services contact this if a sender misbehaves. Apple rejects localhost addresses.
    vapid_subject: str = "mailto:pantrypilot@example.com"
    # Whose "today" decides what's past its best-before date in the daily job.
    notify_timezone: str = "America/Vancouver"

    # Roboflow: with a key, each shared haul photo also goes straight to this project with its
    # boxes (app/services/roboflow.py). Without one, photos only go to the training_photos table.
    roboflow_api_key: str = ""
    roboflow_project: str = "pantry-pilot-groceries"

    @property
    def push_enabled(self) -> bool:
        return bool(self.vapid_public_key and self.vapid_private_key)

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
