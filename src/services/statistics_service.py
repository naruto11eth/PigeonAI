"""Statistics service for gathering and analyzing metrics."""

from datetime import datetime, timedelta, timezone
from typing import Optional

from src.storage.database import Database


class StatisticsService:
    """Service for gathering statistics and analytics."""

    def __init__(self, database: Database):
        """Initialize statistics service.

        Args:
            database: Database instance
        """
        self._db = database

    async def get_overview_stats(self) -> dict:
        """Get overview statistics.

        Returns:
            Dictionary with overview stats
        """
        msg_count = await self._db.get_message_count()
        contacts = await self._db.get_all_contacts()
        pending = await self._db.get_pending_suggestions()
        feedback = await self._db.get_feedback_stats()
        autonomous = await self._db.get_autonomous_stats(hours=24)

        # Calculate outgoing/incoming
        cursor = await self._db.conn.execute(
            "SELECT COUNT(*) as cnt FROM messages WHERE is_outgoing = 1"
        )
        row = await cursor.fetchone()
        outgoing_count = row["cnt"] if row else 0

        return {
            "total_messages": msg_count,
            "outgoing_messages": outgoing_count,
            "incoming_messages": msg_count - outgoing_count,
            "total_contacts": len(contacts),
            "active_contacts": len([c for c in contacts if c.get("last_message_at")]),
            "pending_suggestions": len(pending),
            "feedback_events": feedback.get("total", 0),
            "approval_rate": (
                feedback.get("approved", 0) / feedback.get("total", 1)
                if feedback.get("total", 0) > 0
                else 0
            ),
            "autonomous_actions_24h": autonomous.get("total_actions", 0),
            "auto_sends_24h": autonomous.get("auto_sends", 0),
        }

    async def get_sync_stats(self, days: int = 30) -> dict:
        """Get sync history statistics.

        Args:
            days: Number of days to look back

        Returns:
            Dictionary with sync stats
        """
        history = await self._db.get_sync_history(limit=100)

        # Filter by date
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        recent = [
            h for h in history
            if h.get("started_at") and datetime.fromisoformat(h["started_at"]) > cutoff
        ]

        total_syncs = len(recent)
        total_messages = sum(h.get("messages_synced", 0) for h in recent)
        total_chats = sum(h.get("chats_synced", 0) for h in recent)
        completed = len([h for h in recent if h.get("status") == "completed"])

        # Group by type
        by_type = {}
        for h in recent:
            sync_type = h.get("sync_type", "unknown")
            if sync_type not in by_type:
                by_type[sync_type] = {"count": 0, "messages": 0}
            by_type[sync_type]["count"] += 1
            by_type[sync_type]["messages"] += h.get("messages_synced", 0)

        return {
            "total_syncs": total_syncs,
            "completed_syncs": completed,
            "total_messages_synced": total_messages,
            "total_chats_synced": total_chats,
            "by_type": by_type,
            "history": recent[:15],  # Last 15 syncs
        }

    async def get_style_stats(self) -> dict:
        """Get style profile statistics.

        Returns:
            Dictionary with style visualization data
        """
        profile = await self._db.get_style_profile()
        if not profile:
            return {"error": "No style profile available"}

        # Get message length distribution
        # When encryption is active, encrypted_text length is meaningless.
        # Fall back to style profile's avg_message_length for distribution.
        length_dist = {}
        if not self._db.encryption:
            cursor = await self._db.conn.execute(
                """
                SELECT
                    CASE
                        WHEN length(encrypted_text) < 20 THEN 'very_short'
                        WHEN length(encrypted_text) < 50 THEN 'short'
                        WHEN length(encrypted_text) < 100 THEN 'medium'
                        WHEN length(encrypted_text) < 200 THEN 'long'
                        ELSE 'very_long'
                    END as length_category,
                    COUNT(*) as count
                FROM messages
                WHERE is_outgoing = 1
                GROUP BY length_category
                """
            )
            async for row in cursor:
                length_dist[row["length_category"]] = row["count"]

        # Get emoji usage
        emoji_patterns = profile.get("emoji_patterns", {})

        return {
            "avg_message_length": profile.get("avg_message_length", 0),
            "sample_count": profile.get("sample_count", 0),
            "last_updated": profile.get("last_updated"),
            "tone_analysis": profile.get("tone_analysis", {}),
            "emoji_frequency": emoji_patterns.get("frequency", 0),
            "top_emojis": emoji_patterns.get("top_emojis", []),
            "common_phrases": profile.get("common_phrases", []),
            "length_distribution": length_dist,
        }

    async def get_reply_analytics(self) -> dict:
        """Get reply generation analytics.

        Returns:
            Dictionary with reply stats
        """
        feedback = await self._db.get_feedback_stats()

        # Get confidence distribution from suggestions
        cursor = await self._db.conn.execute(
            """
            SELECT
                CASE
                    WHEN confidence < 0.5 THEN 'low'
                    WHEN confidence < 0.7 THEN 'medium'
                    WHEN confidence < 0.85 THEN 'high'
                    ELSE 'very_high'
                END as confidence_level,
                COUNT(*) as count
            FROM suggested_replies
            GROUP BY confidence_level
            """
        )
        confidence_dist = {}
        async for row in cursor:
            confidence_dist[row["confidence_level"]] = row["count"]

        # Get per-contact approval rates
        cursor = await self._db.conn.execute(
            """
            SELECT
                c.name,
                ip.total_approvals,
                ip.total_rejections,
                ip.total_edits
            FROM interaction_patterns ip
            JOIN contacts c ON ip.contact_id = c.id
            WHERE (ip.total_approvals + ip.total_rejections + ip.total_edits) > 0
            ORDER BY ip.total_approvals DESC
            LIMIT 10
            """
        )
        per_contact = []
        async for row in cursor:
            total = row["total_approvals"] + row["total_rejections"] + row["total_edits"]
            per_contact.append({
                "name": row["name"],
                "approvals": row["total_approvals"],
                "rejections": row["total_rejections"],
                "edits": row["total_edits"],
                "approval_rate": row["total_approvals"] / total if total > 0 else 0,
            })

        return {
            "total_feedback": feedback.get("total", 0),
            "approved": feedback.get("approved", 0),
            "rejected": feedback.get("rejected", 0),
            "edited": feedback.get("edited", 0),
            "manual": feedback.get("manual", 0),
            "avg_edit_distance": feedback.get("avg_edit_distance"),
            "confidence_distribution": confidence_dist,
            "per_contact_stats": per_contact,
        }

    async def get_contact_stats(self, contact_id: int) -> Optional[dict]:
        """Get detailed statistics for a specific contact.

        Args:
            contact_id: Contact ID

        Returns:
            Dictionary with contact stats
        """
        contact = await self._db.get_contact_by_id(contact_id)
        if not contact:
            return None

        patterns = await self._db.get_interaction_patterns(contact_id)
        feedback = await self._db.get_feedback_stats(contact_id)

        # Get message timeline
        cursor = await self._db.conn.execute(
            """
            SELECT
                date(sent_at) as day,
                COUNT(*) as count,
                SUM(is_outgoing) as outgoing
            FROM messages
            WHERE contact_id = ?
            GROUP BY date(sent_at)
            ORDER BY day DESC
            LIMIT 30
            """,
            (contact_id,),
        )
        timeline = []
        async for row in cursor:
            timeline.append({
                "date": row["day"],
                "total": row["count"],
                "outgoing": row["outgoing"],
                "incoming": row["count"] - row["outgoing"],
            })

        return {
            "contact": contact,
            "patterns": patterns or {},
            "feedback": feedback or {},
            "timeline": timeline,
        }

    async def get_activity_timeline(self, days: int = 7) -> list[dict]:
        """Get message activity timeline.

        Args:
            days: Number of days to look back

        Returns:
            List of daily activity records
        """
        cursor = await self._db.conn.execute(
            """
            SELECT
                date(sent_at) as day,
                COUNT(*) as total_messages,
                SUM(is_outgoing) as outgoing,
                COUNT(DISTINCT contact_id) as active_contacts
            FROM messages
            WHERE sent_at >= datetime('now', '-' || ? || ' days')
            GROUP BY date(sent_at)
            ORDER BY day DESC
            """,
            (days,),
        )

        timeline = []
        async for row in cursor:
            timeline.append({
                "date": row["day"],
                "total": row["total_messages"],
                "outgoing": row["outgoing"],
                "incoming": row["total_messages"] - row["outgoing"],
                "active_contacts": row["active_contacts"],
            })

        return timeline
