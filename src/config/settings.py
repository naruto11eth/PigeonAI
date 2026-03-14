"""Application settings using Pydantic for validation."""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration with environment variable support."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Telegram API credentials
    telegram_api_id: Optional[int] = Field(default=None, description="Telegram API ID")
    telegram_api_hash: Optional[str] = Field(default=None, description="Telegram API Hash")
    telegram_phone: Optional[str] = Field(default=None, description="Phone number for auth")

    # LLM settings
    llm_provider: str = Field(
        default="ollama",
        description="LLM provider: 'ollama', 'claude' (API key), or 'claude_oauth' (Pro/Max subscription)"
    )
    ollama_model: str = Field(default="qwen3.5:9b", description="Ollama model to use")
    ollama_host: str = Field(default="http://localhost:11434", description="Ollama server URL")
    claude_model: str = Field(default="claude-sonnet-4-20250514", description="Claude model to use")
    anthropic_api_key: Optional[str] = Field(default=None, description="Anthropic API key for Claude")

    # Auto-reply settings
    auto_reply_enabled: bool = Field(default=True, description="Enable auto-replies")
    confidence_threshold: float = Field(
        default=0.85,
        ge=0.0,
        le=1.0,
        description="Minimum confidence to auto-send (0.0-1.0)",
    )

    # Storage settings
    max_messages_stored: int = Field(default=1000000, description="Max messages in database")
    message_retention_days: int = Field(default=90, description="Days to keep messages")
    data_dir: Path = Field(default=Path("data"), description="Directory for data storage")

    # Rate limiting
    rate_limit_messages_per_minute: int = Field(default=20, description="Max messages/minute")
    rate_limit_burst: int = Field(default=5, description="Burst limit for rate limiter")

    # Logging
    log_level: str = Field(default="INFO", description="Logging level")

    # Style learning
    min_messages_for_style: int = Field(
        default=50, description="Minimum messages needed for style analysis"
    )
    style_context_window: int = Field(
        default=10, description="Number of messages to include as context"
    )

    # Onboarding
    onboarding_completed: bool = Field(
        default=False, description="Whether onboarding wizard has been completed"
    )

    # Voice settings
    voice_enabled: bool = Field(default=True, description="Enable voice mode")
    voice_push_to_talk: bool = Field(
        default=True, description="Use push-to-talk (True) or continuous (False)"
    )
    voice_model: str = Field(
        default="mlx-community/whisper-small-mlx",
        description="Whisper model for voice transcription",
    )

    @field_validator("confidence_threshold")
    @classmethod
    def validate_confidence(cls, v: float) -> float:
        """Ensure confidence threshold is reasonable."""
        if v < 0.5:
            raise ValueError("Confidence threshold should be at least 0.5 for safety")
        return v

    @field_validator("data_dir", mode="before")
    @classmethod
    def ensure_path(cls, v):
        """Convert string to Path and ensure directory exists."""
        path = Path(v) if isinstance(v, str) else v
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def database_path(self) -> Path:
        """Path to the SQLite database."""
        return self.data_dir / "messages.db"

    @property
    def session_path(self) -> Path:
        """Path to store Telegram session."""
        return self.data_dir / "telegram.session"

    @property
    def style_profile_path(self) -> Path:
        """Path to store style profile."""
        return self.data_dir / "style_profile.json"

    def is_configured(self) -> bool:
        """Check if essential credentials are configured."""
        return bool(self.telegram_api_id and self.telegram_api_hash)


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
