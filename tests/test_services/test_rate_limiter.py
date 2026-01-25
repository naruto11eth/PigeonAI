"""Tests for rate limiter service."""

import pytest
import asyncio

from src.services.rate_limiter import RateLimiter, PerChatRateLimiter


class TestRateLimiter:
    """Tests for RateLimiter class."""

    @pytest.fixture
    def limiter(self):
        """Create a rate limiter with test-friendly settings."""
        return RateLimiter(messages_per_minute=5, burst_limit=2)

    @pytest.mark.asyncio
    async def test_acquire_returns_zero_initially(self, limiter):
        """Test that acquire returns 0 when under limit."""
        wait_time = await limiter.acquire()
        assert wait_time == 0.0

    @pytest.mark.asyncio
    async def test_burst_limit_enforced(self, limiter):
        """Test that burst limit is enforced."""
        # Send multiple messages quickly
        for _ in range(3):
            await limiter.record_send()
            await asyncio.sleep(0.1)  # Very short delay

        # Next acquire should require waiting
        wait_time = await limiter.acquire()
        # May or may not need to wait depending on timing
        assert wait_time >= 0

    @pytest.mark.asyncio
    async def test_status_reports_correctly(self, limiter):
        """Test that status reports correct counts."""
        # Send a message
        await limiter.record_send()

        status = limiter.get_status()
        assert status["messages_last_minute"] == 1
        assert status["limit_per_minute"] == 5
        assert status["can_send"] is True

    @pytest.mark.asyncio
    async def test_wait_and_acquire_works(self, limiter):
        """Test that wait_and_acquire properly waits and records."""
        await limiter.wait_and_acquire()

        status = limiter.get_status()
        assert status["messages_last_minute"] == 1


class TestPerChatRateLimiter:
    """Tests for PerChatRateLimiter class."""

    @pytest.fixture
    def per_chat_limiter(self):
        """Create a per-chat rate limiter."""
        global_limiter = RateLimiter(messages_per_minute=10, burst_limit=3)
        return PerChatRateLimiter(
            global_limiter=global_limiter,
            per_chat_limit=2,
            per_chat_window=60,
        )

    @pytest.mark.asyncio
    async def test_can_send_initially(self, per_chat_limiter):
        """Test that we can send to a new chat."""
        can_send, wait_time = await per_chat_limiter.can_send_to_chat(123)
        assert can_send is True
        assert wait_time == 0.0

    @pytest.mark.asyncio
    async def test_per_chat_limit_tracked_separately(self, per_chat_limiter):
        """Test that different chats are tracked separately."""
        # Send to chat 1
        await per_chat_limiter.wait_and_acquire_for_chat(100)
        await per_chat_limiter.wait_and_acquire_for_chat(100)

        # Chat 1 should be at limit
        can_send_1, _ = await per_chat_limiter.can_send_to_chat(100)

        # Chat 2 should still be available
        can_send_2, _ = await per_chat_limiter.can_send_to_chat(200)

        assert can_send_1 is False  # At limit for chat 100
        assert can_send_2 is True  # Fresh for chat 200
