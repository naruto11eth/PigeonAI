"""Telegram folder management for filtering and monitoring."""

from typing import Optional

from telethon import TelegramClient
from telethon.tl.functions.messages import GetDialogFiltersRequest
from telethon.tl.types import DialogFilter, DialogFilterDefault

from src.storage.database import Database


class FolderManager:
    """Manages Telegram folders and dialog filtering."""

    def __init__(
        self,
        client: TelegramClient,
        database: Database,
    ):
        """Initialize folder manager.

        Args:
            client: Telethon TelegramClient instance
            database: Database for folder persistence
        """
        self._client = client
        self._db = database
        self._folder_cache: dict[int, dict] = {}

    async def get_all_folders(self) -> list[dict]:
        """Get all Telegram folders.

        Returns:
            List of folder dictionaries with id, title, and filter info
        """
        try:
            filters = await self._client(GetDialogFiltersRequest())
        except Exception:
            return []

        folders = []

        # Add default "All chats" folder
        folders.append({
            "folder_id": 0,
            "title": "All Chats",
            "is_default": True,
            "include_peers": [],
            "exclude_peers": [],
        })

        for f in filters.filters:
            if isinstance(f, DialogFilterDefault):
                continue

            if isinstance(f, DialogFilter):
                # Convert title to string (may be TextWithEntities object)
                title = f.title
                if hasattr(title, 'text'):
                    title = title.text
                elif not isinstance(title, str):
                    title = str(title)

                folder_info = {
                    "folder_id": f.id,
                    "title": title,
                    "is_default": False,
                    "emoticon": getattr(f, "emoticon", None),
                    "include_contacts": getattr(f, "contacts", False),
                    "include_non_contacts": getattr(f, "non_contacts", False),
                    "include_groups": getattr(f, "groups", False),
                    "include_channels": getattr(f, "broadcasts", False),
                    "include_bots": getattr(f, "bots", False),
                    "exclude_muted": getattr(f, "exclude_muted", False),
                    "exclude_read": getattr(f, "exclude_read", False),
                    "exclude_archived": getattr(f, "exclude_archived", False),
                    "include_peers": [p.channel_id if hasattr(p, "channel_id") else p.user_id if hasattr(p, "user_id") else p.chat_id for p in (f.include_peers or [])],
                    "exclude_peers": [p.channel_id if hasattr(p, "channel_id") else p.user_id if hasattr(p, "user_id") else p.chat_id for p in (f.exclude_peers or [])],
                }
                folders.append(folder_info)

                # Cache and persist
                self._folder_cache[f.id] = folder_info
                await self._db.upsert_folder(f.id, title)

        return folders

    async def get_folder_by_id(self, folder_id: int) -> Optional[dict]:
        """Get a specific folder by ID.

        Args:
            folder_id: Telegram folder ID

        Returns:
            Folder dictionary or None
        """
        if folder_id in self._folder_cache:
            return self._folder_cache[folder_id]

        folders = await self.get_all_folders()
        return next((f for f in folders if f["folder_id"] == folder_id), None)

    async def get_dialogs_in_folder(
        self,
        folder_id: int,
        limit: int = 100,
    ) -> list[dict]:
        """Get all dialogs in a specific folder.

        Args:
            folder_id: Telegram folder ID (0 for all chats)
            limit: Maximum dialogs to return

        Returns:
            List of dialog dictionaries
        """
        if folder_id == 0:
            # All chats - use regular iter_dialogs
            dialogs = []
            async for dialog in self._client.iter_dialogs(limit=limit):
                dialogs.append(self._dialog_to_dict(dialog))
            return dialogs

        # Get folder filter
        folder = await self.get_folder_by_id(folder_id)
        if not folder:
            return []

        # Get all dialogs and filter
        dialogs = []
        async for dialog in self._client.iter_dialogs(limit=limit * 2):
            dialog_dict = self._dialog_to_dict(dialog)

            if self._matches_folder(dialog, folder):
                dialog_dict["folder_id"] = folder_id
                dialogs.append(dialog_dict)

                if len(dialogs) >= limit:
                    break

        return dialogs

    def _matches_folder(self, dialog, folder: dict) -> bool:
        """Check if a dialog matches folder filters.

        Args:
            dialog: Telethon dialog
            folder: Folder dictionary with filter info

        Returns:
            True if dialog matches folder criteria
        """
        entity = dialog.entity
        dialog_id = dialog.id

        # Check explicit includes/excludes
        if folder.get("include_peers"):
            if abs(dialog_id) in [abs(p) for p in folder["include_peers"]]:
                return True

        if folder.get("exclude_peers"):
            if abs(dialog_id) in [abs(p) for p in folder["exclude_peers"]]:
                return False

        # Check type filters
        from telethon.tl.types import User, Chat, Channel

        if isinstance(entity, User):
            if entity.bot:
                return folder.get("include_bots", False)
            elif entity.contact:
                return folder.get("include_contacts", False)
            else:
                return folder.get("include_non_contacts", False)
        elif isinstance(entity, Chat):
            return folder.get("include_groups", False)
        elif isinstance(entity, Channel):
            if entity.broadcast:
                return folder.get("include_channels", False)
            else:
                return folder.get("include_groups", False)

        return False

    def _dialog_to_dict(self, dialog) -> dict:
        """Convert Telethon dialog to dictionary.

        Args:
            dialog: Telethon dialog object

        Returns:
            Dialog dictionary
        """
        from telethon.tl.types import User, Chat, Channel

        entity = dialog.entity
        dialog_info = {
            "id": dialog.id,
            "name": dialog.name,
            "unread_count": dialog.unread_count,
            "last_message_date": dialog.date,
            "is_user": isinstance(entity, User),
            "is_group": isinstance(entity, Chat),
            "is_channel": isinstance(entity, Channel),
            "folder_id": None,
        }

        if isinstance(entity, User):
            dialog_info["username"] = entity.username
            dialog_info["first_name"] = entity.first_name
            dialog_info["last_name"] = entity.last_name
            dialog_info["is_bot"] = entity.bot
            dialog_info["is_contact"] = entity.contact

        return dialog_info

    async def set_folder_monitored(self, folder_id: int, monitored: bool) -> bool:
        """Set folder monitoring status.

        Args:
            folder_id: Telegram folder ID
            monitored: Whether to monitor

        Returns:
            True if successful
        """
        folder = await self.get_folder_by_id(folder_id)
        if not folder:
            return False

        await self._db.set_folder_monitored(folder_id, monitored)
        return True

    async def get_monitored_folders(self) -> list[dict]:
        """Get all monitored folders.

        Returns:
            List of monitored folder dictionaries
        """
        return await self._db.get_monitored_folders()

    async def get_monitored_dialogs(self, limit: int = 100) -> list[dict]:
        """Get all dialogs from monitored folders.

        Args:
            limit: Maximum dialogs per folder

        Returns:
            List of dialog dictionaries
        """
        monitored = await self.get_monitored_folders()
        if not monitored:
            return []

        all_dialogs = []
        seen_ids = set()

        for folder in monitored:
            dialogs = await self.get_dialogs_in_folder(folder["folder_id"], limit)
            for dialog in dialogs:
                if dialog["id"] not in seen_ids:
                    all_dialogs.append(dialog)
                    seen_ids.add(dialog["id"])

        return all_dialogs

    async def is_dialog_monitored(self, dialog_id: int) -> bool:
        """Check if a dialog is in a monitored folder.

        Args:
            dialog_id: Telegram dialog/chat ID

        Returns:
            True if dialog is in a monitored folder
        """
        monitored = await self.get_monitored_folders()
        if not monitored:
            return False

        for folder in monitored:
            folder_info = await self.get_folder_by_id(folder["folder_id"])
            if not folder_info:
                continue

            # Check explicit peer list
            include_peers = folder_info.get("include_peers", [])
            exclude_peers = folder_info.get("exclude_peers", [])

            if abs(dialog_id) in [abs(p) for p in exclude_peers]:
                continue

            if abs(dialog_id) in [abs(p) for p in include_peers]:
                return True

            # Check type-based filters
            try:
                entity = await self._client.get_entity(dialog_id)
            except Exception:
                continue

            from telethon.tl.types import User, Chat, Channel

            if isinstance(entity, User):
                if entity.bot and folder_info.get("include_bots"):
                    return True
                elif entity.contact and folder_info.get("include_contacts"):
                    return True
                elif not entity.contact and folder_info.get("include_non_contacts"):
                    return True
            elif isinstance(entity, Chat) and folder_info.get("include_groups"):
                return True
            elif isinstance(entity, Channel):
                if entity.broadcast and folder_info.get("include_channels"):
                    return True
                elif not entity.broadcast and folder_info.get("include_groups"):
                    return True

        return False

    async def sync_folders_from_telegram(self) -> int:
        """Sync folders from Telegram to database.

        Returns:
            Number of folders synced
        """
        folders = await self.get_all_folders()
        for folder in folders:
            if folder["folder_id"] != 0:  # Skip "All Chats"
                title = folder["title"]
                # Ensure title is a string
                if hasattr(title, 'text'):
                    title = title.text
                elif not isinstance(title, str):
                    title = str(title)
                await self._db.upsert_folder(
                    folder["folder_id"],
                    title,
                )
        return len(folders)
