"""Tests for priority scoring service."""

import pytest
from datetime import datetime, timedelta

from src.services.priority_service import PriorityScorer


class TestPriorityScorer:
    """Tests for PriorityScorer class."""

    @pytest.fixture
    def scorer(self):
        """Create a priority scorer instance."""
        return PriorityScorer()

    def test_urgent_keywords_high_priority(self, scorer):
        """Test that urgent keywords increase priority."""
        message = {"text": "This is URGENT! Please respond ASAP!"}
        score = scorer.calculate_priority(message)
        assert score > 0.7, "Urgent keywords should result in high priority"

    def test_questions_get_medium_priority(self, scorer):
        """Test that questions get elevated priority."""
        message = {"text": "Can you help me with something?"}
        score = scorer.calculate_priority(message)
        assert score > 0.5, "Questions should have elevated priority"

    def test_fyi_messages_low_priority(self, scorer):
        """Test that FYI messages get low priority."""
        message = {"text": "Just FYI, no need to reply"}
        score = scorer.calculate_priority(message)
        assert score < 0.5, "FYI messages should have low priority"

    def test_vip_contact_high_priority(self, scorer):
        """Test that VIP contacts get high priority."""
        message = {"text": "hey"}
        contact = {"category": "vip", "importance_score": 1.0}
        score = scorer.calculate_priority(message, contact)
        assert score > 0.6, "VIP contacts should get higher priority"

    def test_muted_contact_low_priority(self, scorer):
        """Test that muted contacts get low priority."""
        message = {"text": "Important message!"}
        contact = {"category": "muted", "importance_score": 0.1}
        score = scorer.calculate_priority(message, contact)
        assert score < 0.5, "Muted contacts should get lower priority"

    def test_recency_affects_priority(self, scorer):
        """Test that recent messages get higher priority."""
        now = datetime.utcnow()

        recent_message = {"text": "hello", "date": now}
        old_message = {"text": "hello", "date": now - timedelta(hours=24)}

        recent_score = scorer.calculate_priority(recent_message)
        old_score = scorer.calculate_priority(old_message)

        assert recent_score > old_score, "Recent messages should have higher priority"

    def test_empty_text_returns_zero(self, scorer):
        """Test that empty messages return zero priority."""
        message = {"text": ""}
        score = scorer.calculate_priority(message)
        assert score == 0.0

    def test_categorize_priority_critical(self, scorer):
        """Test priority categorization - critical."""
        assert scorer.categorize_priority(0.9) == "critical"
        assert scorer.categorize_priority(0.8) == "critical"

    def test_categorize_priority_urgent(self, scorer):
        """Test priority categorization - urgent."""
        assert scorer.categorize_priority(0.7) == "urgent"
        assert scorer.categorize_priority(0.6) == "urgent"

    def test_categorize_priority_normal(self, scorer):
        """Test priority categorization - normal."""
        assert scorer.categorize_priority(0.5) == "normal"
        assert scorer.categorize_priority(0.4) == "normal"

    def test_categorize_priority_low(self, scorer):
        """Test priority categorization - low."""
        assert scorer.categorize_priority(0.3) == "low"
        assert scorer.categorize_priority(0.1) == "low"

    def test_should_notify_above_threshold(self, scorer):
        """Test notification threshold."""
        assert scorer.should_notify(0.7, threshold=0.6) is True
        assert scorer.should_notify(0.5, threshold=0.6) is False

    def test_time_sensitive_language(self, scorer):
        """Test that time-sensitive language increases priority."""
        message = {"text": "Need this done by 5:00 today"}
        score = scorer.calculate_priority(message)
        assert score > 0.5, "Time-sensitive messages should have higher priority"

    def test_multiple_questions_high_priority(self, scorer):
        """Test that multiple questions indicate high engagement needed."""
        message = {"text": "What time? Where should we meet? Should I bring anything?"}
        score = scorer.calculate_priority(message)
        assert score > 0.7, "Multiple questions should indicate high priority"
