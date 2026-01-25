"""Tests for style analyzer."""

import pytest

from src.ai.style_analyzer import StyleAnalyzer


class TestStyleAnalyzer:
    """Tests for StyleAnalyzer class."""

    @pytest.fixture
    def analyzer(self):
        """Create a style analyzer without LLM."""
        return StyleAnalyzer(llm_client=None)

    def test_analyze_basic_returns_profile(self, analyzer, sample_messages):
        """Test that basic analysis returns a profile dict."""
        profile = analyzer.analyze_basic(sample_messages)

        assert "avg_message_length" in profile
        assert "emoji_patterns" in profile
        assert "punctuation" in profile
        assert "sample_count" in profile
        assert profile["sample_count"] == len(sample_messages)

    def test_empty_messages_returns_empty_profile(self, analyzer):
        """Test that empty messages return empty profile."""
        profile = analyzer.analyze_basic([])

        assert profile["avg_message_length"] == 0
        assert profile["sample_count"] == 0

    def test_detects_emoji_usage(self, analyzer):
        """Test that emoji usage is detected."""
        messages = [
            "hey! 😊",
            "that's awesome 🔥🔥",
            "lol 😂",
            "thanks! 👍",
        ]
        profile = analyzer.analyze_basic(messages)

        assert profile["emoji_patterns"]["frequency"] > 0.5
        assert len(profile["emoji_patterns"]["top_emojis"]) > 0

    def test_detects_no_emoji(self, analyzer):
        """Test that lack of emojis is detected."""
        messages = [
            "Hello there",
            "How are you doing today",
            "I am doing well thanks",
        ]
        profile = analyzer.analyze_basic(messages)

        assert profile["emoji_patterns"]["frequency"] == 0

    def test_detects_casual_style(self, analyzer):
        """Test that casual lowercase style is detected."""
        messages = [
            "hey whats up",
            "nothing much just chilling",
            "cool cool",
            "yeah sounds good",
        ]
        profile = analyzer.analyze_basic(messages)

        assert profile["capitalization"]["often_lowercase"] is True

    def test_detects_abbreviations(self, analyzer):
        """Test that common abbreviations are detected."""
        messages = [
            "lol that's funny",
            "brb gonna grab food",
            "idk what to do tbh",
        ]
        profile = analyzer.analyze_basic(messages)

        assert "lol" in profile["abbreviations_used"]
        assert "brb" in profile["abbreviations_used"]
        assert "idk" in profile["abbreviations_used"]
        assert "tbh" in profile["abbreviations_used"]

    def test_calculates_avg_length(self, analyzer):
        """Test that average message length is calculated."""
        messages = [
            "one two",  # 2 words
            "one two three four",  # 4 words
            "one two three four five six",  # 6 words
        ]
        profile = analyzer.analyze_basic(messages)

        # Average should be 4
        assert profile["avg_message_length"] == 4.0

    def test_summarize_style_returns_string(self, analyzer, sample_messages):
        """Test that summarize_style returns a readable string."""
        profile = analyzer.analyze_basic(sample_messages)
        summary = analyzer.summarize_style(profile)

        assert isinstance(summary, str)
        assert len(summary) > 10

    def test_detects_question_frequency(self, analyzer):
        """Test that question frequency is detected."""
        messages = [
            "How are you?",
            "What's up?",
            "Want to hang out?",
            "Sure",
            "Ok",
        ]
        profile = analyzer.analyze_basic(messages)

        assert profile["question_frequency"] == 0.6  # 3 out of 5

    def test_detects_punctuation_patterns(self, analyzer):
        """Test that punctuation patterns are detected."""
        messages = [
            "Hello there.",
            "How are you.",
            "I'm good.",
            "Great to hear.",
        ]
        profile = analyzer.analyze_basic(messages)

        assert profile["punctuation"]["uses_periods"] is True

        exclaim_messages = [
            "That's amazing!",
            "Wow!",
            "So cool!",
            "Love it!",
        ]
        profile2 = analyzer.analyze_basic(exclaim_messages)

        assert profile2["punctuation"]["uses_exclamations"] is True
