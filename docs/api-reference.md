# API Reference

Internal APIs and classes for developers extending the assistant.

## Core Classes

### TelegramAssistant

**Module:** `src/telegram/client.py`

Wrapper around Telethon for Telegram API access.

```python
from src.telegram.client import TelegramAssistant

# Initialize
assistant = TelegramAssistant(
    api_id=12345678,
    api_hash="your_api_hash",
    session_string="session_string_from_auth",
)

# Connect
await assistant.connect()

# Get current user
me = await assistant.get_me()
print(f"Logged in as {me.first_name}")

# Disconnect when done
await assistant.disconnect()
```

#### Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `connect()` | - | `bool` | Connect to Telegram servers |
| `disconnect()` | - | `None` | Disconnect from Telegram |
| `get_me()` | - | `User` | Get current user info |
| `get_dialogs(limit)` | `limit: int = 100` | `List[Dialog]` | Get list of chats |
| `get_messages(chat_id, limit)` | `chat_id: int`, `limit: int = 100` | `List[Message]` | Get messages from chat |
| `send_message(chat_id, text)` | `chat_id: int`, `text: str` | `Message` | Send a message |
| `listen_for_messages(callback)` | `callback: Callable` | `None` | Start message listener |

---

### TelegramAuthenticator

**Module:** `src/telegram/auth.py`

Handles Telegram authentication flow.

```python
from src.telegram.auth import TelegramAuthenticator

auth = TelegramAuthenticator(
    api_id=12345678,
    api_hash="your_api_hash",
)

async def get_code():
    return input("Enter code: ")

async def get_password():
    return getpass("Enter 2FA password: ")

session = await auth.authenticate(
    phone="+1234567890",
    code_callback=get_code,
    password_callback=get_password,
)
```

#### Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `authenticate(phone, code_callback, password_callback)` | `phone: str`, `code_callback: Callable`, `password_callback: Optional[Callable]` | `str` | Complete auth flow, returns session string |

---

### OllamaClient

**Module:** `src/ai/local_llm.py`

Interface for local Ollama LLM server.

```python
from src.ai.local_llm import OllamaClient

llm = OllamaClient(
    model="llama3.1:8b",
    host="http://localhost:11434",
)

# Check availability
if await llm.is_available():
    # Simple generation
    response = await llm.generate(
        prompt="Reply to: hey what's up?",
        system="You text casually.",
        temperature=0.7,
        max_tokens=150,
    )

    # Chat-style completion
    response = await llm.chat(
        messages=[
            {"role": "user", "content": "hey"},
            {"role": "assistant", "content": "sup"},
            {"role": "user", "content": "what you up to?"},
        ],
        system="You text casually.",
    )
```

#### Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `is_available()` | - | `bool` | Check if Ollama is running |
| `pull_model()` | - | `bool` | Download the model |
| `generate(prompt, system, temperature, max_tokens)` | `prompt: str`, `system: Optional[str]`, `temperature: float = 0.7`, `max_tokens: int = 500` | `str` | Generate text |
| `chat(messages, system, temperature, max_tokens)` | `messages: List[Dict]`, `system: Optional[str]`, `temperature: float = 0.7`, `max_tokens: int = 500` | `str` | Chat completion |

---

### StyleAnalyzer

**Module:** `src/ai/style_analyzer.py`

Extracts writing style patterns from messages.

```python
from src.ai.style_analyzer import StyleAnalyzer
from src.ai.local_llm import OllamaClient

llm = OllamaClient()
analyzer = StyleAnalyzer(llm_client=llm)

messages = [
    "yo what's good",
    "lol that's crazy",
    "yea im down for that",
    "ngl that sounds fun 🔥",
]

# Basic analysis (no LLM)
basic = analyzer.analyze_basic(messages)
# {
#     "avg_message_length": 4,
#     "emoji_frequency": 0.25,
#     "top_emojis": ["🔥"],
#     "capitalization": "rarely_capitalize",
#     ...
# }

# Full analysis (with LLM)
profile = await analyzer.create_full_profile(messages)

# Human-readable summary
summary = analyzer.summarize_style(profile)
# "casual, friendly tone. Rarely uses capitals..."
```

#### Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `analyze_basic(messages)` | `messages: List[str]` | `Dict[str, Any]` | Extract patterns without LLM |
| `analyze_with_llm(messages)` | `messages: List[str]` | `Dict[str, Any]` | Deep analysis with LLM |
| `create_full_profile(messages)` | `messages: List[str]` | `Dict[str, Any]` | Combined analysis |
| `summarize_style(profile)` | `profile: Dict[str, Any]` | `str` | Human-readable summary |

