"""Claude OAuth client for Pro/Max subscription users.

Uses PKCE OAuth flow to authenticate with Claude using your subscription
instead of requiring a separate API key.
"""

import asyncio
import base64
import hashlib
import json
import os
import secrets
import webbrowser
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode

import aiohttp


# OAuth endpoints
AUTHORIZE_URL = "https://claude.ai/oauth/authorize"
TOKEN_URL = "https://console.anthropic.com/api/oauth/token"
API_BASE_URL = "https://api.anthropic.com"

# Claude Code's official client ID (used by Claude CLI)
CLIENT_ID = "9d1c250a-e61b-44d9-88ed-5944d1962f5e"

# Default redirect for local OAuth
REDIRECT_URI = "http://localhost:9876/callback"


@dataclass
class OAuthTokens:
    """OAuth token container with expiration tracking."""

    access_token: str
    refresh_token: str
    expires_at: datetime
    scope: str = ""

    def is_expired(self) -> bool:
        """Check if access token is expired (with 5 min buffer)."""
        return datetime.utcnow() >= (self.expires_at - timedelta(minutes=5))

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.expires_at.isoformat(),
            "scope": self.scope,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "OAuthTokens":
        """Deserialize from dictionary."""
        return cls(
            access_token=data["access_token"],
            refresh_token=data["refresh_token"],
            expires_at=datetime.fromisoformat(data["expires_at"]),
            scope=data.get("scope", ""),
        )


