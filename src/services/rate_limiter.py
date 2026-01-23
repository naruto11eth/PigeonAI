"""Rate limiting to avoid Telegram FloodWait bans."""

import asyncio
import time
from collections import deque
from typing import Optional


class RateLimiter:
    """Token bucket rate limiter for Telegram API calls."""

    def __init__(
        self,
        messages_per_minute: int = 20,
        burst_limit: int = 5,
    ):
        """Initialize rate limiter.

        Args:
            messages_per_minute: Maximum messages per minute
            burst_limit: Maximum messages that can be sent in quick succession
        """
        self.messages_per_minute = messages_per_minute
        self.burst_limit = burst_limit
        self._timestamps: deque = deque(maxlen=messages_per_minute)
        self._lock = asyncio.Lock()

        # Minimum delay between messages (in seconds)
        self._min_delay = 60.0 / messages_per_minute

        # Track consecutive sends for burst limiting
        self._burst_count = 0
        self._last_send_time: Optional[float] = None

    async def acquire(self) -> float:
        """Acquire permission to send a message.

        Returns:
            Wait time in seconds (0 if can send immediately)
        """
        async with self._lock:
            now = time.time()

            # Clean old timestamps
            while self._timestamps and (now - self._timestamps[0]) > 60:
                self._timestamps.popleft()

            # Check burst limit
            if self._last_send_time:
                time_since_last = now - self._last_send_time
                if time_since_last < 2.0:  # Within 2 seconds = burst
                    self._burst_count += 1
                else:
                    self._burst_count = 1

                if self._burst_count > self.burst_limit:
                    # Exceeded burst limit, need to wait
                    wait_time = 2.0 - time_since_last
                    if wait_time > 0:
                        return wait_time

            # Check rate limit
            if len(self._timestamps) >= self.messages_per_minute:
                # Need to wait for oldest timestamp to expire
                oldest = self._timestamps[0]
                wait_time = 60 - (now - oldest)
                if wait_time > 0:
                    return wait_time

            return 0.0

    async def wait_and_acquire(self) -> None:
        """Wait until rate limit allows, then acquire."""
        while True:
            wait_time = await self.acquire()
            if wait_time <= 0:
                break
            await asyncio.sleep(wait_time)

        async with self._lock:
            now = time.time()
            self._timestamps.append(now)
            self._last_send_time = now

    async def record_send(self) -> None:
        """Record that a message was sent."""
        async with self._lock:
            now = time.time()
            self._timestamps.append(now)
            self._last_send_time = now

    def get_status(self) -> dict:
        """Get current rate limiter status.

        Returns:
            Status dict with counts and limits
        """
        now = time.time()

        # Count recent messages
        recent_count = sum(
            1 for t in self._timestamps
            if (now - t) < 60
        )

        return {
            "messages_last_minute": recent_count,
            "limit_per_minute": self.messages_per_minute,
            "burst_count": self._burst_count,
            "burst_limit": self.burst_limit,
            "can_send": recent_count < self.messages_per_minute,
        }

    async def handle_flood_wait(self, wait_seconds: int) -> None:
        """Handle Telegram FloodWait error.

        Args:
            wait_seconds: Seconds to wait as reported by Telegram
        """
        # Add extra buffer to be safe
        actual_wait = wait_seconds + 5

        # Reset our tracking
        async with self._lock:
            self._timestamps.clear()
            self._burst_count = 0

        # Wait as required
        await asyncio.sleep(actual_wait)


class PerChatRateLimiter:
    """Rate limiter that tracks per-chat limits separately."""

    def __init__(
        self,
        global_limiter: RateLimiter,
        per_chat_limit: int = 3,
        per_chat_window: int = 60,
    ):
        """Initialize per-chat rate limiter.

        Args:
            global_limiter: Global rate limiter
            per_chat_limit: Max messages per chat in window
            per_chat_window: Window size in seconds
        """
        self.global_limiter = global_limiter
        self.per_chat_limit = per_chat_limit
        self.per_chat_window = per_chat_window
        self._chat_timestamps: dict[int, deque] = {}
        self._lock = asyncio.Lock()

    async def can_send_to_chat(self, chat_id: int) -> tuple[bool, float]:
        """Check if we can send to a specific chat.

        Args:
            chat_id: Telegram chat ID

        Returns:
            Tuple of (can_send, wait_time)
        """
        async with self._lock:
            now = time.time()

            # Initialize chat tracking if needed
            if chat_id not in self._chat_timestamps:
                self._chat_timestamps[chat_id] = deque(maxlen=self.per_chat_limit)

            timestamps = self._chat_timestamps[chat_id]

            # Clean old timestamps
            while timestamps and (now - timestamps[0]) > self.per_chat_window:
                timestamps.popleft()

            # Check per-chat limit
            if len(timestamps) >= self.per_chat_limit:
                oldest = timestamps[0]
                wait_time = self.per_chat_window - (now - oldest)
                return False, max(0, wait_time)

            return True, 0.0

    async def wait_and_acquire_for_chat(self, chat_id: int) -> None:
        """Wait for both global and per-chat limits, then acquire."""
        # First wait for global limit
        await self.global_limiter.wait_and_acquire()

        # Then check per-chat limit
        while True:
            can_send, wait_time = await self.can_send_to_chat(chat_id)
            if can_send:
                break
            await asyncio.sleep(wait_time)

        # Record for this chat
        async with self._lock:
            now = time.time()
            if chat_id not in self._chat_timestamps:
                self._chat_timestamps[chat_id] = deque(maxlen=self.per_chat_limit)
            self._chat_timestamps[chat_id].append(now)