#### Style Profile Schema

```python
{
    # Quantitative metrics
    "avg_message_length": int,      # Average words per message
    "emoji_frequency": float,        # 0.0 to 1.0
    "top_emojis": List[str],        # Most used emojis
    "capitalization": str,           # "always", "sentences", "rarely", "never"
    "punctuation": {
        "periods": float,            # Usage frequency
        "exclamation": float,
        "question": float,
    },
    "common_words": List[str],      # Frequently used words

    # Qualitative analysis (from LLM)
    "tone": str,                     # "casual", "formal", "playful", etc.
    "vocabulary_level": str,         # "simple", "moderate", "complex"
    "personality_traits": List[str], # ["friendly", "humorous", ...]
    "writing_quirks": List[str],     # Unique patterns

    # Metadata
    "sample_count": int,             # Number of messages analyzed
    "updated_at": str,               # ISO timestamp
}
```

---

### ReplyGenerator

**Module:** `src/ai/reply_generator.py`

Generates replies matching user's style.

```python
from src.ai.reply_generator import ReplyGenerator
from src.ai.local_llm import OllamaClient
from src.ai.style_analyzer import StyleAnalyzer

llm = OllamaClient()
analyzer = StyleAnalyzer(llm)
generator = ReplyGenerator(llm_client=llm, style_analyzer=analyzer)

# Generate a reply
reply, confidence = await generator.generate_reply(
    message="yo you free tonight?",
    context=[
        {"role": "user", "content": "hey"},
        {"role": "assistant", "content": "what's good"},
    ],
    style_profile=style_profile,
)
# reply: "yea should be what's up"
# confidence: 0.87

# Check if should auto-send
if generator.should_auto_reply(confidence, threshold=0.85):
    # Send automatically
    pass
```

#### Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `generate_reply(message, context, style_profile)` | `message: str`, `context: List[Dict]`, `style_profile: Dict` | `Tuple[str, float]` | Generate reply with confidence |
| `build_system_prompt(style_profile)` | `style_profile: Dict[str, Any]` | `str` | Create system prompt from style |
| `calculate_confidence(reply, style_profile, original_message)` | `reply: str`, `style_profile: Dict`, `original_message: str` | `float` | Calculate confidence score |
| `should_auto_reply(confidence, threshold)` | `confidence: float`, `threshold: float = 0.85` | `bool` | Determine if auto-send |

---

### PriorityScorer

**Module:** `src/services/priority_service.py`

Calculates message urgency scores.

```python
from src.services.priority_service import PriorityScorer

scorer = PriorityScorer()

# Calculate priority
score = scorer.calculate(
    message="URGENT: Need your help ASAP!",
    sender_importance=0.8,  # VIP contact
    message_age_minutes=5,
)
# score: 0.92 (critical)

# Get category
category = scorer.categorize(score)
# category: "critical"
```

#### Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `calculate(message, sender_importance, message_age_minutes)` | `message: str`, `sender_importance: float = 0.5`, `message_age_minutes: int = 0` | `float` | Calculate priority (0.0-1.0) |
| `categorize(score)` | `score: float` | `str` | Get category name |

#### Constants

```python
URGENT_KEYWORDS = {"urgent", "asap", "emergency", "help", "now", "important", "critical"}
RESPONSE_EXPECTED = {"?", "what", "when", "where", "how", "why", "can you", "could you"}
LOW_PRIORITY_KEYWORDS = {"fyi", "no rush", "whenever", "just wanted", "btw"}
```

---

### RateLimiter

**Module:** `src/services/rate_limiter.py`

Prevents Telegram rate limit violations.

```python
from src.services.rate_limiter import RateLimiter, PerChatRateLimiter

# Global limiter
global_limiter = RateLimiter(
    messages_per_minute=20,
    burst_limit=5,
)

# Wait for permission
await global_limiter.acquire()
# Now safe to send

# Per-chat limiter
chat_limiter = PerChatRateLimiter(messages_per_minute=3)

if await chat_limiter.can_send(chat_id=123456):
    # Send message
    await chat_limiter.record_send(chat_id=123456)
```

#### RateLimiter Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `acquire()` | - | `bool` | Wait until can send |
| `can_send_now()` | - | `bool` | Check without waiting |

#### PerChatRateLimiter Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `can_send(chat_id)` | `chat_id: int` | `bool` | Check if can send to chat |
| `record_send(chat_id)` | `chat_id: int` | `None` | Record a sent message |

---

### Database

**Module:** `src/storage/database.py`

SQLite database with optional encryption.

