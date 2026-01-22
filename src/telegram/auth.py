"""Telegram authentication flow handler."""

from typing import Optional, Callable, Awaitable

from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.errors import SessionPasswordNeededError


class TelegramAuthenticator:
    """Handles Telegram authentication flow."""

    def __init__(self, api_id: int, api_hash: str):
        """Initialize authenticator.

        Args:
            api_id: Telegram API ID
            api_hash: Telegram API hash
        """
        self.api_id = api_id
        self.api_hash = api_hash
        self._client: Optional[TelegramClient] = None

    async def authenticate(
        self,
        phone: str,
        code_callback: Callable[[], Awaitable[str]],
        password_callback: Optional[Callable[[], Awaitable[str]]] = None,
    ) -> str:
        """Run the authentication flow.

        Args:
            phone: Phone number with country code (e.g., +1234567890)
            code_callback: Async function to get verification code from user
            password_callback: Async function to get 2FA password if needed

        Returns:
            Session string for persistence
        """
        self._client = TelegramClient(
            StringSession(),
            self.api_id,
            self.api_hash,
        )

        await self._client.connect()

        # Check if already authorized
        if await self._client.is_user_authorized():
            return self._client.session.save()

        # Send code request
        await self._client.send_code_request(phone)

        try:
            # Get code from user and sign in
            code = await code_callback()
            await self._client.sign_in(phone, code)

        except SessionPasswordNeededError:
            # 2FA is enabled
            if password_callback is None:
                raise ValueError("2FA password required but no callback provided")

            password = await password_callback()
            await self._client.sign_in(password=password)

        # Return session string for storage
        session_string = self._client.session.save()
        await self._client.disconnect()

        return session_string

    async def verify_session(self, session_string: str) -> bool:
        """Verify if a session string is still valid.

        Args:
            session_string: Saved session string

        Returns:
            True if session is valid and authorized
        """
        client = TelegramClient(
            StringSession(session_string),
            self.api_id,
            self.api_hash,
        )

        try:
            await client.connect()
            is_authorized = await client.is_user_authorized()
            await client.disconnect()
            return is_authorized
        except Exception:
            return False

    async def logout(self, session_string: str) -> bool:
        """Log out and invalidate a session.

        Args:
            session_string: Session to invalidate

        Returns:
            True if logout successful
        """
        client = TelegramClient(
            StringSession(session_string),
            self.api_id,
            self.api_hash,
        )

        try:
            await client.connect()
            await client.log_out()
            return True
        except Exception:
            return False
        finally:
            await client.disconnect()
