"""Autonomous service for managing autonomous reply mode."""

import asyncio
from datetime import datetime, timedelta
from typing import Optional, Callable, Awaitable

from src.config.autonomous_config import AutonomousConfig
from src.handlers.message_handler import MessageHandler
from src.services.suggestion_service import Suggestion
from src.storage.database import Database
from src.telegram.folders import FolderManager


class AutonomousService:
    """Manages autonomous reply mode with safety features."""

    def __init__(
        self,
        config: AutonomousConfig,
        handler: MessageHandler,
        database: Database,
        folder_manager: Optional[FolderManager] = None,
    ):
        """Initialize autonomous service.

        Args:
            config: Autonomous configuration
            handler: Message handler instance
            database: Database instance
            folder_manager: Optional folder manager for filtering
        """
        self._config = config
        self._handler = handler
        self._db = database
        self._folder_manager = folder_manager

        # State tracking
        self._running = False
        self._listener_task: Optional[asyncio.Task] = None
        self._processor_task: Optional[asyncio.Task] = None
        self._learner_task: Optional[asyncio.Task] = None

        # Rate limiting state
        self._sends_this_hour: list[datetime] = []
        self._last_send_time: Optional[datetime] = None

        # Callbacks
        self._on_suggestion_prompt: Optional[Callable[[Suggestion], Awaitable[str]]] = None

    @property
    def config(self) -> AutonomousConfig:
        """Get current config."""
        return self._config

    def set_config(self, config: AutonomousConfig) -> None:
        """Update configuration."""
        self._config = config

    def set_suggestion_prompt_callback(
        self,
        callback: Callable[[Suggestion], Awaitable[str]],
    ) -> None:
        """Set callback for prompting user about suggestions.

        Args:
            callback: Async function that takes a Suggestion and returns user choice
        """
        self._on_suggestion_prompt = callback

    async def start(self) -> bool:
        """Start autonomous mode.

        Returns:
            True if started successfully
        """
        if self._running:
            return False

        self._config.enabled = True
        self._running = True

        # Log start
        await self._db.log_autonomous_action(
            action_type="autonomous_start",
            details="Autonomous mode started",
        )

        # Start background tasks
        self._listener_task = asyncio.create_task(self._message_listener())
        self._processor_task = asyncio.create_task(self._suggestion_processor())
        self._learner_task = asyncio.create_task(self._learning_updater())

        return True

    async def stop(self) -> bool:
        """Stop autonomous mode.

        Returns:
            True if stopped successfully
        """
        if not self._running:
            return False

        self._config.enabled = False
        self._running = False

        # Cancel background tasks
        if self._listener_task:
            self._listener_task.cancel()
        if self._processor_task:
            self._processor_task.cancel()
        if self._learner_task:
            self._learner_task.cancel()

        # Log stop
        await self._db.log_autonomous_action(
            action_type="autonomous_stop",
            details="Autonomous mode stopped",
        )

        return True

    async def get_status(self) -> dict:
        """Get current autonomous status.

        Returns:
            Status dictionary
        """
        # Clean up old sends from tracking
        self._cleanup_send_tracking()

        stats = await self._db.get_autonomous_stats(hours=1)
        pending = await self._db.get_pending_suggestions()

        return {
            "enabled": self._config.enabled,
            "running": self._running,
            "suggest_only": self._config.suggest_only,
            "within_active_hours": self._config.is_within_active_hours(),
            "active_hours": f"{self._config.active_hours_start}:00 - {self._config.active_hours_end}:00",
            "sends_this_hour": len(self._sends_this_hour),
            "max_per_hour": self._config.max_auto_per_hour,
            "pending_suggestions": len(pending),
            "auto_sends_last_hour": stats.get("auto_sends", 0),
            "total_actions_last_hour": stats.get("total_actions", 0),
            "confidence_threshold": self._config.min_confidence_for_auto,
        }

    async def _message_listener(self) -> None:
        """Background task for listening to messages."""
        while self._running:
            try:
                # The actual listening is done by the handler
                # This task monitors for new messages from monitored folders
                if self._folder_manager:
                    monitored = await self._folder_manager.get_monitored_folders()
                    if monitored:
                        # Just check periodically, actual handling is via handler
                        await asyncio.sleep(5)
                    else:
                        await asyncio.sleep(30)  # Check less often if no folders
                else:
                    await asyncio.sleep(10)

            except asyncio.CancelledError:
                break
            except Exception as e:
                await self._db.log_autonomous_action(
                    action_type="listener_error",
                    details=str(e)[:200],
                    success=False,
                )
                await asyncio.sleep(30)

    async def _suggestion_processor(self) -> None:
        """Background task for processing pending suggestions."""
        while self._running:
            try:
                # Get pending suggestions
                pending = await self._handler.suggestion_service.get_pending_suggestions()

                for suggestion in pending:
                    if not self._running:
                        break

                    # Atomically claim the suggestion to prevent double-processing
                    claimed = await self._db.conn.execute(
                        "UPDATE suggested_replies SET status = 'processing' WHERE id = ? AND status = 'pending'",
                        (suggestion.id,),
                    )
                    if claimed.rowcount == 0:
                        continue  # Already claimed by another processor

                    await self._db._commit()
                    await self._process_single_suggestion(suggestion)

                # Wait before checking again
                await asyncio.sleep(2)

            except asyncio.CancelledError:
                break
            except Exception as e:
                await self._db.log_autonomous_action(
                    action_type="processor_error",
                    details=str(e)[:200],
                    success=False,
                )
                await asyncio.sleep(30)

    async def _process_single_suggestion(self, suggestion: Suggestion) -> None:
        """Process a single suggestion.

        Args:
            suggestion: Suggestion to process
        """
        # Check safety conditions
        should_auto, reason = self._config.should_auto_send(
            suggestion.confidence,
            suggestion.telegram_id,
        )

        # Check rate limits
        if should_auto and not self._can_send_now():
            should_auto = False
            reason = "Rate limit exceeded"

        # Check if it's a group (require approval)
        contact = await self._db.get_contact(suggestion.telegram_id)
        if contact and contact.get("is_group") and self._config.require_approval_for_groups:
            should_auto = False
            reason = "Group message requires approval"

        # Check if new contact
        if contact:
            patterns = await self._db.get_interaction_patterns(contact["id"])
            if (
                patterns
                and patterns.get("messages_received", 0) < 5
                and self._config.require_approval_for_new_contacts
            ):
                should_auto = False
                reason = "New contact requires approval"

        if should_auto:
            # Auto-send
            success = await self._auto_send_suggestion(suggestion)
            if success:
                self._record_send()
        else:
            # Prompt user if callback is set
            if self._on_suggestion_prompt and self._config.notification_mode == "terminal_prompt":
                try:
                    choice = await asyncio.wait_for(
                        self._on_suggestion_prompt(suggestion),
                        timeout=300,  # 5 minute timeout
                    )
                    await self._handle_user_choice(suggestion, choice)
                except asyncio.TimeoutError:
                    # Mark as skipped
                    await self._handler.suggestion_service.update_status(
                        suggestion.id,
                        "timeout",
                    )

    async def _auto_send_suggestion(self, suggestion: Suggestion) -> bool:
        """Auto-send a suggestion.

        Args:
            suggestion: Suggestion to send

        Returns:
            True if sent successfully
        """
        try:
            # Send the message
            chat_id = int(suggestion.telegram_id)
            await self._handler.telegram.send_message(
                chat_id=chat_id,
                text=suggestion.draft_text,
            )

            # Update status
            await self._handler.suggestion_service.update_status(suggestion.id, "sent")

            # Log action
            await self._db.log_autonomous_action(
                action_type="auto_send",
                contact_id=suggestion.contact_id,
                suggestion_id=suggestion.id,
                details=f"Auto-sent with {suggestion.confidence:.0%} confidence",
            )

            # Record feedback
            await self._db.record_feedback(
                contact_id=suggestion.contact_id,
                event_type="approved",
                original_draft=suggestion.draft_text,
                final_message=suggestion.draft_text,
            )

            return True

        except Exception as e:
            await self._db.log_autonomous_action(
                action_type="auto_send",
                contact_id=suggestion.contact_id,
                suggestion_id=suggestion.id,
                details=f"Failed: {str(e)[:100]}",
                success=False,
            )
            return False

    async def _handle_user_choice(self, suggestion: Suggestion, choice: str) -> None:
        """Handle user's choice for a suggestion.

        Args:
            suggestion: The suggestion
            choice: User's choice ('a', 'e', 'r', 'i')
        """
        if choice == "a":
            # Approve and send
            await self._auto_send_suggestion(suggestion)

        elif choice == "r":
            # Reject
            await self._handler.suggestion_service.reject_suggestion(suggestion.id)

        elif choice == "i":
            # Ignore (keep pending)
            pass

        # 'e' for edit is handled by the caller

    async def _learning_updater(self) -> None:
        """Background task for updating learning data."""
        while self._running:
            try:
                # Update learning every hour
                await asyncio.sleep(3600)

                # This would trigger style profile refresh
                # The actual implementation depends on the continuous learner

            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(3600)

    def _can_send_now(self) -> bool:
        """Check if we can send now (rate limiting).

        Returns:
            True if sending is allowed
        """
        self._cleanup_send_tracking()

        # Check hourly limit
        if len(self._sends_this_hour) >= self._config.max_auto_per_hour:
            return False

        # Check minimum delay
        if self._last_send_time:
            elapsed = (datetime.utcnow() - self._last_send_time).total_seconds()
            if elapsed < self._config.min_delay_between_sends:
                return False

        return True

    def _record_send(self) -> None:
        """Record a send for rate limiting."""
        now = datetime.utcnow()
        self._sends_this_hour.append(now)
        self._last_send_time = now

    def _cleanup_send_tracking(self) -> None:
        """Clean up old send records."""
        cutoff = datetime.utcnow() - timedelta(hours=1)
        self._sends_this_hour = [t for t in self._sends_this_hour if t > cutoff]