```python
from src.storage.database import Database
from src.storage.encryption import EncryptionManager
from pathlib import Path

# With encryption
encryption = EncryptionManager(
    password="your_key",
    salt_path=Path("data/.salt"),
)
db = Database(
    db_path=Path("data/assistant.db"),
    encryption_manager=encryption,
)

# Without encryption
db = Database(db_path=Path("data/assistant.db"))

await db.connect()

# Save a contact
contact_id = await db.save_contact({
    "telegram_id": "123456789",
    "name": "John Doe",
    "category": "normal",
    "importance_score": 0.5,
})

# Save a message
message_id = await db.save_message({
    "telegram_msg_id": "msg_123",
    "contact_id": contact_id,
    "text": "Hello!",  # Will be encrypted
    "is_outgoing": False,
    "priority_score": 0.5,
})

# Get messages
messages = await db.get_messages(contact_id, limit=100)

# Get style profile
profile = await db.get_style_profile()

await db.close()
```

#### Contact Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `save_contact(contact)` | `contact: Dict` | `int` | Save contact, return ID |
| `get_contact(telegram_id)` | `telegram_id: str` | `Optional[Dict]` | Get contact by Telegram ID |
| `update_contact_importance(telegram_id, score)` | `telegram_id: str`, `score: float` | `None` | Update importance |

#### Message Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `save_message(message)` | `message: Dict` | `int` | Save message, return ID |
| `get_messages(contact_id, limit)` | `contact_id: int`, `limit: int = 100` | `List[Dict]` | Get messages for contact |
| `get_message_count()` | - | `int` | Total message count |
| `get_outgoing_messages(limit)` | `limit: int = 1000` | `List[str]` | Get your sent messages |

#### Reply Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `save_draft_reply(message_id, draft, confidence)` | `message_id: int`, `draft: str`, `confidence: float` | `int` | Save draft reply |
| `save_sent_reply(message_id, text, confidence)` | `message_id: int`, `text: str`, `confidence: float` | `int` | Save sent reply |
| `get_pending_replies()` | - | `List[Dict]` | Get all draft replies |
| `mark_reply_sent(reply_id)` | `reply_id: int` | `None` | Mark reply as sent |

#### Style Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `save_style_profile(profile)` | `profile: Dict` | `None` | Save/update style profile |
| `get_style_profile()` | - | `Optional[Dict]` | Get current style profile |

---

### EncryptionManager

**Module:** `src/storage/encryption.py`

AES-256 encryption for sensitive data.

```python
from src.storage.encryption import EncryptionManager
from pathlib import Path

encryption = EncryptionManager(
    password="your_secret_key",
    salt_path=Path("data/.salt"),
)

# Encrypt
ciphertext = encryption.encrypt("Hello, World!")
# "gAAAAABk..."

# Decrypt
plaintext = encryption.decrypt(ciphertext)
# "Hello, World!"
```

#### Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `encrypt(plaintext)` | `plaintext: str` | `str` | Encrypt string |
| `decrypt(ciphertext)` | `ciphertext: str` | `str` | Decrypt string |

---

### CredentialManager

**Module:** `src/storage/credentials.py`

Secure credential storage in OS keyring.

```python
from src.storage.credentials import CredentialManager

creds = CredentialManager()

# Store credentials
creds.store_api_id(12345678)
creds.store_api_hash("your_api_hash")
creds.store_session_string("session_string")
creds.store_encryption_key("encryption_key")

# Retrieve credentials
api_id = creds.get_api_id()
api_hash = creds.get_api_hash()
session = creds.get_session_string()
key = creds.get_encryption_key()

# Check if configured
if creds.is_configured():
    # All required credentials present
    pass

# Clear all credentials
creds.clear_all()
```

#### Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `store_api_id(api_id)` | `api_id: int` | `None` | Store API ID |
| `get_api_id()` | - | `Optional[int]` | Get API ID |
| `store_api_hash(api_hash)` | `api_hash: str` | `None` | Store API hash |
| `get_api_hash()` | - | `Optional[str]` | Get API hash |
| `store_session_string(session)` | `session: str` | `None` | Store session |
| `get_session_string()` | - | `Optional[str]` | Get session |
| `store_encryption_key(key)` | `key: str` | `None` | Store encryption key |
| `get_encryption_key()` | - | `Optional[str]` | Get encryption key |
| `is_configured()` | - | `bool` | Check if all required present |
| `clear_all()` | - | `None` | Remove all credentials |

---

### MessageHandler

**Module:** `src/handlers/message_handler.py`

Central orchestrator for message processing.

