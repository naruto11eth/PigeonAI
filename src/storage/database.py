"""SQLite database for storing messages and contacts with encryption."""

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import aiosqlite

from src.storage.encryption import EncryptionManager


class Database:
    """Async SQLite database with encrypted message storage."""

    def __init__(
        self,
        db_path: Path,
        encryption_manager: Optional[EncryptionManager] = None,
    ):
        """Initialize database.

        Args:
            db_path: Path to SQLite database file
            encryption_manager: Optional encryption for message content
        """
        self.db_path = db_path
        self.encryption = encryption_manager
        self._connection: Optional[aiosqlite.Connection] = None
        self._lock = asyncio.Lock()  # Prevent concurrent transaction issues

    async def connect(self) -> None:
        """Connect to database and create tables if needed."""
        import os

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(self.db_path.parent, 0o700)

        self._connection = await aiosqlite.connect(self.db_path)
        self._connection.row_factory = aiosqlite.Row
        # WAL mode allows concurrent reads during writes
        await self._connection.execute("PRAGMA journal_mode=WAL")
        await self._create_tables()

        os.chmod(self.db_path, 0o600)

    async def close(self) -> None:
        """Close database connection."""
        if self._connection:
            await self._connection.close()
            self._connection = None

    @property
    def conn(self) -> aiosqlite.Connection:
        """Get database connection."""
        if not self._connection:
            raise RuntimeError("Database not connected. Call connect() first.")
        return self._connection

    async def _commit(self) -> None:
        """Commit with lock to prevent concurrent transaction issues."""
        async with self._lock:
            try:
                await self.conn.commit()
            except Exception:
                pass  # Swallow if already committed or no active transaction

    async def _create_tables(self) -> None:
        """Create database tables."""
        await self.conn.executescript("""
            -- Contacts table
            CREATE TABLE IF NOT EXISTS contacts (
                id INTEGER PRIMARY KEY,
                telegram_id TEXT UNIQUE NOT NULL,
                name TEXT,
                username TEXT,
                category TEXT DEFAULT 'normal',
                importance_score REAL DEFAULT 0.5,
                auto_reply_enabled INTEGER DEFAULT 1,
                confidence_threshold REAL DEFAULT 0.85,
                is_group INTEGER DEFAULT 0,
                is_channel INTEGER DEFAULT 0,
                last_message_at TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            -- Messages table
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY,
                telegram_msg_id TEXT NOT NULL,
                contact_id INTEGER NOT NULL,
                encrypted_text TEXT NOT NULL,
                is_outgoing INTEGER NOT NULL,
                sender_name TEXT,
                priority_score REAL,
                sent_at TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (contact_id) REFERENCES contacts(id),
                UNIQUE(telegram_msg_id, contact_id)
            );

            -- Replies table (drafts and sent auto-replies)
            CREATE TABLE IF NOT EXISTS replies (
                id INTEGER PRIMARY KEY,
                message_id INTEGER NOT NULL,
                encrypted_draft TEXT NOT NULL,
                confidence REAL NOT NULL,
                status TEXT DEFAULT 'draft',
                generated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                sent_at TEXT,
                FOREIGN KEY (message_id) REFERENCES messages(id)
            );

            -- Style profile table
            CREATE TABLE IF NOT EXISTS style_profiles (
                id INTEGER PRIMARY KEY,
                tone_analysis TEXT,
                common_phrases TEXT,
                emoji_patterns TEXT,
                avg_message_length INTEGER,
                sample_count INTEGER DEFAULT 0,
                last_updated TEXT DEFAULT CURRENT_TIMESTAMP
            );

            -- Indexes for performance
            CREATE INDEX IF NOT EXISTS idx_messages_contact ON messages(contact_id);
            CREATE INDEX IF NOT EXISTS idx_messages_sent_at ON messages(sent_at);
            CREATE INDEX IF NOT EXISTS idx_contacts_telegram_id ON contacts(telegram_id);

            -- Sync tracking
            CREATE TABLE IF NOT EXISTS sync_history (
                id INTEGER PRIMARY KEY,
                sync_type TEXT NOT NULL,
                folder_id INTEGER,
                chats_synced INTEGER DEFAULT 0,
                messages_synced INTEGER DEFAULT 0,
                started_at TEXT NOT NULL,
                completed_at TEXT,
                status TEXT DEFAULT 'running'
            );

            -- Feedback tracking for learning
            CREATE TABLE IF NOT EXISTS feedback_events (
                id INTEGER PRIMARY KEY,
                contact_id INTEGER,
                event_type TEXT NOT NULL,
                original_draft TEXT,
                final_message TEXT,
                edit_distance INTEGER,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (contact_id) REFERENCES contacts(id)
            );

            -- Interaction patterns per contact
            CREATE TABLE IF NOT EXISTS interaction_patterns (
                id INTEGER PRIMARY KEY,
                contact_id INTEGER UNIQUE NOT NULL,
                messages_received INTEGER DEFAULT 0,
                messages_sent INTEGER DEFAULT 0,
                reply_rate REAL DEFAULT 0.0,
                avg_response_time REAL DEFAULT 0.0,
                total_approvals INTEGER DEFAULT 0,
                total_rejections INTEGER DEFAULT 0,
                total_edits INTEGER DEFAULT 0,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (contact_id) REFERENCES contacts(id)
            );

            -- Telegram folders
            CREATE TABLE IF NOT EXISTS telegram_folders (
                id INTEGER PRIMARY KEY,
                folder_id INTEGER UNIQUE NOT NULL,
                title TEXT NOT NULL,
                is_monitored INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            -- Suggested replies queue
            CREATE TABLE IF NOT EXISTS suggested_replies (
                id INTEGER PRIMARY KEY,
                message_id INTEGER NOT NULL,
                contact_id INTEGER NOT NULL,
                draft_text TEXT NOT NULL,
                confidence REAL NOT NULL,
                status TEXT DEFAULT 'pending',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                reviewed_at TEXT,
                FOREIGN KEY (message_id) REFERENCES messages(id),
                FOREIGN KEY (contact_id) REFERENCES contacts(id)
            );

            -- Autonomous actions log
            CREATE TABLE IF NOT EXISTS autonomous_logs (
                id INTEGER PRIMARY KEY,
                action_type TEXT NOT NULL,
                contact_id INTEGER,
                suggestion_id INTEGER,
                details TEXT,
                success INTEGER DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (contact_id) REFERENCES contacts(id),
                FOREIGN KEY (suggestion_id) REFERENCES suggested_replies(id)
            );

            -- Indexes for new tables
            CREATE INDEX IF NOT EXISTS idx_sync_history_type ON sync_history(sync_type);
            CREATE INDEX IF NOT EXISTS idx_feedback_contact ON feedback_events(contact_id);
            CREATE INDEX IF NOT EXISTS idx_suggested_status ON suggested_replies(status);
            CREATE INDEX IF NOT EXISTS idx_folders_monitored ON telegram_folders(is_monitored);
        """)
        await self._commit()

    def _encrypt(self, text: str) -> str:
        """Encrypt text if encryption is enabled."""
        if self.encryption:
            return self.encryption.encrypt_to_base64(text)
        return text

    def _decrypt(self, encrypted: str) -> str:
        """Decrypt text if encryption is enabled."""
        if self.encryption:
            return self.encryption.decrypt_from_base64(encrypted)
        return encrypted

    # Contact operations

    async def upsert_contact(
        self,
        telegram_id: str,
        name: Optional[str] = None,
        username: Optional[str] = None,
        is_group: bool = False,
        is_channel: bool = False,
    ) -> int:
        """Insert or update a contact.

        Returns:
            Contact ID
        """
        cursor = await self.conn.execute(
            """
            INSERT INTO contacts (telegram_id, name, username, is_group, is_channel, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(telegram_id) DO UPDATE SET
                name = COALESCE(excluded.name, name),
                username = COALESCE(excluded.username, username),
                updated_at = excluded.updated_at
            RETURNING id
            """,
            (telegram_id, name, username, is_group, is_channel, datetime.utcnow().isoformat()),
        )
        row = await cursor.fetchone()
        await self._commit()
        return row["id"]

    async def get_contact(self, telegram_id: str) -> Optional[dict]:
        """Get contact by Telegram ID."""
        cursor = await self.conn.execute(
            "SELECT * FROM contacts WHERE telegram_id = ?",
            (telegram_id,),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def get_contact_by_id(self, contact_id: int) -> Optional[dict]:
        """Get contact by internal ID."""
        cursor = await self.conn.execute(
            "SELECT * FROM contacts WHERE id = ?",
            (contact_id,),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def update_contact_settings(
        self,
        telegram_id: str,
        importance_score: Optional[float] = None,
        auto_reply_enabled: Optional[bool] = None,
        confidence_threshold: Optional[float] = None,
        category: Optional[str] = None,
    ) -> None:
        """Update contact settings."""
        updates = []
        params = []

        if importance_score is not None:
            updates.append("importance_score = ?")
            params.append(importance_score)
        if auto_reply_enabled is not None:
            updates.append("auto_reply_enabled = ?")
            params.append(auto_reply_enabled)
        if confidence_threshold is not None:
            updates.append("confidence_threshold = ?")
            params.append(confidence_threshold)
        if category is not None:
            updates.append("category = ?")
            params.append(category)

        if not updates:
            return

        updates.append("updated_at = ?")
        params.append(datetime.utcnow().isoformat())
        params.append(telegram_id)

        await self.conn.execute(
            f"UPDATE contacts SET {', '.join(updates)} WHERE telegram_id = ?",
            params,
        )
        await self._commit()

    async def get_all_contacts(self) -> list[dict]:
        """Get all contacts."""
        cursor = await self.conn.execute("SELECT * FROM contacts ORDER BY last_message_at DESC")
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    # Message operations

    async def store_message(
        self,
        telegram_msg_id: str,
        contact_id: int,
        text: str,
        is_outgoing: bool,
        sent_at: datetime,
        sender_name: Optional[str] = None,
        priority_score: Optional[float] = None,
    ) -> int:
        """Store a message with encryption.

        Returns:
            Message ID
        """
        encrypted_text = self._encrypt(text)

        cursor = await self.conn.execute(
            """
            INSERT INTO messages (
                telegram_msg_id, contact_id, encrypted_text, is_outgoing,
                sender_name, priority_score, sent_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(telegram_msg_id, contact_id) DO NOTHING
            RETURNING id
            """,
            (
                telegram_msg_id,
                contact_id,
                encrypted_text,
                is_outgoing,
                sender_name,
                priority_score,
                sent_at.isoformat(),
            ),
        )
        row = await cursor.fetchone()

        # Update contact's last message time
        await self.conn.execute(
            "UPDATE contacts SET last_message_at = ? WHERE id = ?",
            (sent_at.isoformat(), contact_id),
        )

        if not row:
            # Duplicate message - fetch existing ID
            existing = await self.conn.execute(
                "SELECT id FROM messages WHERE telegram_msg_id = ? AND contact_id = ?",
                (telegram_msg_id, contact_id),
            )
            row = await existing.fetchone()

        await self._commit()
        return row["id"] if row else None

    async def get_messages(
        self,
        contact_id: int,
        limit: int = 100,
        offset: int = 0,
        outgoing_only: bool = False,
    ) -> list[dict]:
        """Get messages for a contact.

        Args:
            contact_id: Contact ID
            limit: Maximum messages to return
            offset: Offset for pagination
            outgoing_only: Only return outgoing messages

        Returns:
            List of decrypted messages
        """
        query = """
            SELECT * FROM messages
            WHERE contact_id = ?
        """
        params = [contact_id]

        if outgoing_only:
            query += " AND is_outgoing = 1"

        query += " ORDER BY sent_at DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        cursor = await self.conn.execute(query, params)
        rows = await cursor.fetchall()

        messages = []
        for row in rows:
            msg = dict(row)
            msg["text"] = self._decrypt(msg.pop("encrypted_text"))
            messages.append(msg)

        return messages

    async def get_recent_conversation(
        self,
        contact_id: int,
        limit: int = 10,
    ) -> list[dict]:
        """Get recent conversation for context (chronological order)."""
        messages = await self.get_messages(contact_id, limit=limit)
        return list(reversed(messages))

    async def get_my_messages_for_style(
        self,
        limit: int = 500,
    ) -> list[str]:
        """Get outgoing messages across all contacts for style analysis.

        Returns:
            List of message texts
        """
        cursor = await self.conn.execute(
            """
            SELECT encrypted_text FROM messages
            WHERE is_outgoing = 1
            ORDER BY sent_at DESC
            LIMIT ?
            """,
            (limit,),
        )
        rows = await cursor.fetchall()
        return [self._decrypt(row["encrypted_text"]) for row in rows]

    async def get_message_count(self, contact_id: Optional[int] = None) -> int:
        """Get total message count."""
        if contact_id:
            cursor = await self.conn.execute(
                "SELECT COUNT(*) as count FROM messages WHERE contact_id = ?",
                (contact_id,),
            )
        else:
            cursor = await self.conn.execute("SELECT COUNT(*) as count FROM messages")
        row = await cursor.fetchone()
        return row["count"]

    async def cleanup_old_messages(self, days: int = 90) -> int:
        """Delete messages older than specified days.

        Returns:
            Number of deleted messages
        """
        cutoff = datetime.utcnow().isoformat()[:10]  # Date only
        cursor = await self.conn.execute(
            """
            DELETE FROM messages
            WHERE date(sent_at) < date(?, '-' || ? || ' days')
            """,
            (cutoff, days),
        )
        await self._commit()
        return cursor.rowcount

    # Reply operations

    async def store_reply(
        self,
        message_id: int,
        draft: str,
        confidence: float,
        status: str = "draft",
    ) -> int:
        """Store a generated reply."""
        encrypted_draft = self._encrypt(draft)
        cursor = await self.conn.execute(
            """
            INSERT INTO replies (message_id, encrypted_draft, confidence, status)
            VALUES (?, ?, ?, ?)
            RETURNING id
            """,
            (message_id, encrypted_draft, confidence, status),
        )
        row = await cursor.fetchone()
        await self._commit()
        return row["id"]

    async def update_reply_status(
        self,
        reply_id: int,
        status: str,
        sent_at: Optional[datetime] = None,
    ) -> None:
        """Update reply status (e.g., from 'draft' to 'sent')."""
        if sent_at:
            await self.conn.execute(
                "UPDATE replies SET status = ?, sent_at = ? WHERE id = ?",
                (status, sent_at.isoformat(), reply_id),
            )
        else:
            await self.conn.execute(
                "UPDATE replies SET status = ? WHERE id = ?",
                (status, reply_id),
            )
        await self._commit()

    async def get_pending_replies(self) -> list[dict]:
        """Get all pending (draft) replies."""
        cursor = await self.conn.execute(
            """
            SELECT r.*, m.contact_id, c.name as contact_name
            FROM replies r
            JOIN messages m ON r.message_id = m.id
            JOIN contacts c ON m.contact_id = c.id
            WHERE r.status = 'draft'
            ORDER BY r.generated_at DESC
            """
        )
        rows = await cursor.fetchall()
        replies = []
        for row in rows:
            reply = dict(row)
            reply["draft"] = self._decrypt(reply.pop("encrypted_draft"))
            replies.append(reply)
        return replies

    # Style profile operations

    async def save_style_profile(
        self,
        tone_analysis: dict,
        common_phrases: list[str],
        emoji_patterns: dict,
        avg_message_length: int,
        sample_count: int,
    ) -> None:
        """Save or update style profile."""
        await self.conn.execute("DELETE FROM style_profiles")
        await self.conn.execute(
            """
            INSERT INTO style_profiles (
                tone_analysis, common_phrases, emoji_patterns,
                avg_message_length, sample_count, last_updated
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                json.dumps(tone_analysis),
                json.dumps(common_phrases),
                json.dumps(emoji_patterns),
                avg_message_length,
                sample_count,
                datetime.utcnow().isoformat(),
            ),
        )
        await self._commit()

    async def get_style_profile(self) -> Optional[dict]:
        """Get saved style profile."""
        cursor = await self.conn.execute("SELECT * FROM style_profiles LIMIT 1")
        row = await cursor.fetchone()
        if not row:
            return None

        return {
            "tone_analysis": json.loads(row["tone_analysis"]) if row["tone_analysis"] else {},
            "common_phrases": json.loads(row["common_phrases"]) if row["common_phrases"] else [],
            "emoji_patterns": json.loads(row["emoji_patterns"]) if row["emoji_patterns"] else {},
            "avg_message_length": row["avg_message_length"],
            "sample_count": row["sample_count"],
            "last_updated": row["last_updated"],
        }

    # Sync history operations

    async def start_sync(
        self,
        sync_type: str,
        folder_id: Optional[int] = None,
    ) -> int:
        """Start a new sync operation.

        Args:
            sync_type: Type of sync ('full', 'folder', 'chat')
            folder_id: Optional folder ID for folder syncs

        Returns:
            Sync history ID
        """
        cursor = await self.conn.execute(
            """
            INSERT INTO sync_history (sync_type, folder_id, started_at, status)
            VALUES (?, ?, ?, 'running')
            RETURNING id
            """,
            (sync_type, folder_id, datetime.utcnow().isoformat()),
        )
        row = await cursor.fetchone()
        await self._commit()
        return row["id"]

    async def complete_sync(
        self,
        sync_id: int,
        chats_synced: int,
        messages_synced: int,
        status: str = "completed",
    ) -> None:
        """Complete a sync operation."""
        await self.conn.execute(
            """
            UPDATE sync_history
            SET chats_synced = ?, messages_synced = ?, completed_at = ?, status = ?
            WHERE id = ?
            """,
            (chats_synced, messages_synced, datetime.utcnow().isoformat(), status, sync_id),
        )
        await self._commit()

    async def get_sync_history(self, limit: int = 30) -> list[dict]:
        """Get recent sync history."""
        cursor = await self.conn.execute(
            """
            SELECT * FROM sync_history
            ORDER BY started_at DESC
            LIMIT ?
            """,
            (limit,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    # Feedback operations

    async def record_feedback(
        self,
        contact_id: int,
        event_type: str,
        original_draft: Optional[str] = None,
        final_message: Optional[str] = None,
    ) -> int:
        """Record a feedback event.

        Args:
            contact_id: Contact ID
            event_type: Type of event ('approved', 'edited', 'rejected', 'manual')
            original_draft: Original AI-generated draft
            final_message: Final message sent (may be edited)

        Returns:
            Feedback event ID
        """
        edit_distance = None
        if original_draft and final_message:
            edit_distance = self._calculate_edit_distance(original_draft, final_message)

        encrypted_draft = self._encrypt(original_draft) if original_draft else None
        encrypted_final = self._encrypt(final_message) if final_message else None

        cursor = await self.conn.execute(
            """
            INSERT INTO feedback_events (contact_id, event_type, original_draft, final_message, edit_distance)
            VALUES (?, ?, ?, ?, ?)
            RETURNING id
            """,
            (contact_id, event_type, encrypted_draft, encrypted_final, edit_distance),
        )
        row = await cursor.fetchone()
        await self._commit()

        # Update interaction patterns
        await self._update_interaction_patterns_for_feedback(contact_id, event_type)

        return row["id"]

    def _calculate_edit_distance(self, s1: str, s2: str) -> int:
        """Calculate Levenshtein edit distance between two strings."""
        if len(s1) < len(s2):
            return self._calculate_edit_distance(s2, s1)

        if len(s2) == 0:
            return len(s1)

        previous_row = range(len(s2) + 1)
        for i, c1 in enumerate(s1):
            current_row = [i + 1]
            for j, c2 in enumerate(s2):
                insertions = previous_row[j + 1] + 1
                deletions = current_row[j] + 1
                substitutions = previous_row[j] + (c1 != c2)
                current_row.append(min(insertions, deletions, substitutions))
            previous_row = current_row

        return previous_row[-1]

    async def _update_interaction_patterns_for_feedback(
        self,
        contact_id: int,
        event_type: str,
    ) -> None:
        """Update interaction patterns based on feedback."""
        field_map = {
            "approved": "total_approvals",
            "rejected": "total_rejections",
            "edited": "total_edits",
        }

        if event_type not in field_map:
            return

        field = field_map[event_type]
        await self.conn.execute(
            f"""
            INSERT INTO interaction_patterns (contact_id, {field}, updated_at)
            VALUES (?, 1, ?)
            ON CONFLICT(contact_id) DO UPDATE SET
                {field} = {field} + 1,
                updated_at = excluded.updated_at
            """,
            (contact_id, datetime.utcnow().isoformat()),
        )
        await self._commit()

    async def get_feedback_stats(self, contact_id: Optional[int] = None) -> dict:
        """Get feedback statistics."""
        if contact_id:
            cursor = await self.conn.execute(
                """
                SELECT
                    COUNT(*) as total,
                    SUM(CASE WHEN event_type = 'approved' THEN 1 ELSE 0 END) as approved,
                    SUM(CASE WHEN event_type = 'rejected' THEN 1 ELSE 0 END) as rejected,
                    SUM(CASE WHEN event_type = 'edited' THEN 1 ELSE 0 END) as edited,
                    SUM(CASE WHEN event_type = 'manual' THEN 1 ELSE 0 END) as manual,
                    AVG(edit_distance) as avg_edit_distance
                FROM feedback_events
                WHERE contact_id = ?
                """,
                (contact_id,),
            )
        else:
            cursor = await self.conn.execute(
                """
                SELECT
                    COUNT(*) as total,
                    SUM(CASE WHEN event_type = 'approved' THEN 1 ELSE 0 END) as approved,
                    SUM(CASE WHEN event_type = 'rejected' THEN 1 ELSE 0 END) as rejected,
                    SUM(CASE WHEN event_type = 'edited' THEN 1 ELSE 0 END) as edited,
                    SUM(CASE WHEN event_type = 'manual' THEN 1 ELSE 0 END) as manual,
                    AVG(edit_distance) as avg_edit_distance
                FROM feedback_events
                """
            )

        row = await cursor.fetchone()
        return dict(row) if row else {}

    # Interaction patterns operations

    async def update_interaction_patterns(
        self,
        contact_id: int,
        message_received: bool = False,
        message_sent: bool = False,
        response_time: Optional[float] = None,
    ) -> None:
        """Update interaction patterns for a contact."""
        updates = ["updated_at = ?"]
        params = [datetime.utcnow().isoformat()]

        if message_received:
            updates.append("messages_received = messages_received + 1")
        if message_sent:
            updates.append("messages_sent = messages_sent + 1")

        await self.conn.execute(
            f"""
            INSERT INTO interaction_patterns (contact_id, messages_received, messages_sent, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(contact_id) DO UPDATE SET {', '.join(updates)}
            """,
            (contact_id, 1 if message_received else 0, 1 if message_sent else 0, datetime.utcnow().isoformat()),
        )

        # Update reply rate
        await self.conn.execute(
            """
            UPDATE interaction_patterns
            SET reply_rate = CAST(messages_sent AS REAL) / NULLIF(messages_received, 0)
            WHERE contact_id = ?
            """,
            (contact_id,),
        )
        await self._commit()

    async def get_interaction_patterns(self, contact_id: int) -> Optional[dict]:
        """Get interaction patterns for a contact."""
        cursor = await self.conn.execute(
            "SELECT * FROM interaction_patterns WHERE contact_id = ?",
            (contact_id,),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def get_top_interactions(self, limit: int = 10) -> list[dict]:
        """Get contacts with most interactions."""
        cursor = await self.conn.execute(
            """
            SELECT ip.*, c.name, c.telegram_id
            FROM interaction_patterns ip
            JOIN contacts c ON ip.contact_id = c.id
            ORDER BY ip.messages_received DESC
            LIMIT ?
            """,
            (limit,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    # Telegram folder operations

    async def upsert_folder(
        self,
        folder_id: int,
        title: str,
        is_monitored: bool = False,
    ) -> int:
        """Insert or update a Telegram folder.

        Returns:
            Folder database ID
        """
        cursor = await self.conn.execute(
            """
            INSERT INTO telegram_folders (folder_id, title, is_monitored, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(folder_id) DO UPDATE SET
                title = excluded.title,
                updated_at = excluded.updated_at
            RETURNING id
            """,
            (folder_id, title, is_monitored, datetime.utcnow().isoformat()),
        )
        row = await cursor.fetchone()
        await self._commit()
        return row["id"]

    async def set_folder_monitored(self, folder_id: int, monitored: bool) -> None:
        """Set folder monitoring status."""
        await self.conn.execute(
            """
            UPDATE telegram_folders
            SET is_monitored = ?, updated_at = ?
            WHERE folder_id = ?
            """,
            (monitored, datetime.utcnow().isoformat(), folder_id),
        )
        await self._commit()

    async def get_all_folders(self) -> list[dict]:
        """Get all Telegram folders."""
        cursor = await self.conn.execute(
            "SELECT * FROM telegram_folders ORDER BY title"
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def get_monitored_folders(self) -> list[dict]:
        """Get monitored Telegram folders."""
        cursor = await self.conn.execute(
            "SELECT * FROM telegram_folders WHERE is_monitored = 1 ORDER BY title"
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def get_folder_by_id(self, folder_id: int) -> Optional[dict]:
        """Get folder by Telegram folder ID."""
        cursor = await self.conn.execute(
            "SELECT * FROM telegram_folders WHERE folder_id = ?",
            (folder_id,),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    # Suggested replies operations

    async def store_suggestion(
        self,
        message_id: int,
        contact_id: int,
        draft_text: str,
        confidence: float,
    ) -> int:
        """Store a suggested reply.

        Returns:
            Suggestion ID
        """
        encrypted_draft = self._encrypt(draft_text)
        cursor = await self.conn.execute(
            """
            INSERT INTO suggested_replies (message_id, contact_id, draft_text, confidence)
            VALUES (?, ?, ?, ?)
            RETURNING id
            """,
            (message_id, contact_id, encrypted_draft, confidence),
        )
        row = await cursor.fetchone()
        await self._commit()
        return row["id"]

    async def get_pending_suggestions(self) -> list[dict]:
        """Get all pending suggestions."""
        cursor = await self.conn.execute(
            """
            SELECT sr.*, c.name as contact_name, c.telegram_id,
                   m.encrypted_text as original_message
            FROM suggested_replies sr
            JOIN contacts c ON sr.contact_id = c.id
            JOIN messages m ON sr.message_id = m.id
            WHERE sr.status = 'pending'
            ORDER BY sr.created_at DESC
            """
        )
        rows = await cursor.fetchall()
        suggestions = []
        for row in rows:
            suggestion = dict(row)
            suggestion["draft_text"] = self._decrypt(suggestion["draft_text"])
            if suggestion.get("original_message"):
                suggestion["original_message"] = self._decrypt(suggestion["original_message"])
            suggestions.append(suggestion)
        return suggestions

    async def update_suggestion_status(
        self,
        suggestion_id: int,
        status: str,
    ) -> None:
        """Update suggestion status."""
        await self.conn.execute(
            """
            UPDATE suggested_replies
            SET status = ?, reviewed_at = ?
            WHERE id = ?
            """,
            (status, datetime.utcnow().isoformat(), suggestion_id),
        )
        await self._commit()

    async def get_suggestion_by_id(self, suggestion_id: int) -> Optional[dict]:
        """Get suggestion by ID."""
        cursor = await self.conn.execute(
            """
            SELECT sr.*, c.name as contact_name, c.telegram_id
            FROM suggested_replies sr
            JOIN contacts c ON sr.contact_id = c.id
            WHERE sr.id = ?
            """,
            (suggestion_id,),
        )
        row = await cursor.fetchone()
        if not row:
            return None
        suggestion = dict(row)
        suggestion["draft_text"] = self._decrypt(suggestion["draft_text"])
        return suggestion

    # Autonomous logs operations

    async def log_autonomous_action(
        self,
        action_type: str,
        contact_id: Optional[int] = None,
        suggestion_id: Optional[int] = None,
        details: Optional[str] = None,
        success: bool = True,
    ) -> int:
        """Log an autonomous action.

        Returns:
            Log entry ID
        """
        cursor = await self.conn.execute(
            """
            INSERT INTO autonomous_logs (action_type, contact_id, suggestion_id, details, success)
            VALUES (?, ?, ?, ?, ?)
            RETURNING id
            """,
            (action_type, contact_id, suggestion_id, details, success),
        )
        row = await cursor.fetchone()
        await self._commit()
        return row["id"]

    async def get_autonomous_logs(self, limit: int = 50) -> list[dict]:
        """Get recent autonomous action logs."""
        cursor = await self.conn.execute(
            """
            SELECT al.*, c.name as contact_name
            FROM autonomous_logs al
            LEFT JOIN contacts c ON al.contact_id = c.id
            ORDER BY al.created_at DESC
            LIMIT ?
            """,
            (limit,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def get_autonomous_stats(self, hours: int = 24) -> dict:
        """Get autonomous action statistics for the last N hours."""
        cursor = await self.conn.execute(
            """
            SELECT
                COUNT(*) as total_actions,
                SUM(CASE WHEN action_type = 'auto_send' THEN 1 ELSE 0 END) as auto_sends,
                SUM(CASE WHEN action_type = 'suggestion' THEN 1 ELSE 0 END) as suggestions,
                SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) as successful,
                SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) as failed
            FROM autonomous_logs
            WHERE created_at > datetime('now', '-' || ? || ' hours')
            """,
            (hours,),
        )
        row = await cursor.fetchone()
        return dict(row) if row else {}

    # Contact listing with full details

    async def get_contacts_with_stats(self) -> list[dict]:
        """Get all contacts with their interaction statistics."""
        cursor = await self.conn.execute(
            """
            SELECT
                c.*,
                COALESCE(ip.messages_received, 0) as messages_received,
                COALESCE(ip.messages_sent, 0) as messages_sent,
                COALESCE(ip.reply_rate, 0) as reply_rate,
                COALESCE(ip.total_approvals, 0) as total_approvals,
                COALESCE(ip.total_rejections, 0) as total_rejections,
                COALESCE(ip.total_edits, 0) as total_edits
            FROM contacts c
            LEFT JOIN interaction_patterns ip ON c.id = ip.contact_id
            ORDER BY c.last_message_at DESC
            """
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def __aenter__(self):
        """Async context manager entry."""
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        await self.close()
