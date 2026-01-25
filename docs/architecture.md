# Architecture

## System Overview

The Telegram AI Assistant is built with a modular architecture that separates concerns into distinct layers:

```
┌─────────────────────────────────────────────────────────────────────┐
│                         USER INTERFACE                               │
│                        (src/ui/dashboard.py)                        │
│                     Rich CLI with commands                           │
└─────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│                       ORCHESTRATION LAYER                            │
│                  (src/handlers/message_handler.py)                   │
│              Coordinates all components, handles events              │
└─────────────────────────────────────────────────────────────────────┘
                                   │
          ┌────────────────────────┼────────────────────────┐
          ▼                        ▼                        ▼
┌──────────────────┐    ┌──────────────────┐    ┌──────────────────┐
│  TELEGRAM LAYER  │    │    AI LAYER      │    │  SERVICES LAYER  │
│                  │    │                  │    │                  │
│ • client.py      │    │ • local_llm.py   │    │ • priority.py    │
│ • auth.py        │    │ • style_analyzer │    │ • rate_limiter   │
│                  │    │ • reply_generator│    │                  │
└──────────────────┘    └──────────────────┘    └──────────────────┘
          │                        │                        │
          └────────────────────────┼────────────────────────┘
                                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│                         STORAGE LAYER                                │
│                                                                      │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐              │
│  │ database.py │    │encryption.py│    │credentials.py│             │
│  │  (SQLite)   │    │  (AES-256)  │    │  (Keyring)  │              │
│  └─────────────┘    └─────────────┘    └─────────────┘              │
└─────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│                        CONFIGURATION                                 │
│                     (src/config/settings.py)                        │
│                   Pydantic settings from .env                        │
└─────────────────────────────────────────────────────────────────────┘
```

## Component Details

### 1. User Interface Layer

**File:** `src/ui/dashboard.py`

