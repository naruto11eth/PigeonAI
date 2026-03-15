"""Main message handler coordinating all assistant functionality."""

import asyncio
from datetime import datetime, timezone
from typing import Optional, Callable, Awaitable

from typing import Union
from src.ai.local_llm import OllamaClient

# Type alias for LLM clients
LLMClient = Union[OllamaClient, "ClaudeClient", "ClaudeOAuthClient"]

try:
    from src.ai.claude_llm import ClaudeClient
except ImportError:
    ClaudeClient = None

try:
    from src.ai.claude_oauth import ClaudeOAuthClient
except ImportError:
    ClaudeOAuthClient = None
from src.ai.style_analyzer import StyleAnalyzer
from src.ai.reply_generator import ReplyGenerator
from src.config.settings import Settings
from src.services.priority_service import PriorityScorer
from src.services.rate_limiter import RateLimiter, PerChatRateLimiter
from src.services.suggestion_service import SuggestionService, Suggestion
from src.storage.database import Database
from src.telegram.client import TelegramAssistant
from src.telegram.folders import FolderManager


class MessageHandler:
    """Coordinates message processing, prioritization, and auto-replies."""

    def __init__(
        self,
        telegram_client: TelegramAssistant,
        database: Database,
        settings: Settings,
        llm_client: Optional[LLMClient] = None,
        folder_manager: Optional[FolderManager] = None,
    ):
        """Initialize message handler.

        Args:
            telegram_client: Telegram client for sending/receiving
            database: Database for storage
            settings: Application settings
            llm_client: Optional Ollama client (created if not provided)
        """
        self.telegram = telegram_client
        self.db = database
        self.settings = settings
        self.folder_manager = folder_manager

        # Initialize LLM
        self.llm = llm_client or OllamaClient(
            model=settings.ollama_model,
            host=settings.ollama_host,
        )

        # Initialize components
        self.style_analyzer = StyleAnalyzer(self.llm)
        self.reply_generator = ReplyGenerator(self.llm, self.style_analyzer)
        self.priority_scorer = PriorityScorer()

        # Rate limiting
        global_limiter = RateLimiter(
            messages_per_minute=settings.rate_limit_messages_per_minute,
            burst_limit=settings.rate_limit_burst,
        )
        self.rate_limiter = PerChatRateLimiter(global_limiter)

        # Suggestion service
        self.suggestion_service = SuggestionService(
            database=self.db,
            reply_generator=self.reply_generator,
            auto_send_threshold=getattr(settings, "auto_send_threshold", 0.92),
        )

        # Cached style profile
        self._style_profile: Optional[dict] = None

        # Callback for UI notifications
        self._on_message_callback: Optional[Callable] = None
        self._on_reply_callback: Optional[Callable] = None
        self._on_suggestion_callback: Optional[Callable] = None

    def set_callbacks(
        self,
        on_message: Optional[Callable[[dict, dict], Awaitable[None]]] = None,
        on_reply: Optional[Callable[[dict, str, float], Awaitable[None]]] = None,
        on_suggestion: Optional[Callable[[Suggestion], Awaitable[None]]] = None,
    ) -> None:
        """Set callbacks for UI notifications.

        Args:
            on_message: Called when new message received (message, chat_info)
            on_reply: Called when reply generated (message, reply, confidence)
            on_suggestion: Called when new suggestion is created
        """
        self._on_message_callback = on_message
        self._on_reply_callback = on_reply
        self._on_suggestion_callback = on_suggestion

        # Set up suggestion service callbacks
        self.suggestion_service.set_callbacks(
            on_suggestion=on_suggestion,
            on_auto_send=self._handle_auto_send_suggestion,
        )

    async def _handle_auto_send_suggestion(self, suggestion: Suggestion) -> bool:
        """Handle auto-sending a high-confidence suggestion.

        Args:
            suggestion: Suggestion to send

        Returns:
            True if sent successfully
        """
        try:
            chat_id = int(suggestion.telegram_id)
            return await self._send_auto_reply(
                chat_id=chat_id,
                reply_text=suggestion.draft_text,
                reply_id=suggestion.id or 0,
                reply_to_msg_id=suggestion.message_id,
            )
        except Exception:
            return False

    async def initialize(self) -> None:
        """Initialize handler (load style profile, check LLM)."""
        # Load existing style profile
        self._style_profile = await self.db.get_style_profile()

        # Check if LLM is available
        if not await self.llm.is_available():
            print(f"Warning: Ollama model {self.settings.ollama_model} not available")
            print("Run: ollama pull llama3.2:3b")

    async def get_style_profile(self) -> dict:
        """Get or generate style profile.

        Returns:
            Style profile dictionary
        """
        if self._style_profile and self._style_profile.get("sample_count", 0) >= 50:
            return self._style_profile

        # Generate new profile from stored messages
        await self.update_style_profile()
        return self._style_profile or self.style_analyzer._empty_profile()

    async def update_style_profile(self) -> dict:
        """Update style profile from stored messages.

        Returns:
            Updated style profile
        """
        messages = await self.db.get_my_messages_for_style(
            limit=self.settings.min_messages_for_style * 2
        )

        if len(messages) < 10:
            # Not enough messages for meaningful analysis
            return self.style_analyzer._empty_profile()

        # Analyze style
        profile = await self.style_analyzer.analyze_with_llm(messages)

        # Save to database
        await self.db.save_style_profile(
            tone_analysis=profile.get("tone_analysis", {}),
            common_phrases=profile.get("common_words", []),
            emoji_patterns=profile.get("emoji_patterns", {}),
            avg_message_length=int(profile.get("avg_message_length", 0)),
            sample_count=len(messages),
        )

        self._style_profile = profile
        return profile

    async def handle_incoming_message(
        self,
        message: dict,
        chat_info: dict,
    ) -> Optional[tuple[str, float]]:
        """Handle an incoming message.

        Args:
            message: Message dictionary
            chat_info: Chat information dictionary

        Returns:
            Tuple of (reply, confidence) if reply generated, None otherwise
        """
        # Store contact and message
        contact_id = await self.db.upsert_contact(
            telegram_id=str(chat_info["id"]),
            name=chat_info.get("name"),
            is_group=chat_info.get("is_group", False),
            is_channel=chat_info.get("is_channel", False),
        )

        # Calculate priority
        contact = await self.db.get_contact(str(chat_info["id"]))
        priority = self.priority_scorer.calculate_priority(message, contact)

        # Store message
        msg_id = await self.db.store_message(
            telegram_msg_id=str(message["id"]),
            contact_id=contact_id,
            text=message["text"],
            is_outgoing=False,
            sent_at=message.get("date", datetime.utcnow()),
            sender_name=message.get("sender_name"),
            priority_score=priority,
        )

        # Notify callback
        if self._on_message_callback:
            await self._on_message_callback(message, chat_info)

        # Check if we should auto-reply
        if not self.settings.auto_reply_enabled:
            return None

        # Check contact settings (muted contacts)
        if contact and not contact.get("auto_reply_enabled", True):
            return None

        # Check if chat is in a monitored folder (if folder monitoring is enabled)
        if self.folder_manager:
            monitored_folders = await self.db.get_monitored_folders()
            if monitored_folders:  # Only filter if user has set up monitored folders
                is_monitored = await self.folder_manager.is_dialog_monitored(chat_info["id"])
                if not is_monitored:
                    return None  # Skip chats not in monitored folders

        # Get conversation context
        conversation = await self.db.get_recent_conversation(
            contact_id,
            limit=self.settings.style_context_window,
        )

        # Add db_id to message for suggestion service
        message["db_id"] = msg_id

        # Generate suggestion using the suggestion service
        suggestion = await self.suggestion_service.generate_suggestion(
            message=message,
            contact=contact,
            conversation=conversation,
            style_profile=await self.get_style_profile(),
        )

        if not suggestion:
            return None

        # Notify callback about reply generation
        if self._on_reply_callback:
            await self._on_reply_callback(message, suggestion.draft_text, suggestion.confidence)

        # Process the suggestion (auto-send if high confidence, else queue)
        was_auto_sent, status = await self.suggestion_service.process_suggestion(suggestion)

        # Also store in legacy replies table for backward compatibility
        threshold = contact.get("confidence_threshold") or self.settings.confidence_threshold
        reply_status = "sent" if was_auto_sent else ("draft" if suggestion.confidence < threshold else "pending_send")

        await self.db.store_reply(
            message_id=msg_id,
            draft=suggestion.draft_text,
            confidence=suggestion.confidence,
            status=reply_status,
        )

        if was_auto_sent:
            # Log autonomous action
            await self.db.log_autonomous_action(
                action_type="auto_send",
                contact_id=contact_id,
                suggestion_id=suggestion.id,
                details=f"Auto-sent with {suggestion.confidence:.0%} confidence",
            )

        return suggestion.draft_text, suggestion.confidence

    async def _send_auto_reply(
        self,
        chat_id: int,
        reply_text: str,
        reply_id: int,
        reply_to_msg_id: Optional[int] = None,
    ) -> bool:
        """Send an auto-reply with rate limiting.

        Args:
            chat_id: Telegram chat ID
            reply_text: Text to send
            reply_id: Database reply ID
            reply_to_msg_id: Optional message ID to reply to

        Returns:
            True if sent successfully
        """
        try:
            # Wait for rate limiter
            await self.rate_limiter.wait_and_acquire_for_chat(chat_id)

            # Send message
            await self.telegram.send_message(
                chat_id=chat_id,
                text=reply_text,
                reply_to=reply_to_msg_id,
            )

            # Update reply status
            await self.db.update_reply_status(
                reply_id=reply_id,
                status="sent",
                sent_at=datetime.utcnow(),
            )

            return True

        except Exception as e:
            # Check for FloodWait
            if "flood" in str(e).lower():
                import re
                match = re.search(r"(\d+)", str(e))
                if match:
                    wait_seconds = int(match.group(1))
                    await self.rate_limiter.global_limiter.handle_flood_wait(wait_seconds)
            return False

    async def send_pending_reply(self, reply_id: int) -> bool:
        """Send a pending/draft reply.

        Args:
            reply_id: Reply ID in database

        Returns:
            True if sent successfully
        """
        # Get reply details
        replies = await self.db.get_pending_replies()
        reply = next((r for r in replies if r["id"] == reply_id), None)

        if not reply:
            return False

        contact = await self.db.get_contact_by_id(reply["contact_id"])
        if not contact:
            return False

        return await self._send_auto_reply(
            chat_id=int(contact["telegram_id"]),
            reply_text=reply["draft"],
            reply_id=reply_id,
        )

    async def handle_outgoing_message(self, message: dict, chat_info: dict) -> None:
        """Handle an outgoing message sent by the user.

        Stores the message for style learning. Skips messages that were
        already stored by auto-send to avoid duplicates.
        """
        if not message.get("text"):
            return

        try:
            contact_id = await self.db.upsert_contact(
                telegram_id=str(chat_info["id"]),
                name=chat_info.get("name", "Unknown"),
                is_group=chat_info.get("is_group", False),
                is_channel=chat_info.get("is_channel", False),
            )

            await self.db.store_message(
                telegram_msg_id=str(message["id"]),
                contact_id=contact_id,
                text=message["text"],
                is_outgoing=True,
                sent_at=message.get("date", datetime.utcnow()),
                sender_name="You",
            )
        except Exception:
            pass  # Outgoing capture is best-effort, don't crash

    async def start_listening(self) -> None:
        """Start listening for new messages (incoming and outgoing)."""
        await self.telegram.listen_for_messages(
            self.handle_incoming_message,
            outgoing_callback=self.handle_outgoing_message,
        )

    async def sync_messages(
        self,
        chat_id: int,
        limit: int = 100,
    ) -> int:
        """Sync messages from a chat to database.

        Args:
            chat_id: Telegram chat ID
            limit: Maximum messages to sync

        Returns:
            Number of messages synced
        """
        messages = await self.telegram.get_messages(chat_id, limit=limit)

        # Get or create contact
        dialogs = await self.telegram.get_dialogs(limit=500)
        dialog = next((d for d in dialogs if d["id"] == chat_id), None)

        contact_id = await self.db.upsert_contact(
            telegram_id=str(chat_id),
            name=dialog.get("name") if dialog else None,
            is_group=dialog.get("is_group", False) if dialog else False,
            is_channel=dialog.get("is_channel", False) if dialog else False,
        )

        # Store messages
        count = 0
        for msg in messages:
            try:
                await self.db.store_message(
                    telegram_msg_id=str(msg["id"]),
                    contact_id=contact_id,
                    text=msg["text"],
                    is_outgoing=msg["is_outgoing"],
                    sent_at=msg.get("date", datetime.utcnow()),
                    sender_name=msg.get("sender_name"),
                )
                count += 1
            except Exception:
                pass  # Skip duplicates

        return count

    async def sync_all_chats(
        self,
        limit_per_chat: int = 100,
        max_chats: int = 50,
    ) -> dict:
        """Sync messages from all recent chats.

        Args:
            limit_per_chat: Messages per chat
            max_chats: Maximum chats to sync

        Returns:
            Summary of sync results
        """
        dialogs = await self.telegram.get_dialogs(limit=max_chats)
        results = {"total_messages": 0, "chats_synced": 0, "errors": 0}

        for dialog in dialogs:
            try:
                count = await self.sync_messages(
                    chat_id=dialog["id"],
                    limit=limit_per_chat,
                )
                results["total_messages"] += count
                results["chats_synced"] += 1
            except Exception:
                results["errors"] += 1

        return results
