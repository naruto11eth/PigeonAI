"""Pytest configuration and fixtures."""

import pytest
from pathlib import Path
import tempfile


@pytest.fixture
def temp_dir():
    """Create a temporary directory for tests."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def sample_messages():
    """Sample messages for testing."""
    return [
        "hey whats up",
        "not much, just chilling lol",
        "wanna grab lunch tomorrow?",
        "sure sounds good",
        "cool see u then",
        "btw did u see the game last night?",
        "nah i missed it, was it good?",
        "yeah it was crazy! 🔥",
        "nice ill have to watch the highlights",
        "def worth it bro",
    ]


@pytest.fixture
def sample_conversation():
    """Sample conversation for testing."""
    from datetime import datetime, timedelta

    now = datetime.utcnow()
    return [
        {
            "id": 1,
            "text": "Hey, are you free this weekend?",
            "is_outgoing": False,
            "sender_name": "John",
            "date": now - timedelta(minutes=5),
        },
        {
            "id": 2,
            "text": "yeah should be, what's up?",
            "is_outgoing": True,
            "sender_name": "Me",
            "date": now - timedelta(minutes=4),
        },
        {
            "id": 3,
            "text": "Wanna go hiking? Found a cool trail",
            "is_outgoing": False,
            "sender_name": "John",
            "date": now - timedelta(minutes=3),
        },
    ]


@pytest.fixture
def sample_contact():
    """Sample contact info for testing."""
    return {
        "id": 1,
        "telegram_id": "123456",
        "name": "John Doe",
        "category": "normal",
        "importance_score": 0.5,
        "auto_reply_enabled": True,
        "confidence_threshold": 0.85,
    }
