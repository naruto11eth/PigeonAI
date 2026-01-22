"""Analyze user's writing style from their messages."""

import re
from collections import Counter
from typing import Optional

from src.ai.local_llm import OllamaClient


class StyleAnalyzer:
    """Analyzes writing style from message samples."""

    # Common emoji categories
    EMOJI_PATTERN = re.compile(
        "["
        "\U0001F600-\U0001F64F"  # emoticons
        "\U0001F300-\U0001F5FF"  # symbols & pictographs
        "\U0001F680-\U0001F6FF"  # transport & map
        "\U0001F1E0-\U0001F1FF"  # flags
        "\U00002702-\U000027B0"
        "\U000024C2-\U0001F251"
        "]+",
        flags=re.UNICODE,
    )

    def __init__(self, llm_client: Optional[OllamaClient] = None):
        """Initialize style analyzer.

        Args:
            llm_client: Optional Ollama client for deep analysis
        """
        self.llm = llm_client

    def analyze_basic(self, messages: list[str]) -> dict:
        """Perform basic statistical style analysis.

        Args:
            messages: List of message texts

        Returns:
            Style profile dictionary
        """
        if not messages:
            return self._empty_profile()

        # Calculate basic metrics
        lengths = [len(m.split()) for m in messages]
        avg_length = sum(lengths) / len(lengths) if lengths else 0

        # Analyze emoji usage
        emoji_counts = Counter()
        messages_with_emoji = 0
        for msg in messages:
            emojis = self.EMOJI_PATTERN.findall(msg)
            if emojis:
                messages_with_emoji += 1
                emoji_counts.update(emojis)

        emoji_frequency = messages_with_emoji / len(messages) if messages else 0

        # Find common phrases (2-3 word combinations)
        all_words = []
        for msg in messages:
            words = msg.lower().split()
            all_words.extend(words)

        # Common single words (excluding very common ones)
        common_words = ["the", "a", "an", "is", "are", "was", "were", "i", "you", "to", "and"]
        word_freq = Counter(w for w in all_words if w not in common_words and len(w) > 2)

        # Detect punctuation patterns
        ends_with_period = sum(1 for m in messages if m.rstrip().endswith("."))
        ends_with_exclaim = sum(1 for m in messages if m.rstrip().endswith("!"))
        uses_ellipsis = sum(1 for m in messages if "..." in m)

        # Detect capitalization style
        all_caps_count = sum(1 for m in messages if m.isupper() and len(m) > 3)
        no_caps_count = sum(1 for m in messages if m.islower())

        # Analyze question frequency
        question_count = sum(1 for m in messages if "?" in m)

        # Common abbreviations
        abbreviations = ["lol", "lmao", "brb", "omg", "idk", "tbh", "ngl", "fr", "rn"]
        abbrev_usage = {
            abbr: sum(1 for m in messages if abbr in m.lower()) for abbr in abbreviations
        }
        used_abbreviations = [k for k, v in abbrev_usage.items() if v > 0]

        return {
            "avg_message_length": round(avg_length, 1),
            "emoji_patterns": {
                "frequency": round(emoji_frequency, 2),
                "top_emojis": [e for e, _ in emoji_counts.most_common(10)],
            },
            "punctuation": {
                "uses_periods": ends_with_period / len(messages) > 0.3,
                "uses_exclamations": ends_with_exclaim / len(messages) > 0.1,
                "uses_ellipsis": uses_ellipsis / len(messages) > 0.1,
            },
            "capitalization": {
                "often_lowercase": no_caps_count / len(messages) > 0.5,
                "uses_all_caps": all_caps_count / len(messages) > 0.05,
            },
            "question_frequency": round(question_count / len(messages), 2),
            "common_words": [w for w, _ in word_freq.most_common(20)],
            "abbreviations_used": used_abbreviations,
            "sample_count": len(messages),
        }

    async def analyze_with_llm(self, messages: list[str]) -> dict:
        """Use LLM for deeper style analysis.

        Args:
            messages: List of message texts

        Returns:
            Enhanced style profile
        """
        if not self.llm or not messages:
            return self.analyze_basic(messages)

        # Get basic analysis first
        basic = self.analyze_basic(messages)

        # Sample messages for LLM (avoid overwhelming context)
        sample = messages[:50] if len(messages) > 50 else messages
        sample_text = "\n---\n".join(sample)

        system_prompt = """You are a writing style analyst. Analyze the given messages and describe the writing style.
Focus on:
1. Overall tone (formal/casual/playful/sarcastic/etc)
2. Sentence structure patterns
3. Vocabulary level and unique expressions
4. Communication style (direct/indirect, verbose/concise)

Return a brief, focused analysis in 2-3 sentences."""

        try:
            tone_analysis = await self.llm.generate(
                prompt=f"Analyze the writing style of these messages:\n\n{sample_text}",
                system=system_prompt,
                temperature=0.3,
                max_tokens=200,
            )

            basic["tone_analysis"] = {
                "description": tone_analysis.strip(),
                "analyzed_by": "llm",
            }
        except Exception as e:
            basic["tone_analysis"] = {
                "description": "Unable to analyze tone",
                "error": str(e),
                "analyzed_by": "fallback",
            }

        return basic

    def summarize_style(self, profile: dict) -> str:
        """Create a human-readable summary of the style profile.

        Args:
            profile: Style profile dictionary

        Returns:
            Summary string for use in prompts
        """
        parts = []

        # Length
        avg_len = profile.get("avg_message_length", 0)
        if avg_len < 5:
            parts.append("very short, concise messages")
        elif avg_len < 15:
            parts.append("medium-length messages")
        else:
            parts.append("longer, detailed messages")

        # Emoji
        emoji_freq = profile.get("emoji_patterns", {}).get("frequency", 0)
        if emoji_freq > 0.5:
            parts.append("frequent emoji use")
        elif emoji_freq > 0.2:
            parts.append("occasional emojis")
        else:
            parts.append("rarely uses emojis")

        # Punctuation
        punct = profile.get("punctuation", {})
        if punct.get("uses_exclamations"):
            parts.append("enthusiastic punctuation")
        if punct.get("uses_ellipsis"):
            parts.append("uses ellipsis for trailing thoughts")

        # Capitalization
        caps = profile.get("capitalization", {})
        if caps.get("often_lowercase"):
            parts.append("casual lowercase style")

        # Abbreviations
        abbrevs = profile.get("abbreviations_used", [])
        if abbrevs:
            parts.append(f"uses abbreviations like {', '.join(abbrevs[:3])}")

        # Tone
        tone = profile.get("tone_analysis", {}).get("description", "")
        if tone:
            parts.append(f"Overall: {tone}")

        return "; ".join(parts) if parts else "standard messaging style"

    def _empty_profile(self) -> dict:
        """Return empty profile structure."""
        return {
            "avg_message_length": 0,
            "emoji_patterns": {"frequency": 0, "top_emojis": []},
            "punctuation": {
                "uses_periods": False,
                "uses_exclamations": False,
                "uses_ellipsis": False,
            },
            "capitalization": {"often_lowercase": False, "uses_all_caps": False},
            "question_frequency": 0,
            "common_words": [],
            "abbreviations_used": [],
            "sample_count": 0,
        }