```python
from src.handlers.message_handler import MessageHandler
from src.telegram.client import TelegramAssistant
from src.storage.database import Database
from src.config.settings import get_settings

handler = MessageHandler(
    telegram_client=telegram,
    database=db,
    settings=get_settings(),
)

await handler.initialize()

# Set UI callbacks
handler.set_callbacks(
    on_message=lambda msg, chat: print(f"New: {msg}"),
    on_reply=lambda msg, reply, conf: print(f"Reply: {reply}"),
)

# Sync all chats
results = await handler.sync_all_chats()
# {"chats_synced": 23, "total_messages": 1247, "errors": 0}

# Update style profile
profile = await handler.update_style_profile()

# Send a pending reply
success = await handler.send_pending_reply(reply_id=123)

# Start listening
await handler.start_listening()
```

#### Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `initialize()` | - | `None` | Initialize LLM and analyzer |
| `handle_incoming_message(message)` | `message: Message` | `None` | Process incoming message |
| `sync_all_chats()` | - | `Dict[str, int]` | Sync all chats |
| `update_style_profile()` | - | `Dict[str, Any]` | Re-analyze style |
| `send_pending_reply(reply_id)` | `reply_id: int` | `bool` | Send a draft reply |
| `start_listening()` | - | `None` | Start message listener |
| `set_callbacks(on_message, on_reply)` | `on_message: Callable`, `on_reply: Callable` | `None` | Set UI callbacks |

---

### Dashboard

**Module:** `src/ui/dashboard.py`

CLI interface using Rich library.

```python
from src.ui.dashboard import Dashboard

dashboard = Dashboard()

# Display elements
dashboard.print_header()
dashboard.print_help()
dashboard.print_status(connected=True, llm_available=True, auto_reply=True)
dashboard.print_stats()

# Logging
dashboard.log_info("Starting sync...")
dashboard.log_error("Connection failed")
dashboard.log_warning("Rate limited")
dashboard.log_message("Hey!", "Alex")
dashboard.log_reply("Hey!", "sup", confidence=0.89, auto_sent=True)

# User input
name = dashboard.prompt_input("Enter your name:")
password = dashboard.prompt_password("Enter password:")
confirmed = dashboard.confirm("Proceed?")
```

#### Methods

| Method | Parameters | Returns | Description |
|--------|------------|---------|-------------|
| `print_header()` | - | `None` | Display welcome banner |
| `print_help()` | - | `None` | Show available commands |
| `print_status(connected, llm_available, auto_reply)` | `connected: bool`, `llm_available: bool`, `auto_reply: bool` | `None` | Display status |
| `print_stats()` | - | `None` | Show statistics |
| `print_recent_messages()` | - | `None` | Display recent messages |
| `print_pending_replies(replies)` | `replies: List[Dict]` | `None` | Show pending drafts |
| `log_info(message)` | `message: str` | `None` | Info log |
| `log_error(message)` | `message: str` | `None` | Error log |
| `log_warning(message)` | `message: str` | `None` | Warning log |
| `log_message(message, chat)` | `message: str`, `chat: str` | `None` | Log incoming message |
| `log_reply(original, reply, confidence, auto_sent)` | `original: str`, `reply: str`, `confidence: float`, `auto_sent: bool` | `None` | Log generated reply |
| `prompt_input(prompt)` | `prompt: str` | `str` | Get user input |
| `prompt_password(prompt)` | `prompt: str` | `str` | Get hidden input |
| `confirm(message)` | `message: str` | `bool` | Yes/no confirmation |

---

## Settings Class

**Module:** `src/config/settings.py`

```python
from src.config.settings import get_settings, Settings

settings = get_settings()

# Access settings
print(settings.telegram_api_id)
print(settings.ollama_model)
print(settings.confidence_threshold)
```

#### Properties

| Property | Type | Default | Description |
|----------|------|---------|-------------|
| `telegram_api_id` | `Optional[int]` | `None` | Telegram API ID |
| `telegram_api_hash` | `Optional[str]` | `None` | Telegram API hash |
| `telegram_phone` | `Optional[str]` | `None` | Phone number |
| `ollama_model` | `str` | `"llama3.1:8b"` | LLM model |
| `ollama_host` | `str` | `"http://localhost:11434"` | Ollama URL |
| `auto_reply_enabled` | `bool` | `True` | Enable auto-reply |
| `confidence_threshold` | `float` | `0.85` | Min confidence |
| `rate_limit_messages_per_minute` | `int` | `20` | Global rate limit |
| `rate_limit_burst` | `int` | `5` | Burst limit |
| `data_dir` | `Path` | `./data` | Data directory |
| `database_path` | `Path` | `./data/assistant.db` | Database path |
| `log_level` | `str` | `"INFO"` | Logging level |
