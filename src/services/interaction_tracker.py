"""Interaction tracker for recording and analyzing interaction patterns."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from src.storage.database import Database


@dataclass
class InteractionPriority:
    """Represents interaction priority for a contact."""

    contact_id: int
    contact_name: str
    telegram_id: str
    messages_received: int
    messages_sent: int
    reply_rate: float
    avg_response_time: float
    priority_score: float


class InteractionTracker:
    """Tracks interaction patterns and priorities."""

    def __init__(self, database: Database):
        """Initialize interaction tracker.

        Args:
            database: Database instance
        """
        self._db = database
        self._last_message_times: dict[int, datetime] = {}

    async def record_message_received(
        self,
        contact_id: int,
    ) -> None:
        """Record that a message was received from a contact.

        Args:
            contact_id: Contact ID
        """
        self._last_message_times[contact_id] = datetime.now(timezone.utc)
        await self._db.update_interaction_patterns(
            contact_id=contact_id,
            message_received=True,
        )

    async def record_reply_sent(
        self,
        contact_id: int,
        response_time: Optional[float] = None,
    ) -> None:
        """Record that a reply was sent to a contact.

        Args:
            contact_id: Contact ID
            response_time: Time in seconds to respond (if known)
        """
        # Calculate response time if we have the last message time
        if response_time is None and contact_id in self._last_message_times:
            delta = datetime.now(timezone.utc) - self._last_message_times[contact_id]
            response_time = delta.total_seconds()

        await self._db.update_interaction_patterns(
            contact_id=contact_id,
            message_sent=True,
            response_time=response_time,
        )

        # Clear the tracked time
        if contact_id in self._last_message_times:
            del self._last_message_times[contact_id]

    async def get_reply_priorities(self) -> list[InteractionPriority]:
        """Get contacts prioritized by interaction patterns.

        Returns:
            List of InteractionPriority objects sorted by priority
        """
        top = await self._db.get_top_interactions(limit=50)

        priorities = []
        for row in top:
            # Calculate priority score
            # Higher priority for: high reply rate, more messages, consistent engagement
            reply_rate = row.get("reply_rate", 0) or 0
            messages = row.get("messages_received", 0)

            # Normalize and combine factors
            msg_factor = min(messages / 100, 1.0)  # Cap at 100 messages
            rate_factor = reply_rate

            priority_score = (msg_factor * 0.3) + (rate_factor * 0.7)

            priorities.append(InteractionPriority(
                contact_id=row["contact_id"],
                contact_name=row.get("name", "Unknown"),
                telegram_id=row.get("telegram_id", ""),
                messages_received=row.get("messages_received", 0),
                messages_sent=row.get("messages_sent", 0),
                reply_rate=reply_rate,
                avg_response_time=row.get("avg_response_time", 0) or 0,
                priority_score=priority_score,
            ))

        # Sort by priority score descending
        priorities.sort(key=lambda x: x.priority_score, reverse=True)
        return priorities

    async def get_contact_patterns(
        self,
        contact_id: int,
    ) -> Optional[dict]:
        """Get interaction patterns for a specific contact.

        Args:
            contact_id: Contact ID

        Returns:
            Dictionary with pattern details
        """
        patterns = await self._db.get_interaction_patterns(contact_id)
        if not patterns:
            return None

        # Calculate engagement level
        messages_received = patterns.get("messages_received", 0)
        reply_rate = patterns.get("reply_rate", 0) or 0

        if reply_rate > 0.8 and messages_received > 20:
            engagement = "high"
        elif reply_rate > 0.5 or messages_received > 10:
            engagement = "medium"
        else:
            engagement = "low"

        return {
            **patterns,
            "engagement_level": engagement,
            "total_approvals": patterns.get("total_approvals", 0),
            "total_rejections": patterns.get("total_rejections", 0),
            "total_edits": patterns.get("total_edits", 0),
        }

    async def get_response_time_analysis(self) -> dict:
        """Analyze response time patterns.

        Returns:
            Dictionary with response time analysis
        """
        cursor = await self._db.conn.execute(
            """
            SELECT
                AVG(avg_response_time) as overall_avg,
                MIN(avg_response_time) as fastest,
                MAX(avg_response_time) as slowest
            FROM interaction_patterns
            WHERE avg_response_time > 0
            """
        )
        row = await cursor.fetchone()

        # Get distribution
        cursor = await self._db.conn.execute(
            """
            SELECT
                CASE
                    WHEN avg_response_time < 60 THEN 'under_1min'
                    WHEN avg_response_time < 300 THEN '1_5min'
                    WHEN avg_response_time < 1800 THEN '5_30min'
                    WHEN avg_response_time < 3600 THEN '30min_1hr'
                    ELSE 'over_1hr'
                END as bucket,
                COUNT(*) as count
            FROM interaction_patterns
            WHERE avg_response_time > 0
            GROUP BY bucket
            """
        )

        distribution = {}
        async for dist_row in cursor:
            distribution[dist_row["bucket"]] = dist_row["count"]

        return {
            "overall_avg_seconds": row["overall_avg"] if row else 0,
            "fastest_seconds": row["fastest"] if row else 0,
            "slowest_seconds": row["slowest"] if row else 0,
            "distribution": distribution,
        }

    async def get_engagement_summary(self) -> dict:
        """Get overall engagement summary.

        Returns:
            Dictionary with engagement metrics
        """
        cursor = await self._db.conn.execute(
            """
            SELECT
                COUNT(*) as total_contacts,
                SUM(messages_received) as total_received,
                SUM(messages_sent) as total_sent,
                AVG(reply_rate) as avg_reply_rate,
                SUM(CASE WHEN reply_rate > 0.8 THEN 1 ELSE 0 END) as high_engagement,
                SUM(CASE WHEN reply_rate BETWEEN 0.3 AND 0.8 THEN 1 ELSE 0 END) as medium_engagement,
                SUM(CASE WHEN reply_rate < 0.3 AND reply_rate > 0 THEN 1 ELSE 0 END) as low_engagement
            FROM interaction_patterns
            """
        )

        row = await cursor.fetchone()
        if not row:
            return {}

        return {
            "total_tracked_contacts": row["total_contacts"],
            "total_messages_received": row["total_received"],
            "total_messages_sent": row["total_sent"],
            "avg_reply_rate": row["avg_reply_rate"],
            "high_engagement_contacts": row["high_engagement"],
            "medium_engagement_contacts": row["medium_engagement"],
            "low_engagement_contacts": row["low_engagement"],
        }

    async def suggest_replies_to(self) -> list[dict]:
        """Suggest which contacts to reply to based on patterns.

        Returns:
            List of contacts that might need replies
        """
        # Find contacts with pending messages (received but not replied)
        cursor = await self._db.conn.execute(
            """
            SELECT
                c.id as contact_id,
                c.name,
                c.telegram_id,
                ip.reply_rate,
                ip.messages_received,
                ip.messages_sent,
                MAX(m.sent_at) as last_message_at
            FROM contacts c
            JOIN interaction_patterns ip ON c.id = ip.contact_id
            JOIN messages m ON c.id = m.contact_id AND m.is_outgoing = 0
            WHERE ip.reply_rate > 0.3
            GROUP BY c.id
            HAVING last_message_at > datetime('now', '-24 hours')
            ORDER BY ip.reply_rate DESC, ip.messages_received DESC
            LIMIT 10
            """
        )

        suggestions = []
        async for row in cursor:
            suggestions.append({
                "contact_id": row["contact_id"],
                "contact_name": row["name"],
                "telegram_id": row["telegram_id"],
                "reply_rate": row["reply_rate"],
                "last_message": row["last_message_at"],
                "reason": "High engagement contact with recent message",
            })

        return suggestions