The CLI interface built with [Rich](https://github.com/Textualize/rich) library.

**Responsibilities:**
- Display status, stats, and messages
- Handle user commands (sync, listen, style, etc.)
- Show real-time message notifications
- Prompt for input during authentication

**Key Classes:**
- `Dashboard` - Main UI controller

### 2. Orchestration Layer

**File:** `src/handlers/message_handler.py`

The brain that ties everything together.

**Responsibilities:**
- Process incoming messages
- Coordinate style analysis and reply generation
- Decide when to auto-reply vs draft
- Manage message syncing
- Handle callbacks for real-time updates

**Key Classes:**
- `MessageHandler` - Main orchestrator

**Flow:**
```
Incoming Message
      │
      ├─→ Store in database
      ├─→ Calculate priority score
      ├─→ Load style profile
      ├─→ Generate reply
      ├─→ Calculate confidence
      │
      ├─→ confidence >= threshold? → AUTO-SEND
      └─→ confidence < threshold?  → SAVE DRAFT
```

### 3. Telegram Layer

**Files:** `src/telegram/client.py`, `src/telegram/auth.py`

Handles all communication with Telegram servers.

**Why MTProto (Telethon) instead of Bot API?**

| Feature | Bot API | MTProto |
|---------|---------|---------|
| Read personal chats | ❌ No | ✅ Yes |
| Read group history | ❌ Limited | ✅ Full |
| Send as yourself | ❌ No | ✅ Yes |
| File size limit | 50MB | 2GB |

**Key Classes:**
- `TelegramAssistant` - Wrapper around Telethon client
- `TelegramAuthenticator` - Handles phone + code + 2FA flow

**Authentication Flow:**
```
Phone Number → Telegram sends code → User enters code → [2FA if enabled] → Session created
```

### 4. AI Layer

**Files:** `src/ai/local_llm.py`, `src/ai/style_analyzer.py`, `src/ai/reply_generator.py`

The intelligence that learns your style and generates replies.

#### Local LLM Client (`local_llm.py`)

Communicates with Ollama server running locally.

```python
# Example usage
client = OllamaClient(model="llama3.1:8b")
response = await client.generate(
    prompt="Reply to: hey what's up?",
    system="You text casually with no caps and use lol a lot",
)
```

#### Style Analyzer (`style_analyzer.py`)

Extracts patterns from your messages:

| Pattern | Example Detection |
|---------|-------------------|
| Emoji frequency | "Uses emojis in 60% of messages" |
| Top emojis | ["😂", "🔥", "👍"] |
| Average length | "8 words per message" |
| Capitalization | "Rarely uses capitals" |
| Punctuation | "Never uses periods, often uses !" |
| Abbreviations | ["lol", "brb", "idk"] |

#### Reply Generator (`reply_generator.py`)

Creates replies matching your style:

1. Takes conversation context (last 10 messages)
2. Loads your style profile
3. Builds a system prompt describing your style
4. Asks Llama to generate a reply
5. Calculates confidence score based on style match

### 5. Services Layer

**Files:** `src/services/priority_service.py`, `src/services/rate_limiter.py`

Business logic that doesn't fit elsewhere.

#### Priority Scorer

Calculates message urgency (0.0 to 1.0):

```
Score = (urgency × 0.30) + (response_needed × 0.25) +
        (sender_importance × 0.25) + (recency × 0.15) -
        (low_priority_penalty × 0.05)
```

**Categories:**
- `critical` (0.8-1.0): "URGENT", "ASAP", "emergency"
- `urgent` (0.6-0.8): Questions, requests
- `normal` (0.4-0.6): Regular messages
- `low` (0.0-0.4): "FYI", "no rush"

#### Rate Limiter

Prevents Telegram bans by limiting message frequency:

- **Global limit:** 20 messages/minute
- **Burst limit:** 5 messages quickly
- **Per-chat limit:** 3 messages/minute per conversation

Handles `FloodWait` errors gracefully.

### 6. Storage Layer

**Files:** `src/storage/database.py`, `src/storage/encryption.py`, `src/storage/credentials.py`

Secure data persistence.

#### Database Schema

```sql
-- Contacts (people you chat with)
CREATE TABLE contacts (
    id INTEGER PRIMARY KEY,
    telegram_id TEXT UNIQUE,
    name TEXT,
    category TEXT DEFAULT 'normal',      -- vip, important, normal, low, muted
    importance_score REAL DEFAULT 0.5,
    auto_reply_enabled INTEGER DEFAULT 1,
    confidence_threshold REAL DEFAULT 0.85
);

-- Messages (encrypted)
CREATE TABLE messages (
    id INTEGER PRIMARY KEY,
    telegram_msg_id TEXT,
    contact_id INTEGER,
    encrypted_text TEXT,                  -- AES-256 encrypted
    is_outgoing INTEGER,
    priority_score REAL,
    sent_at TEXT
);

-- Generated replies
CREATE TABLE replies (
    id INTEGER PRIMARY KEY,
    message_id INTEGER,
    encrypted_draft TEXT,
    confidence REAL,
    status TEXT DEFAULT 'draft',          -- draft, sent, rejected
    sent_at TEXT
);

-- Your style profile
CREATE TABLE style_profiles (
    id INTEGER PRIMARY KEY,
    tone_analysis TEXT,                   -- JSON
    common_phrases TEXT,                  -- JSON
    emoji_patterns TEXT,                  -- JSON
    avg_message_length INTEGER
);
```

#### Encryption

- **Algorithm:** AES-256 via Fernet
- **Key derivation:** PBKDF2 with 480,000 iterations
- **Salt:** Randomly generated, stored in `data/.salt`

#### Credentials

- **Storage:** OS keyring (macOS Keychain, Windows Credential Manager, Linux Secret Service)
- **What's stored:** API ID, API hash, session string, encryption key

### 7. Configuration Layer

**File:** `src/config/settings.py`

Pydantic-based settings loaded from environment variables and `.env` file.

```python
class Settings(BaseSettings):
    # Telegram
    telegram_api_id: int
    telegram_api_hash: str

    # LLM
    ollama_model: str = "llama3.1:8b"
    ollama_host: str = "http://localhost:11434"

    # Auto-reply
    auto_reply_enabled: bool = True
    confidence_threshold: float = 0.85

    # Rate limiting
    rate_limit_messages_per_minute: int = 20
```

## Data Flow Diagram

```
                                    ┌─────────────┐
                                    │   Telegram  │
                                    │   Servers   │
                                    └──────┬──────┘
                                           │ MTProto
                                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                        YOUR MACHINE                              │
│                                                                  │
│  ┌──────────────┐         ┌──────────────┐                      │
│  │   Telethon   │────────▶│   Message    │                      │
│  │   Client     │         │   Handler    │                      │
│  └──────────────┘         └──────┬───────┘                      │
│                                  │                               │
│         ┌────────────────────────┼────────────────────────┐     │
│         ▼                        ▼                        ▼     │
│  ┌─────────────┐         ┌─────────────┐         ┌───────────┐  │
│  │  Priority   │         │   Style     │         │  SQLite   │  │
│  │  Scorer     │         │  Analyzer   │         │    DB     │  │
│  └─────────────┘         └──────┬──────┘         └───────────┘  │
│                                 │                               │
│                                 ▼                               │
│                         ┌─────────────┐                         │
│                         │   Reply     │                         │
│                         │  Generator  │                         │
│                         └──────┬──────┘                         │
│                                │                                │
│                                ▼                                │
│                         ┌─────────────┐                         │
│                         │   Ollama    │◀──── llama3.1:8b        │
│                         │   Server    │      (4.9 GB model)     │
│                         └─────────────┘                         │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

## Design Decisions

### 1. Async-First Architecture

Everything uses Python's `asyncio` for non-blocking I/O:
- Telegram operations
- Database queries
- LLM inference
- Rate limiting

### 2. Separation of Concerns

Each module has a single responsibility:
- `telegram/` - Only Telegram communication
- `ai/` - Only AI/LLM operations
- `storage/` - Only data persistence
- `services/` - Only business logic

### 3. Privacy by Design

- All messages encrypted at rest
- Credentials in OS keyring, not files
- Local LLM = data never leaves your machine
- No telemetry or analytics

### 4. Graceful Degradation

- Works without encryption (just less secure)
- Works without LLM (no auto-replies, but syncing works)
- Handles rate limits automatically
- Recovers from network disconnections

## File Tree

```
src/
├── __init__.py
├── main.py                 # Entry point, CLI commands
├── config/
│   ├── __init__.py
│   └── settings.py         # Pydantic configuration
├── telegram/
│   ├── __init__.py
│   ├── client.py           # TelegramAssistant class
│   └── auth.py             # TelegramAuthenticator class
├── ai/
│   ├── __init__.py
│   ├── local_llm.py        # OllamaClient class
│   ├── style_analyzer.py   # StyleAnalyzer class
│   └── reply_generator.py  # ReplyGenerator class
├── services/
│   ├── __init__.py
│   ├── priority_service.py # PriorityScorer class
│   └── rate_limiter.py     # RateLimiter, PerChatRateLimiter
├── storage/
│   ├── __init__.py
│   ├── database.py         # Database class (SQLite)
│   ├── encryption.py       # EncryptionManager class
│   └── credentials.py      # CredentialManager class
├── handlers/
│   ├── __init__.py
│   └── message_handler.py  # MessageHandler class
├── ui/
│   ├── __init__.py
│   └── dashboard.py        # Dashboard class (Rich CLI)
└── utils/
    ├── __init__.py
    └── logging.py          # Logging configuration
```