class ClaudeOAuthClient:
    """OAuth client for Claude Pro/Max subscription authentication.

    This allows you to use your Claude Pro/Max subscription for API access
    without needing a separate Anthropic API key.
    """

    def __init__(
        self,
        token_path: Optional[Path] = None,
        model: str = "claude-sonnet-4-20250514",
    ):
        """Initialize OAuth client.

        Args:
            token_path: Where to store OAuth tokens (default: ~/.claude-oauth.json)
            model: Model to use for API calls
        """
        self.token_path = token_path or Path.home() / ".claude-oauth.json"
        self.model = model
        self._tokens: Optional[OAuthTokens] = None
        self._session: Optional[aiohttp.ClientSession] = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self):
        """Close the HTTP session."""
        if self._session and not self._session.closed:
            await self._session.close()

    def _generate_pkce(self) -> tuple[str, str]:
        """Generate PKCE code verifier and challenge.

        Returns:
            Tuple of (code_verifier, code_challenge)
        """
        # Generate random 32-byte verifier
        code_verifier = secrets.token_urlsafe(32)

        # Create SHA-256 hash and base64url encode
        digest = hashlib.sha256(code_verifier.encode()).digest()
        code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()

        return code_verifier, code_challenge

    def _load_tokens(self) -> Optional[OAuthTokens]:
        """Load tokens from system keyring."""
        try:
            import keyring
            data_str = keyring.get_password("pigeonai", "claude_oauth_tokens")
            if not data_str:
                # Migration: check old file-based storage
                if self.token_path.exists():
                    data_str = self.token_path.read_text()
                    # Migrate to keyring and delete file
                    tokens = OAuthTokens.from_dict(json.loads(data_str))
                    self._save_tokens(tokens)
                    self.token_path.unlink()
                    return tokens
                return None
            return OAuthTokens.from_dict(json.loads(data_str))
        except Exception:
            return None

    def _save_tokens(self, tokens: OAuthTokens):
        """Save tokens to system keyring."""
        try:
            import keyring
            keyring.set_password(
                "pigeonai", "claude_oauth_tokens",
                json.dumps(tokens.to_dict()),
            )
        except Exception:
            pass

    async def authenticate(self, force: bool = False) -> OAuthTokens:
        """Authenticate with Claude OAuth.

        This will open a browser for you to log in with your Claude account.

        Args:
            force: Force re-authentication even if valid tokens exist

        Returns:
            Valid OAuth tokens
        """
        # Check for existing valid tokens
        if not force:
            self._tokens = self._load_tokens()
            if self._tokens:
                if not self._tokens.is_expired():
                    return self._tokens
                # Try to refresh
                try:
                    await self._refresh_tokens()
                    return self._tokens
                except Exception:
                    pass  # Fall through to full auth

        # Generate PKCE challenge
        code_verifier, code_challenge = self._generate_pkce()
        state = secrets.token_urlsafe(16)

        # Build authorization URL
        params = {
            "client_id": CLIENT_ID,
            "redirect_uri": REDIRECT_URI,
            "response_type": "code",
            "scope": "user:inference",
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "state": state,
        }
        auth_url = f"{AUTHORIZE_URL}?{urlencode(params)}"

        print("\n=== Claude OAuth Authentication ===")
        print("Opening browser for authentication...")
        print(f"\nIf browser doesn't open, visit:\n{auth_url}\n")

        webbrowser.open(auth_url)

        print("After logging in, you'll see a 'code#state' value.")
        print("Paste the complete response here (or just the code):\n")

        response = input("> ").strip()

        # Parse response (can be "code#state" or just "code")
        if "#" in response:
            code, returned_state = response.split("#", 1)
            if returned_state != state:
                raise ValueError("State mismatch - possible CSRF attack")
        else:
            code = response

        # Exchange code for tokens
        await self._exchange_code(code, code_verifier)
        return self._tokens

    async def _exchange_code(self, code: str, code_verifier: str):
        """Exchange authorization code for tokens."""
        session = await self._get_session()

        data = {
            "grant_type": "authorization_code",
            "client_id": CLIENT_ID,
            "code": code,
            "redirect_uri": REDIRECT_URI,
            "code_verifier": code_verifier,
        }

        async with session.post(TOKEN_URL, data=data) as resp:
            if resp.status != 200:
                error = await resp.text()
                raise Exception(f"Token exchange failed: {error}")

            result = await resp.json()

        expires_in = result.get("expires_in", 28800)  # Default 8 hours
        self._tokens = OAuthTokens(
            access_token=result["access_token"],
            refresh_token=result["refresh_token"],
            expires_at=datetime.utcnow() + timedelta(seconds=expires_in),
            scope=result.get("scope", ""),
        )

        self._save_tokens(self._tokens)
        print("Authentication successful! Tokens saved.\n")

    async def _refresh_tokens(self):
        """Refresh expired access token."""
        if not self._tokens:
            raise Exception("No tokens to refresh")

        session = await self._get_session()

        data = {
            "grant_type": "refresh_token",
            "client_id": CLIENT_ID,
            "refresh_token": self._tokens.refresh_token,
        }

        async with session.post(TOKEN_URL, data=data) as resp:
            if resp.status != 200:
                error = await resp.text()
                raise Exception(f"Token refresh failed: {error}")

            result = await resp.json()

        expires_in = result.get("expires_in", 28800)
        self._tokens = OAuthTokens(
            access_token=result["access_token"],
            refresh_token=result.get("refresh_token", self._tokens.refresh_token),
            expires_at=datetime.utcnow() + timedelta(seconds=expires_in),
            scope=result.get("scope", self._tokens.scope),
        )

        self._save_tokens(self._tokens)

    async def _ensure_valid_token(self) -> str:
        """Ensure we have a valid access token, refreshing if needed."""
        if not self._tokens:
            self._tokens = self._load_tokens()

        if not self._tokens:
            raise Exception("Not authenticated. Call authenticate() first.")

        if self._tokens.is_expired():
            await self._refresh_tokens()

        return self._tokens.access_token

    async def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 256,
    ) -> str:
        """Generate a response from Claude using OAuth authentication.

        Args:
            prompt: User prompt
            system: System prompt for context
            temperature: Sampling temperature (0.0-1.0)
            max_tokens: Maximum tokens to generate

        Returns:
            Generated text response
        """
        access_token = await self._ensure_valid_token()
        session = await self._get_session()

        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
        }

        payload = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": prompt}],
        }

        if system:
            payload["system"] = system

        url = f"{API_BASE_URL}/v1/messages"

        async with session.post(url, json=payload, headers=headers) as resp:
            if resp.status != 200:
                error = await resp.text()
                raise Exception(f"API call failed ({resp.status}): {error}")

            result = await resp.json()

        return result["content"][0]["text"]

    async def chat(
        self,
        messages: list[dict],
        system: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 256,
    ) -> str:
        """Multi-turn chat with conversation history.

        Args:
            messages: List of {"role": "user/assistant", "content": "..."}
            system: System prompt
            temperature: Sampling temperature
            max_tokens: Maximum tokens

        Returns:
            Generated response
        """
        access_token = await self._ensure_valid_token()
        session = await self._get_session()

        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
        }

        payload = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": messages,
        }

        if system:
            payload["system"] = system

        url = f"{API_BASE_URL}/v1/messages"

        async with session.post(url, json=payload, headers=headers) as resp:
            if resp.status != 200:
                error = await resp.text()
                raise Exception(f"API call failed ({resp.status}): {error}")

            result = await resp.json()

        return result["content"][0]["text"]

    async def is_available(self) -> bool:
        """Check if OAuth tokens are valid and API is accessible."""
        try:
            self._tokens = self._load_tokens()
            if not self._tokens:
                return False

            # Try to get a valid token (will refresh if needed)
            await self._ensure_valid_token()

            # Test with a minimal request
            await self.generate("hi", max_tokens=5)
            return True
        except Exception:
            return False

    async def pull_model(self) -> bool:
        """No-op for OAuth (models are cloud-based)."""
        return True

    async def get_model_info(self) -> Optional[dict]:
        """Get model information."""
        return {
            "name": self.model,
            "provider": "anthropic",
            "type": "oauth",
            "authenticated": self._tokens is not None,
        }

    def is_authenticated(self) -> bool:
        """Check if we have stored tokens (may be expired)."""
        tokens = self._load_tokens()
        return tokens is not None

    def logout(self):
        """Clear stored OAuth tokens."""
        try:
            import keyring
            keyring.delete_password("pigeonai", "claude_oauth_tokens")
        except Exception:
            pass
        # Clean up legacy file if it exists
        if self.token_path.exists():
            self.token_path.unlink()
        self._tokens = None
