"""Continuous learning system for improving reply generation."""

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

from src.ai.local_llm import OllamaClient
from src.ai.style_analyzer import StyleAnalyzer
from src.storage.database import Database


@dataclass
class LearningExample:
    """Represents a learning example from user behavior."""

    context: str  # Message received
    user_reply: str  # How user actually replied
    ai_suggestion: Optional[str] = None  # What AI suggested (if any)
    was_approved: bool = False
    was_edited: bool = False
    contact_name: Optional[str] = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class ContinuousLearner:
    """Manages continuous learning from user behavior."""

    def __init__(
        self,
        llm: OllamaClient,
        db: Database,
        style_analyzer: StyleAnalyzer,
        max_examples: int = 100,
    ):
        """Initialize continuous learner.

        Args:
            llm: Ollama client for analysis
            db: Database instance
            style_analyzer: Style analyzer instance
            max_examples: Maximum examples to keep in memory
        """
        self._llm = llm
        self._db = db
        self._style_analyzer = style_analyzer
        self._learning_examples: deque[LearningExample] = deque(maxlen=max_examples)

        # Cached enhanced profile
        self._enhanced_profile: Optional[dict] = None
        self._profile_timestamp: Optional[datetime] = None

        # Learning insights
        self._learned_patterns: list[str] = []

    async def add_example(
        self,
        context: str,
        user_reply: str,
        ai_suggestion: Optional[str] = None,
        contact_name: Optional[str] = None,
    ) -> None:
        """Add a learning example.

        Args:
            context: Original message/context
            user_reply: User's actual reply
            ai_suggestion: AI's suggestion (if any)
            contact_name: Name of contact
        """
        was_edited = ai_suggestion is not None and ai_suggestion != user_reply
        was_approved = ai_suggestion is not None and ai_suggestion == user_reply

        example = LearningExample(
            context=context,
            user_reply=user_reply,
            ai_suggestion=ai_suggestion,
            was_approved=was_approved,
            was_edited=was_edited,
            contact_name=contact_name,
        )

        self._learning_examples.append(example)

        # Invalidate cached profile
        self._enhanced_profile = None

    async def get_enhanced_prompt(
        self,
        style_profile: dict,
        contact_id: Optional[int] = None,
    ) -> str:
        """Get enhanced system prompt with learning data.

        Args:
            style_profile: Base style profile
            contact_id: Optional contact ID for contact-specific learning

        Returns:
            Enhanced prompt string
        """
        parts = ["=== STYLE PROFILE ==="]

        # Basic style analysis
        if not self._style_analyzer:
            return ""
        style_summary = self._style_analyzer.summarize_style(style_profile)
        parts.append(style_summary)

        # Recent examples
        recent_examples = self._get_recent_examples(contact_id)
        if recent_examples:
            parts.append("\n=== RECENT EXAMPLES (How you actually write) ===")
            for ex in recent_examples[:5]:
                context = ex.context[:50] if len(ex.context) > 50 else ex.context
                reply = ex.user_reply[:60] if len(ex.user_reply) > 60 else ex.user_reply
                parts.append(f'Message: "{context}"')
                parts.append(f'Your reply: "{reply}"\n')

        # Learned corrections
        if self._learned_patterns:
            parts.append("=== LEARNED CORRECTIONS ===")
            for pattern in self._learned_patterns[:5]:
                parts.append(f"- {pattern}")

        # Contact-specific notes
        if contact_id:
            contact_notes = await self._get_contact_specific_notes(contact_id)
            if contact_notes:
                parts.append(f"\n=== CONTACT-SPECIFIC ===\n{contact_notes}")

        return "\n".join(parts)

    def _get_recent_examples(
        self,
        contact_id: Optional[int] = None,
        limit: int = 10,
    ) -> list[LearningExample]:
        """Get recent learning examples.

        Args:
            contact_id: Optional contact filter
            limit: Maximum examples to return

        Returns:
            List of recent examples
        """
        examples = list(self._learning_examples)

        # Sort by timestamp descending
        examples.sort(key=lambda x: x.timestamp, reverse=True)

        return examples[:limit]

    async def _get_contact_specific_notes(
        self,
        contact_id: int,
    ) -> Optional[str]:
        """Get contact-specific learning notes.

        Args:
            contact_id: Contact ID

        Returns:
            Contact-specific notes or None
        """
        # Get interaction patterns
        patterns = await self._db.get_interaction_patterns(contact_id)
        if not patterns:
            return None

        notes = []

        # Check if this is a high-engagement contact
        if patterns.get("reply_rate", 0) > 0.8:
            notes.append("This is someone you message frequently and always reply to.")

        # Check approval/rejection ratio
        approvals = patterns.get("total_approvals", 0)
        rejections = patterns.get("total_rejections", 0)
        total = approvals + rejections

        if total > 5:
            if rejections > approvals * 2:
                notes.append("You often reject AI suggestions for this contact - be more careful.")
            elif approvals > rejections * 3:
                notes.append("AI suggestions work well for this contact.")

        return "\n".join(notes) if notes else None

    async def refresh_style_profile(self) -> dict:
        """Refresh the style profile from stored messages.

        Returns:
            Updated style profile
        """
        # Get recent outgoing messages
        messages = await self._db.get_my_messages_for_style(limit=200)

        if not self._style_analyzer:
            return {}

        if len(messages) < 20:
            return self._style_analyzer._empty_profile()

        # Analyze with LLM
        profile = await self._style_analyzer.analyze_with_llm(messages)

        # Save to database
        await self._db.save_style_profile(
            tone_analysis=profile.get("tone_analysis", {}),
            common_phrases=profile.get("common_words", []),
            emoji_patterns=profile.get("emoji_patterns", {}),
            avg_message_length=int(profile.get("avg_message_length", 0)),
            sample_count=len(messages),
        )

        self._enhanced_profile = profile
        self._profile_timestamp = datetime.now(timezone.utc)

        return profile

    async def analyze_corrections(self) -> list[str]:
        """Analyze user corrections to learn patterns.

        Returns:
            List of learned patterns
        """
        # Get edited feedback events
        cursor = await self._db.conn.execute(
            """
            SELECT original_draft, final_message
            FROM feedback_events
            WHERE event_type = 'edited'
            AND original_draft IS NOT NULL
            AND final_message IS NOT NULL
            ORDER BY created_at DESC
            LIMIT 50
            """
        )

        edits = []
        async for row in cursor:
            original = self._db._decrypt(row["original_draft"]) if row["original_draft"] else ""
            final = self._db._decrypt(row["final_message"]) if row["final_message"] else ""
            if original and final:
                edits.append((original, final))

        if len(edits) < 5:
            return []

        # Analyze patterns using LLM
        prompt = "Analyze these corrections to identify patterns in what the user changes:\n\n"
        for i, (orig, final) in enumerate(edits[:10], 1):
            prompt += f"{i}. Original: \"{orig[:80]}\"\n   Changed to: \"{final[:80]}\"\n\n"

        prompt += """
List 3-5 specific patterns you notice (e.g., "Shortens replies", "Removes periods", "Uses lowercase").
Output ONLY the patterns as a bullet list, nothing else."""

        try:
            response = await self._llm.generate(
                prompt=prompt,
                system="You are analyzing text editing patterns. Be specific and concise.",
                temperature=0.3,
                max_tokens=200,
            )

            # Parse patterns from response
            patterns = []
            for line in response.strip().split("\n"):
                line = line.strip()
                if line.startswith("-") or line.startswith("•"):
                    patterns.append(line[1:].strip())
                elif line and not line[0].isdigit():
                    patterns.append(line)

            self._learned_patterns = patterns[:5]
            return self._learned_patterns

        except Exception:
            return []

    def export_training_data(self) -> list[dict]:
        """Export learning examples as training data.

        Returns:
            List of training data dictionaries
        """
        data = []
        for example in self._learning_examples:
            data.append({
                "context": example.context,
                "response": example.user_reply,
                "ai_suggestion": example.ai_suggestion,
                "was_approved": example.was_approved,
                "was_edited": example.was_edited,
                "contact": example.contact_name,
                "timestamp": example.timestamp.isoformat(),
            })
        return data

    async def get_learning_summary(self) -> dict:
        """Get summary of learning data.

        Returns:
            Summary dictionary
        """
        examples = list(self._learning_examples)

        approved = sum(1 for e in examples if e.was_approved)
        edited = sum(1 for e in examples if e.was_edited)
        rejected = len(examples) - approved - edited

        # Calculate average response length
        avg_length = 0
        if examples:
            avg_length = sum(len(e.user_reply) for e in examples) / len(examples)

        return {
            "total_examples": len(examples),
            "approved": approved,
            "edited": edited,
            "rejected": rejected,
            "learned_patterns": self._learned_patterns,
            "avg_response_length": avg_length,
            "profile_age": (
                (datetime.now(timezone.utc) - self._profile_timestamp).total_seconds() / 3600
                if self._profile_timestamp
                else None
            ),
        }

    def should_refresh_profile(self) -> bool:
        """Check if style profile should be refreshed.

        Returns:
            True if refresh is needed
        """
        if not self._profile_timestamp:
            return True

        # Refresh if older than 24 hours
        age = datetime.now(timezone.utc) - self._profile_timestamp
        return age > timedelta(hours=24)
