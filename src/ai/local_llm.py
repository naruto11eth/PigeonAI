"""Ollama client for local LLM inference."""

from typing import Optional, AsyncIterator

import ollama
from ollama import AsyncClient


class OllamaClient:
    """Client for interacting with Ollama local LLM."""

    def __init__(
        self,
        model: str = "llama3.1:8b",
        host: str = "http://localhost:11434",
    ):
        """Initialize Ollama client.

        Args:
            model: Model name to use (e.g., llama3.2:3b, mistral:7b)
            host: Ollama server URL
        """
        self.model = model
        self.host = host
        self._client = AsyncClient(host=host)

    async def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 256,
    ) -> str:
        """Generate a response from the model.

        Args:
            prompt: User prompt
            system: System prompt for context
            temperature: Sampling temperature (0.0-1.0)
            max_tokens: Maximum tokens to generate

        Returns:
            Generated text response
        """
        messages = []

        if system:
            messages.append({"role": "system", "content": system})

        messages.append({"role": "user", "content": prompt})

        response = await self._client.chat(
            model=self.model,
            messages=messages,
            options={
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        )

        return response["message"]["content"]

    async def generate_stream(
        self,
        prompt: str,
        system: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 256,
    ) -> AsyncIterator[str]:
        """Generate response as a stream.

        Args:
            prompt: User prompt
            system: System prompt
            temperature: Sampling temperature
            max_tokens: Maximum tokens

        Yields:
            Response chunks
        """
        messages = []

        if system:
            messages.append({"role": "system", "content": system})

        messages.append({"role": "user", "content": prompt})

        async for part in await self._client.chat(
            model=self.model,
            messages=messages,
            stream=True,
            options={
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        ):
            if "message" in part and "content" in part["message"]:
                yield part["message"]["content"]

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
        all_messages = []

        if system:
            all_messages.append({"role": "system", "content": system})

        all_messages.extend(messages)

        response = await self._client.chat(
            model=self.model,
            messages=all_messages,
            options={
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        )

        return response["message"]["content"]

    async def is_available(self) -> bool:
        """Check if Ollama server is running and model is available."""
        try:
            response = await self._client.list()
            # Handle both old dict format and new ListResponse object
            if hasattr(response, 'models'):
                # New API: ListResponse with .models attribute
                model_names = [m.model for m in response.models]
            else:
                # Old API: dict with 'models' key
                model_names = [m.get("name", m.get("model", "")) for m in response.get("models", [])]
            # Check if our model (or base model) is available
            return any(self.model.split(":")[0] in name for name in model_names)
        except Exception:
            return False

    async def pull_model(self) -> bool:
        """Pull/download the model if not available.

        Returns:
            True if successful
        """
        try:
            await self._client.pull(self.model)
            return True
        except Exception:
            return False

    async def get_model_info(self) -> Optional[dict]:
        """Get information about the current model."""
        try:
            return await self._client.show(self.model)
        except Exception:
            return None
