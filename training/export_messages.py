#!/usr/bin/env python3
"""Export messages from PigeonAI database for fine-tuning."""

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config.settings import get_settings
from src.storage.database import Database
from src.storage.encryption import EncryptionManager


async def export_messages(
    output_path: Path,
    min_length: int = 3,
    max_length: int = 500,
    personal_only: bool = True,
) -> dict:
    """Export outgoing messages for training.

    Args:
        output_path: Path to save exported messages
        min_length: Minimum message length to include
        max_length: Maximum message length to include
        personal_only: Only export from personal chats (not groups)

    Returns:
        Export statistics
    """
    settings = get_settings()

    # Initialize encryption if key exists
    encryption = None
    try:
        encryption = EncryptionManager()
        if not encryption.has_key():
            encryption = None
    except Exception:
        pass

    db = Database(settings.database_path, encryption)
    await db.connect()

    try:
        # Get all contacts
        contacts = await db.get_all_contacts()

        if personal_only:
            contacts = [c for c in contacts if not c.get('is_group') and not c.get('is_channel')]

        print(f"Found {len(contacts)} contacts to process")

        all_conversations = []
        total_messages = 0
        total_outgoing = 0

        for contact in contacts:
            contact_id = contact['id']
            contact_name = contact.get('name', 'Unknown')

            # Get all messages for this contact
            messages = await db.get_messages(contact_id, limit=10000)

            if not messages:
                continue

            # Sort by time (oldest first)
            messages = sorted(messages, key=lambda m: m['sent_at'])

            conversation = {
                'contact_id': contact_id,
                'contact_name': contact_name,
                'is_group': contact.get('is_group', False),
                'messages': []
            }

            for msg in messages:
                text = msg.get('text', '').strip()

                # Skip empty or too short/long messages
                if not text or len(text) < min_length or len(text) > max_length:
                    continue

                # Skip media-only messages
                if text.startswith('[') and text.endswith(']'):
                    continue

                conversation['messages'].append({
                    'text': text,
                    'is_outgoing': msg['is_outgoing'],
                    'sent_at': msg['sent_at'],
                    'sender_name': msg.get('sender_name'),
                })

                total_messages += 1
                if msg['is_outgoing']:
                    total_outgoing += 1

            if conversation['messages']:
                all_conversations.append(conversation)

        # Save to JSON
        output_path.parent.mkdir(parents=True, exist_ok=True)

        export_data = {
            'exported_at': datetime.utcnow().isoformat(),
            'settings': {
                'min_length': min_length,
                'max_length': max_length,
                'personal_only': personal_only,
            },
            'stats': {
                'total_contacts': len(all_conversations),
                'total_messages': total_messages,
                'total_outgoing': total_outgoing,
            },
            'conversations': all_conversations,
        }

        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(export_data, f, indent=2, ensure_ascii=False)

        print(f"\nExport complete!")
        print(f"  Contacts: {len(all_conversations)}")
        print(f"  Total messages: {total_messages}")
        print(f"  Your messages: {total_outgoing}")
        print(f"  Saved to: {output_path}")

        return export_data['stats']

    finally:
        await db.close()


def main():
    parser = argparse.ArgumentParser(description='Export messages for fine-tuning')
    parser.add_argument(
        '-o', '--output',
        type=Path,
        default=Path('training/data/raw_messages.json'),
        help='Output file path'
    )
    parser.add_argument(
        '--min-length',
        type=int,
        default=3,
        help='Minimum message length (default: 3)'
    )
    parser.add_argument(
        '--max-length',
        type=int,
        default=500,
        help='Maximum message length (default: 500)'
    )
    parser.add_argument(
        '--include-groups',
        action='store_true',
        help='Include group chat messages'
    )

    args = parser.parse_args()

    asyncio.run(export_messages(
        output_path=args.output,
        min_length=args.min_length,
        max_length=args.max_length,
        personal_only=not args.include_groups,
    ))


if __name__ == '__main__':
    main()
