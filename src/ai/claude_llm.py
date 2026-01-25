"""Claude API client for LLM inference."""

from typing import Optional

try:
    import anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False


class ClaudeClient:
    """Client for interacting with Claude API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "claude-sonnet-4-20250514",
    ):
        """Initialize Claude client.

        Args:
            api_key: Anthropic API key (or set ANTHROPIC_API_KEY env var)
            model: Model to use (claude-sonnet-4-20250514, claude-opus-4-20250514, etc.)
        """
        if not ANTHROPIC_AVAILABLE:
            raise ImportError("anthropic package not installed. Run: pip install anthropic")

        self.model = model
        self._client = anthropic.AsyncAnthropic(api_key=api_key)

    async def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 256,
    ) -> str:
        """Generate a response from Claude.

        Args:
            prompt: User prompt
            system: System prompt for context
            temperature: Sampling temperature (0.0-1.0)
            max_tokens: Maximum tokens to generate

        Returns:
            Generated text response
        """
        messages = [{"role": "user", "content": prompt}]

        response = await self._client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system or "",
            messages=messages,
            temperature=temperature,
        )

        return response.content[0].text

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
        response = await self._client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system or "",
            messages=messages,
            temperature=temperature,
        )

        return response.content[0].text

    async def is_available(self) -> bool:
        """Check if Claude API is available."""
        try:
            # Try a minimal request to check if API key works
            await self._client.messages.create(
                model=self.model,
                max_tokens=5,
                messages=[{"role": "user", "content": "hi"}],
            )
            return True
        except Exception:
            return False

    async def pull_model(self) -> bool:
        """No-op for Claude (models are cloud-based)."""
        return True

    async def get_model_info(self) -> Optional[dict]:
        """Get model information."""
        return {
            "name": self.model,
            "provider": "anthropic",
            "type": "cloud",
        }
