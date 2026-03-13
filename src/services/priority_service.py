"""Message prioritization service."""

import re
from datetime import datetime, timedelta, timezone
from typing import Optional


class PriorityScorer:
    """Scores messages by priority for response ordering."""

    # Urgent keywords that indicate high priority
    URGENT_KEYWORDS = [
        "urgent",
        "asap",
        "emergency",
        "immediately",
        "help",
        "important",
        "critical",
        "deadline",
        "now",
        "quickly",
        "hurry",
    ]

    # Keywords that suggest a response is expected
    RESPONSE_EXPECTED = [
        "?",  # Questions
        "what do you think",
        "let me know",
        "reply",
        "respond",
        "get back to me",
        "thoughts?",
        "opinion",
        "can you",
        "could you",
        "would you",
        "will you",
        "please",
    ]

    # Keywords that suggest low priority (FYI/informational)
    LOW_PRIORITY_KEYWORDS = [
        "fyi",
        "just letting you know",
        "no rush",
        "whenever you can",
        "not urgent",
        "no need to reply",
        "just sharing",
    ]

    # Contact categories and their base importance
    CATEGORY_WEIGHTS = {
        "vip": 1.0,  # Always high priority (family, close friends)
        "important": 0.8,  # Work, important contacts
        "normal": 0.5,  # Regular contacts
        "low": 0.3,  # Acquaintances, groups
        "muted": 0.1,  # Muted contacts/groups
    }

    def __init__(self):
        """Initialize priority scorer."""
        self._urgency_pattern = re.compile(
            r"\b(" + "|".join(self.URGENT_KEYWORDS) + r")\b",
            re.IGNORECASE,
        )

    def calculate_priority(
        self,
        message: dict,
        contact_info: Optional[dict] = None,
    ) -> float:
        """Calculate priority score for a message.

        Args:
            message: Message dict with 'text', 'date', etc.
            contact_info: Contact dict with 'importance_score', 'category'

        Returns:
            Priority score 0.0-1.0 (higher = more urgent)
        """
        text = message.get("text", "")
        if not text:
            return 0.0

        scores = {
            "urgency": self._score_urgency(text),
            "response_expected": self._score_response_needed(text),
            "sender_importance": self._score_sender(contact_info),
            "recency": self._score_recency(message.get("date")),
            "low_priority_penalty": self._score_low_priority(text),
        }

        # Weighted combination
        weights = {
            "urgency": 0.3,
            "response_expected": 0.25,
            "sender_importance": 0.25,
            "recency": 0.15,
            "low_priority_penalty": 0.05,
        }

        # Calculate weighted score
        total = sum(scores[k] * weights[k] for k in scores)

        # Apply low priority penalty as a reduction
        if scores["low_priority_penalty"] > 0:
            total *= (1 - scores["low_priority_penalty"] * 0.3)

        return max(0.0, min(1.0, total))

    def _score_urgency(self, text: str) -> float:
        """Score urgency based on keywords."""
        text_lower = text.lower()

        # Check for urgent keywords
        matches = self._urgency_pattern.findall(text_lower)
        if matches:
            # More matches = higher urgency (with cap)
            return min(1.0, 0.7 + len(matches) * 0.1)

        # Check for time-sensitive language
        time_patterns = [
            r"\b(today|tonight|this evening|this morning)\b",
            r"\b(in \d+ (hour|minute|min)s?)\b",
            r"\b(by \d+:\d+|by noon|by midnight)\b",
        ]
        for pattern in time_patterns:
            if re.search(pattern, text_lower):
                return 0.7

        return 0.3  # Base urgency

    def _score_response_needed(self, text: str) -> float:
        """Score likelihood that a response is expected."""
        text_lower = text.lower()

        # Direct questions are high priority
        question_count = text.count("?")
        if question_count >= 2:
            return 0.9
        if question_count == 1:
            return 0.8

        # Check for response-expected keywords
        for keyword in self.RESPONSE_EXPECTED:
            if keyword in text_lower:
                return 0.7

        return 0.4  # Baseline - might need response

    def _score_sender(self, contact_info: Optional[dict]) -> float:
        """Score based on sender importance."""
        if not contact_info:
            return 0.5  # Unknown contact, medium priority

        # Use explicit importance score if set
        importance = contact_info.get("importance_score")
        if importance is not None:
            return importance

        # Fall back to category
        category = contact_info.get("category", "normal")
        return self.CATEGORY_WEIGHTS.get(category, 0.5)

    def _score_recency(self, sent_at: Optional[datetime]) -> float:
        """Score based on message age (newer = higher)."""
        if not sent_at:
            return 0.5

        if isinstance(sent_at, str):
            sent_at = datetime.fromisoformat(sent_at.replace("Z", "+00:00"))

        now = datetime.now(sent_at.tzinfo) if sent_at.tzinfo else datetime.now(timezone.utc)
        age = now - sent_at

        # Within 5 minutes: very fresh
        if age < timedelta(minutes=5):
            return 1.0
        # Within 30 minutes: fresh
        if age < timedelta(minutes=30):
            return 0.8
        # Within 2 hours: recent
        if age < timedelta(hours=2):
            return 0.6
        # Within 24 hours: today
        if age < timedelta(hours=24):
            return 0.4
        # Older
        return 0.2

    def _score_low_priority(self, text: str) -> float:
        """Detect low-priority indicators."""
        text_lower = text.lower()

        for keyword in self.LOW_PRIORITY_KEYWORDS:
            if keyword in text_lower:
                return 0.8  # Strong low-priority signal

        # Very short messages (might be acknowledgment)
        if len(text.split()) <= 2:
            simple_acks = ["ok", "okay", "k", "cool", "nice", "thanks", "ty", "np"]
            if text_lower.strip() in simple_acks:
                return 0.5

        return 0.0

    def categorize_priority(self, score: float) -> str:
        """Convert score to category name.

        Args:
            score: Priority score 0.0-1.0

        Returns:
            Category: 'critical', 'urgent', 'normal', or 'low'
        """
        if score >= 0.8:
            return "critical"
        if score >= 0.6:
            return "urgent"
        if score >= 0.4:
            return "normal"
        return "low"

    def should_notify(self, score: float, threshold: float = 0.6) -> bool:
        """Determine if user should be notified about this message.

        Args:
            score: Priority score
            threshold: Minimum score to trigger notification

        Returns:
            True if notification should be sent
        """
        return score >= threshold
