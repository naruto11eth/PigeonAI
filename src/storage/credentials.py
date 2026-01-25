"""Secure credential management using system keyring."""

import keyring
from typing import Optional

SERVICE_NAME = "telegram-assistant"


class CredentialManager:
    """Manages secure storage of credentials using OS keyring."""

    def __init__(self, service_name: str = SERVICE_NAME):
        """Initialize credential manager.

        Args:
            service_name: Keyring service identifier
        """
        self.service_name = service_name

    def store_api_id(self, api_id: int) -> None:
        """Store Telegram API ID securely."""
        keyring.set_password(self.service_name, "api_id", str(api_id))

    def get_api_id(self) -> Optional[int]:
        """Retrieve Telegram API ID."""
        value = keyring.get_password(self.service_name, "api_id")
        return int(value) if value else None

    def store_api_hash(self, api_hash: str) -> None:
        """Store Telegram API hash securely."""
        keyring.set_password(self.service_name, "api_hash", api_hash)

    def get_api_hash(self) -> Optional[str]:
        """Retrieve Telegram API hash."""
        return keyring.get_password(self.service_name, "api_hash")

    def store_session_string(self, session: str) -> None:
        """Store Telegram session string securely."""
        keyring.set_password(self.service_name, "session", session)

    def get_session_string(self) -> Optional[str]:
        """Retrieve Telegram session string."""
        return keyring.get_password(self.service_name, "session")

    def store_encryption_key(self, key: str) -> None:
        """Store database encryption key."""
        keyring.set_password(self.service_name, "encryption_key", key)

    def get_encryption_key(self) -> Optional[str]:
        """Retrieve database encryption key."""
        return keyring.get_password(self.service_name, "encryption_key")

    def delete_all(self) -> None:
        """Delete all stored credentials (for logout/cleanup)."""
        keys = ["api_id", "api_hash", "session", "encryption_key"]
        for key in keys:
            try:
                keyring.delete_password(self.service_name, key)
            except keyring.errors.PasswordDeleteError:
                pass  # Key didn't exist

    def is_configured(self) -> bool:
        """Check if essential credentials are stored."""
        return bool(self.get_api_id() and self.get_api_hash())

    def has_session(self) -> bool:
        """Check if a Telegram session exists."""
        return bool(self.get_session_string())
