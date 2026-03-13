"""Feedback service for tracking and learning from user feedback."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from src.storage.database import Database


@dataclass
class FeedbackInsight:
    """Represents learning insights from feedback."""

    avg_message_length_delta: float  # How much user shortens/lengthens
    common_corrections: list[dict]  # Common patterns in edits
    contact_preferences: dict[int, dict]  # Per-contact preferences
    overall_approval_rate: float
    recent_examples: list[dict]  # Recent approved examples


class FeedbackService:
    """Service for tracking and analyzing feedback."""

    def __init__(self, database: Database):
        """Initialize feedback service.

        Args:
            database: Database instance
        """
        self._db = database
        self._insights_cache: Optional[FeedbackInsight] = None
        self._cache_timestamp: Optional[datetime] = None

    async def track_approval(
        self,
        suggestion_id: int,
        contact_id: int,
        was_edited: bool,
        original_text: str,
        final_text: str,
    ) -> None:
        """Track when a suggestion is approved.

        Args:
            suggestion_id: Suggestion ID
            contact_id: Contact ID
            was_edited: Whether the text was edited
            original_text: Original AI-generated text
            final_text: Final text sent
        """
        event_type = "edited" if was_edited else "approved"
        await self._db.record_feedback(
            contact_id=contact_id,
            event_type=event_type,
            original_draft=original_text,
            final_message=final_text,
        )

        # Invalidate cache
        self._insights_cache = None

    async def track_rejection(
        self,
        suggestion_id: int,
        contact_id: int,
        reason: Optional[str] = None,
    ) -> None:
        """Track when a suggestion is rejected.

        Args:
            suggestion_id: Suggestion ID
            contact_id: Contact ID
            reason: Optional rejection reason
        """
        await self._db.record_feedback(
            contact_id=contact_id,
            event_type="rejected",
        )

        # Invalidate cache
        self._insights_cache = None

    async def track_manual_reply(
        self,
        contact_id: int,
        message: str,
    ) -> None:
        """Track when user sends a manual reply.

        Args:
            contact_id: Contact ID
            message: Message text
        """
        await self._db.record_feedback(
            contact_id=contact_id,
            event_type="manual",
            final_message=message,
        )

        # Invalidate cache
        self._insights_cache = None

    async def get_learning_insights(
        self,
        contact_id: Optional[int] = None,
    ) -> FeedbackInsight:
        """Get learning insights from feedback.

        Args:
            contact_id: Optional contact ID to filter by

        Returns:
            FeedbackInsight object with learning data
        """
        # Check cache (valid for 5 minutes)
        if (
            self._insights_cache
            and self._cache_timestamp
            and (datetime.now(timezone.utc) - self._cache_timestamp).seconds < 300
            and contact_id is None
        ):
            return self._insights_cache

        # Get feedback stats
        stats = await self._db.get_feedback_stats(contact_id)

        # Calculate approval rate
        total = stats.get("total", 0)
        approval_rate = (
            (stats.get("approved", 0) + stats.get("edited", 0)) / total
            if total > 0
            else 0
        )

        # Analyze edit patterns
        cursor = await self._db.conn.execute(
            """
            SELECT original_draft, final_message, edit_distance
            FROM feedback_events
            WHERE event_type = 'edited'
            AND original_draft IS NOT NULL
            AND final_message IS NOT NULL
            ORDER BY created_at DESC
            LIMIT 50
            """
        )

        edits = []
        total_length_delta = 0
        edit_count = 0

        async for row in cursor:
            original = self._db._decrypt(row["original_draft"]) if row["original_draft"] else ""
            final = self._db._decrypt(row["final_message"]) if row["final_message"] else ""

            if original and final:
                length_delta = len(final) - len(original)
                total_length_delta += length_delta
                edit_count += 1

                edits.append({
                    "original": original,
                    "final": final,
                    "edit_distance": row["edit_distance"],
                    "length_delta": length_delta,
                })

        avg_length_delta = total_length_delta / edit_count if edit_count > 0 else 0

        # Analyze common corrections
        common_corrections = self._analyze_corrections(edits)

        # Get per-contact preferences
        contact_prefs = await self._get_contact_preferences()

        # Get recent approved examples
        recent_examples = await self._get_recent_examples()

        insight = FeedbackInsight(
            avg_message_length_delta=avg_length_delta,
            common_corrections=common_corrections,
            contact_preferences=contact_prefs,
            overall_approval_rate=approval_rate,
            recent_examples=recent_examples,
        )

        # Cache if global query
        if contact_id is None:
            self._insights_cache = insight
            self._cache_timestamp = datetime.now(timezone.utc)

        return insight

    def _analyze_corrections(self, edits: list[dict]) -> list[dict]:
        """Analyze common correction patterns.

        Args:
            edits: List of edit records

        Returns:
            List of common correction patterns
        """
        corrections = []

        # Analyze length changes
        shortened = sum(1 for e in edits if e["length_delta"] < -5)
        lengthened = sum(1 for e in edits if e["length_delta"] > 5)

        if shortened > len(edits) * 0.6:
            corrections.append({
                "type": "length",
                "direction": "shorter",
                "message": "User often shortens replies",
            })
        elif lengthened > len(edits) * 0.6:
            corrections.append({
                "type": "length",
                "direction": "longer",
                "message": "User often expands replies",
            })

        # Look for punctuation changes
        removed_periods = sum(
            1 for e in edits
            if e["original"].rstrip().endswith(".") and not e["final"].rstrip().endswith(".")
        )
        if removed_periods > len(edits) * 0.4:
            corrections.append({
                "type": "punctuation",
                "pattern": "no_periods",
                "message": "User removes periods at end",
            })

        # Look for capitalization changes
        lowercased = sum(
            1 for e in edits
            if e["original"][0:1].isupper() and e["final"][0:1].islower()
        )
        if lowercased > len(edits) * 0.4:
            corrections.append({
                "type": "capitalization",
                "pattern": "lowercase",
                "message": "User prefers lowercase starts",
            })

        return corrections

    async def _get_contact_preferences(self) -> dict[int, dict]:
        """Get per-contact preferences.

        Returns:
            Dictionary mapping contact_id to preferences
        """
        cursor = await self._db.conn.execute(
            """
            SELECT
                contact_id,
                COUNT(*) as total,
                SUM(CASE WHEN event_type = 'approved' THEN 1 ELSE 0 END) as approved,
                SUM(CASE WHEN event_type = 'edited' THEN 1 ELSE 0 END) as edited,
                SUM(CASE WHEN event_type = 'rejected' THEN 1 ELSE 0 END) as rejected,
                AVG(edit_distance) as avg_edit_distance
            FROM feedback_events
            WHERE contact_id IS NOT NULL
            GROUP BY contact_id
            HAVING total >= 3
            """
        )

        preferences = {}
        async for row in cursor:
            total = row["total"]
            preferences[row["contact_id"]] = {
                "total_events": total,
                "approval_rate": (row["approved"] + row["edited"]) / total,
                "edit_rate": row["edited"] / total,
                "rejection_rate": row["rejected"] / total,
                "avg_edit_distance": row["avg_edit_distance"],
            }

        return preferences

    async def _get_recent_examples(self, limit: int = 10) -> list[dict]:
        """Get recent approved/edited examples.

        Args:
            limit: Maximum examples to return

        Returns:
            List of recent examples
        """
        cursor = await self._db.conn.execute(
            """
            SELECT fe.*, c.name as contact_name
            FROM feedback_events fe
            LEFT JOIN contacts c ON fe.contact_id = c.id
            WHERE fe.event_type IN ('approved', 'edited')
            AND fe.final_message IS NOT NULL
            ORDER BY fe.created_at DESC
            LIMIT ?
            """,
            (limit,),
        )

        examples = []
        async for row in cursor:
            final_msg = self._db._decrypt(row["final_message"]) if row["final_message"] else ""
            examples.append({
                "contact_name": row["contact_name"],
                "final_message": final_msg,
                "event_type": row["event_type"],
                "created_at": row["created_at"],
            })

        return examples

    def generate_feedback_prompt(self, insights: FeedbackInsight) -> str:
        """Generate prompt additions based on feedback insights.

        Args:
            insights: Learning insights

        Returns:
            Prompt text to add to system prompt
        """
        lines = ["=== LEARNED CORRECTIONS ==="]

        # Add length preference
        if insights.avg_message_length_delta < -10:
            lines.append("- Keep replies shorter than suggested")
        elif insights.avg_message_length_delta > 10:
            lines.append("- Replies can be longer and more detailed")

        # Add correction patterns
        for correction in insights.common_corrections:
            lines.append(f"- {correction['message']}")

        # Add recent examples
        if insights.recent_examples:
            lines.append("\n=== RECENT APPROVED REPLIES ===")
            for example in insights.recent_examples[:5]:
                contact = example.get("contact_name", "Someone")
                msg = example.get("final_message", "")[:80]
                lines.append(f"To {contact}: \"{msg}\"")

        return "\n".join(lines)
