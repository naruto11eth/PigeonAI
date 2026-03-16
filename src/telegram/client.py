"""Telegram MTProto client wrapper using Telethon."""

import asyncio
from datetime import datetime, timedelta
from typing import AsyncIterator, Optional

from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.types import User, Chat, Channel, Message


class TelegramAssistant:
    """Wrapper around Telethon for the assistant functionality."""

    def __init__(
        self,
        api_id: int,
        api_hash: str,
        session_string: Optional[str] = None,
    ):
        """Initialize the Telegram client.

        Args:
            api_id: Telegram API ID from my.telegram.org
            api_hash: Telegram API hash from my.telegram.org
            session_string: Optional saved session for persistent login
        """
        self.api_id = api_id
        self.api_hash = api_hash
        self._session_string = session_string or ""
        self._client: Optional[TelegramClient] = None

    @property
    def client(self) -> TelegramClient:
        """Get the Telethon client, creating if necessary."""
        if self._client is None:
            self._client = TelegramClient(
                StringSession(self._session_string),
                self.api_id,
                self.api_hash,
            )
        return self._client

    async def connect(self) -> bool:
        """Connect to Telegram servers.

        Returns:
            True if connected and authorized
        """
        await self.client.connect()
        return await self.client.is_user_authorized()

    async def disconnect(self) -> None:
        """Disconnect from Telegram."""
        if self._client:
            await self._client.disconnect()

    def get_session_string(self) -> str:
        """Get the current session string for persistence."""
        return self.client.session.save()

    async def get_me(self) -> User:
        """Get the current user."""
        return await self.client.get_me()

    async def get_dialogs(self, limit: int = 100, include_archived: bool = False) -> list[dict]:
        """Get list of all conversations (dialogs).

        Args:
            limit: Maximum number of dialogs to fetch
            include_archived: Whether to include archived chats

        Returns:
            List of dialog information dicts
        """
        dialogs = []
        async for dialog in self.client.iter_dialogs(limit=limit):
            # Skip archived chats unless explicitly requested
            if not include_archived and dialog.archived:
                continue

            entity = dialog.entity
            dialog_info = {
                "id": dialog.id,
                "name": dialog.name,
                "unread_count": dialog.unread_count,
                "last_message_date": dialog.date,
                "is_user": isinstance(entity, User),
                "is_group": isinstance(entity, Chat),
                "is_channel": isinstance(entity, Channel),
                "is_archived": dialog.archived,
            }

            if isinstance(entity, User):
                dialog_info["username"] = entity.username
                dialog_info["first_name"] = entity.first_name
                dialog_info["last_name"] = entity.last_name
                dialog_info["is_bot"] = entity.bot

            dialogs.append(dialog_info)

        return dialogs

    async def get_messages(
        self,
        chat_id: int,
        limit: int = 100,
        offset_date: Optional[datetime] = None,
    ) -> list[dict]:
        """Fetch messages from a chat.

        Args:
            chat_id: The chat/user ID to fetch from
            limit: Maximum messages to fetch
            offset_date: Fetch messages before this date

        Returns:
            List of message dicts
        """
        messages = []
        async for msg in self.client.iter_messages(
            chat_id,
            limit=limit,
            offset_date=offset_date,
        ):
            if msg.text:  # Only text messages for now
                messages.append(self._message_to_dict(msg))
        return messages

    async def iter_messages(
        self,
        chat_id: int,
        limit: Optional[int] = None,
        offset_date: Optional[datetime] = None,
    ) -> AsyncIterator[dict]:
        """Iterate over messages from a chat.

        Args:
            chat_id: The chat/user ID to fetch from
            limit: Maximum messages to fetch (None for all)
            offset_date: Fetch messages before this date

        Yields:
            Message dicts
        """
        async for msg in self.client.iter_messages(
            chat_id,
            limit=limit,
            offset_date=offset_date,
        ):
            if msg.text:
                yield self._message_to_dict(msg)

    async def get_my_messages(
        self,
        chat_id: int,
        limit: int = 100,
    ) -> list[dict]:
        """Get only outgoing messages (your messages) from a chat.

        Args:
            chat_id: The chat/user ID
            limit: Maximum messages to fetch

        Returns:
            List of your message dicts
        """
        messages = []
        async for msg in self.client.iter_messages(chat_id, limit=limit * 2):
            if msg.out and msg.text:  # Outgoing messages only
                messages.append(self._message_to_dict(msg))
                if len(messages) >= limit:
                    break
        return messages

    async def get_recent_conversation(
        self,
        chat_id: int,
        context_size: int = 10,
    ) -> list[dict]:
        """Get recent conversation context for reply generation.

        Args:
            chat_id: The chat/user ID
            context_size: Number of messages to include

        Returns:
            List of messages in chronological order (oldest first)
        """
        messages = await self.get_messages(chat_id, limit=context_size)
        return list(reversed(messages))  # Chronological order

    async def send_message(
        self,
        chat_id: int,
        text: str,
        reply_to: Optional[int] = None,
    ) -> Message:
        """Send a message to a chat.

        Args:
            chat_id: The chat/user ID to send to
            text: Message text
            reply_to: Optional message ID to reply to

        Returns:
            The sent message
        """
        return await self.client.send_message(
            chat_id,
            text,
            reply_to=reply_to,
        )

    async def mark_as_read(self, chat_id: int) -> None:
        """Mark all messages in a chat as read."""
        await self.client.send_read_acknowledge(chat_id)

    def _message_to_dict(self, msg: Message) -> dict:
        """Convert Telethon Message to dict.

        Args:
            msg: Telethon Message object

        Returns:
            Dictionary with message data
        """
        sender_name = None
        if msg.sender:
            if hasattr(msg.sender, "first_name"):
                sender_name = msg.sender.first_name
                if msg.sender.last_name:
                    sender_name += f" {msg.sender.last_name}"
            elif hasattr(msg.sender, "title"):
                sender_name = msg.sender.title

        return {
            "id": msg.id,
            "chat_id": msg.chat_id,
            "text": msg.text,
            "date": msg.date,
            "sender_id": msg.sender_id,
            "sender_name": sender_name,
            "is_outgoing": msg.out,
            "reply_to_msg_id": msg.reply_to_msg_id if msg.reply_to else None,
        }

    def register_message_handlers(self, callback, outgoing_callback=None):
        """Register event handlers for messages without blocking.

        Use this in menu mode so the handlers run alongside the menu loop.
        """
        from telethon import events

        @self.client.on(events.NewMessage(incoming=True))
        async def incoming_handler(event):
            msg = event.message
            if not msg.text:
                return

            chat = await event.get_chat()
            chat_info = {
                "id": chat.id,
                "name": getattr(chat, "title", None)
                or getattr(chat, "first_name", "Unknown"),
                "is_user": isinstance(chat, User),
                "is_group": isinstance(chat, Chat),
                "is_channel": isinstance(chat, Channel),
            }

            message_dict = self._message_to_dict(msg)
            await callback(message_dict, chat_info)

        if outgoing_callback:
            @self.client.on(events.NewMessage(outgoing=True))
            async def outgoing_handler(event):
                msg = event.message
                if not msg.text:
                    return

                chat = await event.get_chat()
                chat_info = {
                    "id": chat.id,
                    "name": getattr(chat, "title", None)
                    or getattr(chat, "first_name", "Unknown"),
                    "is_user": isinstance(chat, User),
                    "is_group": isinstance(chat, Chat),
                    "is_channel": isinstance(chat, Channel),
                }

                message_dict = self._message_to_dict(msg)
                await outgoing_callback(message_dict, chat_info)

    async def listen_for_messages(self, callback, outgoing_callback=None):
        """Listen for new messages (incoming and optionally outgoing).

        Args:
            callback: Async function for incoming messages
                      Signature: async def callback(message: dict, chat_info: dict)
            outgoing_callback: Optional async function for outgoing messages
                               Signature: async def callback(message: dict, chat_info: dict)
        """
        from telethon import events

        @self.client.on(events.NewMessage(incoming=True))
        async def incoming_handler(event):
            msg = event.message
            if not msg.text:
                return

            chat = await event.get_chat()
            chat_info = {
                "id": chat.id,
                "name": getattr(chat, "title", None)
                or getattr(chat, "first_name", "Unknown"),
                "is_user": isinstance(chat, User),
                "is_group": isinstance(chat, Chat),
                "is_channel": isinstance(chat, Channel),
            }

            message_dict = self._message_to_dict(msg)
            await callback(message_dict, chat_info)

        if outgoing_callback:
            @self.client.on(events.NewMessage(outgoing=True))
            async def outgoing_handler(event):
                msg = event.message
                if not msg.text:
                    return

                chat = await event.get_chat()
                chat_info = {
                    "id": chat.id,
                    "name": getattr(chat, "title", None)
                    or getattr(chat, "first_name", "Unknown"),
                    "is_user": isinstance(chat, User),
                    "is_group": isinstance(chat, Chat),
                    "is_channel": isinstance(chat, Channel),
                }

                message_dict = self._message_to_dict(msg)
                await outgoing_callback(message_dict, chat_info)

        # Keep listening
        await self.client.run_until_disconnected()

    async def __aenter__(self):
        """Async context manager entry."""
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        await self.disconnect()
