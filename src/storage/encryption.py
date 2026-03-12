"""Encryption utilities for secure data storage."""

import base64
import hashlib
import secrets
from pathlib import Path

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC


class EncryptionManager:
    """Manages encryption/decryption of sensitive data."""

    def __init__(self, password: str, salt_path: Path | None = None):
        """Initialize encryption with a password.

        Args:
            password: User password for key derivation
            salt_path: Path to store/load salt (for consistent encryption)
        """
        self.salt_path = salt_path
        self.salt = self._get_or_create_salt()
        self.fernet = self._derive_fernet(password)

    def _get_or_create_salt(self) -> bytes:
        """Get existing salt or create a new one."""
        if self.salt_path and self.salt_path.exists():
            return self.salt_path.read_bytes()

        salt = secrets.token_bytes(16)

        if self.salt_path:
            import os

            self.salt_path.parent.mkdir(parents=True, exist_ok=True)
            self.salt_path.write_bytes(salt)
            os.chmod(self.salt_path, 0o600)

        return salt

    def _derive_fernet(self, password: str) -> Fernet:
        """Derive Fernet key from password using PBKDF2."""
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=self.salt,
            iterations=480000,  # OWASP recommended minimum
        )
        key = base64.urlsafe_b64encode(kdf.derive(password.encode()))
        return Fernet(key)

    def encrypt(self, data: str | bytes) -> bytes:
        """Encrypt data.

        Args:
            data: String or bytes to encrypt

        Returns:
            Encrypted bytes
        """
        if isinstance(data, str):
            data = data.encode("utf-8")
        return self.fernet.encrypt(data)

    def decrypt(self, encrypted_data: bytes) -> str:
        """Decrypt data.

        Args:
            encrypted_data: Encrypted bytes

        Returns:
            Decrypted string
        """
        return self.fernet.decrypt(encrypted_data).decode("utf-8")

    def encrypt_to_base64(self, data: str) -> str:
        """Encrypt and return as base64 string (for JSON storage)."""
        encrypted = self.encrypt(data)
        return base64.b64encode(encrypted).decode("ascii")

    def decrypt_from_base64(self, encrypted_b64: str) -> str:
        """Decrypt from base64 string."""
        encrypted = base64.b64decode(encrypted_b64.encode("ascii"))
        return self.decrypt(encrypted)

    @staticmethod
    def hash_phone(phone: str) -> str:
        """Create a hash of phone number for identification without storing raw number."""
        return hashlib.sha256(phone.encode()).hexdigest()[:16]
