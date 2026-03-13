"""Suggestion service for generating and managing reply suggestions."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional, Callable, Awaitable

from src.ai.reply_generator import ReplyGenerator
from src.storage.database import Database


@dataclass
class Suggestion:
    """Represents a reply suggestion."""

    id: Optional[int]
    message_id: int
    contact_id: int
    contact_name: str
    telegram_id: str
    original_message: str
    draft_text: str
    confidence: float
    status: str = "pending"
    created_at: Optional[str] = None

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "message_id": self.message_id,
            "contact_id": self.contact_id,
            "contact_name": self.contact_name,
            "telegram_id": self.telegram_id,
            "original_message": self.original_message,
            "draft_text": self.draft_text,
            "confidence": self.confidence,
            "status": self.status,
            "created_at": self.created_at,
        }


class SuggestionService:
    """Manages reply suggestions workflow."""

    def __init__(
        self,
        database: Database,
        reply_generator: ReplyGenerator,
        auto_send_threshold: float = 0.92,
    ):
        """Initialize suggestion service.

        Args:
            database: Database instance
            reply_generator: Reply generator instance
            auto_send_threshold: Confidence threshold for auto-sending
        """
        self._db = database
        self._generator = reply_generator
        self._auto_send_threshold = auto_send_threshold

        # Callbacks for notifications
        self._on_suggestion_callback: Optional[Callable[[Suggestion], Awaitable[None]]] = None
        self._on_auto_send_callback: Optional[Callable[[Suggestion], Awaitable[bool]]] = None

    def set_callbacks(
        self,
        on_suggestion: Optional[Callable[[Suggestion], Awaitable[None]]] = None,
        on_auto_send: Optional[Callable[[Suggestion], Awaitable[bool]]] = None,
    ) -> None:
        """Set notification callbacks.

        Args:
            on_suggestion: Called when new suggestion is created
            on_auto_send: Called when suggestion should be auto-sent (returns success)
        """
        self._on_suggestion_callback = on_suggestion
        self._on_auto_send_callback = on_auto_send

    async def generate_suggestion(
        self,
        message: dict,
        contact: dict,
        conversation: list[dict],
        style_profile: dict,
    ) -> Optional[Suggestion]:
        """Generate a reply suggestion for a message.

        Args:
            message: Incoming message dictionary
            contact: Contact dictionary
            conversation: Recent conversation history
            style_profile: User's style profile

        Returns:
            Suggestion object if generated, None otherwise
        """
        # Check if auto-reply is appropriate
        should_reply, reason = await self._generator.should_auto_reply(
            message,
            style_profile,
        )

        if not should_reply:
            return None

        # Generate reply
        draft_text, confidence = await self._generator.generate_reply(
            conversation=conversation,
            style_profile=style_profile,
            sender_name=message.get("sender_name"),
        )

        if not draft_text:
            return None

        suggestion = Suggestion(
            id=None,
            message_id=message.get("db_id") or message.get("id"),
            contact_id=contact.get("id"),
            contact_name=contact.get("name", "Unknown"),
            telegram_id=contact.get("telegram_id", ""),
            original_message=message.get("text", ""),
            draft_text=draft_text,
            confidence=confidence,
            status="pending",
            created_at=datetime.now(timezone.utc).isoformat(),
        )

        return suggestion

    async def store_suggestion(self, suggestion: Suggestion) -> int:
        """Store a suggestion in the database.

        Args:
            suggestion: Suggestion to store

        Returns:
            Suggestion ID
        """
        suggestion_id = await self._db.store_suggestion(
            message_id=suggestion.message_id,
            contact_id=suggestion.contact_id,
            draft_text=suggestion.draft_text,
            confidence=suggestion.confidence,
        )
        suggestion.id = suggestion_id
        return suggestion_id

    async def process_suggestion(
        self,
        suggestion: Suggestion,
    ) -> tuple[bool, str]:
        """Process a suggestion (auto-send if high confidence, else queue).

        Args:
            suggestion: Suggestion to process

        Returns:
            Tuple of (was_auto_sent, status)
        """
        # Store the suggestion
        await self.store_suggestion(suggestion)

        # Check if should auto-send
        if suggestion.confidence >= self._auto_send_threshold:
            if self._on_auto_send_callback:
                success = await self._on_auto_send_callback(suggestion)
                if success:
                    await self.update_status(suggestion.id, "sent")
                    return True, "auto_sent"

            return False, "pending"

        # Notify about new suggestion
        if self._on_suggestion_callback:
            await self._on_suggestion_callback(suggestion)

        return False, "pending"

    async def get_pending_suggestions(self) -> list[Suggestion]:
        """Get all pending suggestions.

        Returns:
            List of pending suggestions
        """
        rows = await self._db.get_pending_suggestions()
        suggestions = []
        for row in rows:
            suggestions.append(Suggestion(
                id=row.get("id"),
                message_id=row.get("message_id"),
                contact_id=row.get("contact_id"),
                contact_name=row.get("contact_name", "Unknown"),
                telegram_id=row.get("telegram_id", ""),
                original_message=row.get("original_message", ""),
                draft_text=row.get("draft_text", ""),
                confidence=row.get("confidence", 0),
                status=row.get("status", "pending"),
                created_at=row.get("created_at"),
            ))
        return suggestions

    async def get_suggestion_by_id(self, suggestion_id: int) -> Optional[Suggestion]:
        """Get a suggestion by ID.

        Args:
            suggestion_id: Suggestion ID

        Returns:
            Suggestion or None
        """
        row = await self._db.get_suggestion_by_id(suggestion_id)
        if not row:
            return None

        return Suggestion(
            id=row.get("id"),
            message_id=row.get("message_id"),
            contact_id=row.get("contact_id"),
            contact_name=row.get("contact_name", "Unknown"),
            telegram_id=row.get("telegram_id", ""),
            original_message=row.get("original_message", ""),
            draft_text=row.get("draft_text", ""),
            confidence=row.get("confidence", 0),
            status=row.get("status", "pending"),
            created_at=row.get("created_at"),
        )

    async def update_status(
        self,
        suggestion_id: int,
        status: str,
    ) -> None:
        """Update suggestion status.

        Args:
            suggestion_id: Suggestion ID
            status: New status
        """
        await self._db.update_suggestion_status(suggestion_id, status)

    async def approve_suggestion(self, suggestion_id: int) -> Optional[Suggestion]:
        """Approve a suggestion for sending.

        Args:
            suggestion_id: Suggestion ID

        Returns:
            Suggestion if found, None otherwise
        """
        suggestion = await self.get_suggestion_by_id(suggestion_id)
        if not suggestion:
            return None

        await self.update_status(suggestion_id, "approved")

        # Track feedback
        await self._db.record_feedback(
            contact_id=suggestion.contact_id,
            event_type="approved",
            original_draft=suggestion.draft_text,
            final_message=suggestion.draft_text,
        )

        return suggestion

    async def reject_suggestion(
        self,
        suggestion_id: int,
        reason: Optional[str] = None,
    ) -> bool:
        """Reject a suggestion.

        Args:
            suggestion_id: Suggestion ID
            reason: Optional rejection reason

        Returns:
            True if successful
        """
        suggestion = await self.get_suggestion_by_id(suggestion_id)
        if not suggestion:
            return False

        await self.update_status(suggestion_id, "rejected")

        # Track feedback
        await self._db.record_feedback(
            contact_id=suggestion.contact_id,
            event_type="rejected",
            original_draft=suggestion.draft_text,
        )

        return True

    async def edit_suggestion(
        self,
        suggestion_id: int,
        new_text: str,
    ) -> Optional[Suggestion]:
        """Edit a suggestion's text.

        Args:
            suggestion_id: Suggestion ID
            new_text: New draft text

        Returns:
            Updated suggestion if found
        """
        suggestion = await self.get_suggestion_by_id(suggestion_id)
        if not suggestion:
            return None

        original_draft = suggestion.draft_text
        suggestion.draft_text = new_text

        # Persist new draft text to database
        await self._db.conn.execute(
            "UPDATE suggested_replies SET draft_text = ? WHERE id = ?",
            (self._db._encrypt(new_text), suggestion_id),
        )

        await self.update_status(suggestion_id, "edited")

        # Track feedback with edit
        await self._db.record_feedback(
            contact_id=suggestion.contact_id,
            event_type="edited",
            original_draft=original_draft,
            final_message=new_text,
        )

        return suggestion

    async def get_suggestion_stats(self) -> dict:
        """Get suggestion statistics.

        Returns:
            Statistics dictionary
        """
        suggestions = await self._db.get_pending_suggestions()
        feedback = await self._db.get_feedback_stats()

        return {
            "pending_count": len(suggestions),
            "total_feedback": feedback.get("total", 0),
            "approval_rate": (
                feedback.get("approved", 0) / feedback.get("total", 1)
                if feedback.get("total", 0) > 0
                else 0
            ),
            "rejection_rate": (
                feedback.get("rejected", 0) / feedback.get("total", 1)
                if feedback.get("total", 0) > 0
                else 0
            ),
            "edit_rate": (
                feedback.get("edited", 0) / feedback.get("total", 1)
                if feedback.get("total", 0) > 0
                else 0
            ),
            "avg_edit_distance": feedback.get("avg_edit_distance"),
        }
