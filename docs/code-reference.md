# Code Reference

A guide to the key files in the codebase and their responsibilities.

## Project Structure

```
telegram-assistant-compound/
├── src/
│   ├── __init__.py
│   ├── main.py                    # Entry point
│   ├── config/
│   │   ├── __init__.py
│   │   └── settings.py            # Configuration management
│   ├── telegram/
│   │   ├── __init__.py
│   │   ├── client.py              # Telegram client wrapper
│   │   └── auth.py                # Authentication flow
│   ├── ai/
│   │   ├── __init__.py
│   │   ├── local_llm.py           # Ollama client
│   │   ├── style_analyzer.py      # Style extraction
│   │   └── reply_generator.py     # Reply creation
│   ├── services/
│   │   ├── __init__.py
│   │   ├── priority_service.py    # Message prioritization
│   │   └── rate_limiter.py        # Send rate limiting
│   ├── storage/
│   │   ├── __init__.py
│   │   ├── database.py            # SQLite database
│   │   ├── encryption.py          # AES-256 encryption
│   │   └── credentials.py         # Keyring storage
│   ├── handlers/
│   │   ├── __init__.py
│   │   └── message_handler.py     # Main orchestrator
│   └── ui/
│       ├── __init__.py
│       └── dashboard.py           # CLI interface
├── tests/                         # Test suite
├── docs/                          # Documentation
├── plans/                         # Project planning docs
├── pyproject.toml                 # Python package config
├── requirements.txt               # Dependencies
└── .env.example                   # Environment template
```

## Core Files

### `src/main.py`

**Purpose:** Application entry point and CLI commands.

**Key Functions:**

```python
async def setup_credentials(dashboard, creds) -> bool
    """Interactive first-time credential setup."""

async def authenticate_telegram(dashboard, creds, settings, api_id, api_hash) -> str
    """Handle Telegram authentication flow."""

async def check_ollama(dashboard, settings) -> bool
    """Verify Ollama is available and model is downloaded."""

async def run_interactive(dashboard, handler, db, settings) -> None
    """Main interactive command loop."""

async def async_main() -> None
    """Async main function that initializes all components."""

def main() -> None
    """CLI entry point using Click."""
```

**Flow:**
1. Load settings from `.env`
2. Check/setup credentials
3. Authenticate with Telegram
4. Initialize database
5. Start interactive loop

---

### `src/config/settings.py`

**Purpose:** Pydantic-based configuration management.

**Key Class:**

```python
class Settings(BaseSettings):
    """Application settings loaded from environment."""

    # Telegram
    telegram_api_id: Optional[int]
    telegram_api_hash: Optional[str]
    telegram_phone: Optional[str]

    # LLM
    ollama_model: str = "llama3.1:8b"
    ollama_host: str = "http://localhost:11434"

    # Auto-reply
    auto_reply_enabled: bool = True
    confidence_threshold: float = 0.85

    # Rate limiting
    rate_limit_messages_per_minute: int = 20
    rate_limit_burst: int = 5

    # Paths
    data_dir: Path
    database_path: Path

    class Config:
        env_file = ".env"
```

**Usage:**
```python
settings = get_settings()
print(settings.ollama_model)  # "llama3.1:8b"
```

---

### `src/telegram/client.py`

**Purpose:** Wrapper around Telethon for Telegram API access.

**Key Class:**

```python
class TelegramAssistant:
    """High-level Telegram client."""

    def __init__(self, api_id: int, api_hash: str, session_string: str):
        self.client = TelegramClient(...)

    async def connect(self) -> bool:
        """Connect to Telegram servers."""

    async def get_me(self) -> User:
        """Get current user info."""

    async def get_dialogs(self, limit: int = 100) -> List[Dialog]:
        """Get list of chats."""

    async def get_messages(self, chat_id: int, limit: int = 100) -> List[Message]:
        """Get messages from a chat."""

    async def send_message(self, chat_id: int, text: str) -> Message:
        """Send a message to a chat."""

    async def listen_for_messages(self, callback: Callable) -> None:
        """Listen for incoming messages in real-time."""
```

**Example:**
```python
telegram = TelegramAssistant(api_id, api_hash, session)
await telegram.connect()
messages = await telegram.get_messages(chat_id=123456, limit=50)
```

---

### `src/telegram/auth.py`

**Purpose:** Handle Telegram authentication flow.

**Key Class:**

```python
class TelegramAuthenticator:
    """Handles phone + code + 2FA authentication."""

    def __init__(self, api_id: int, api_hash: str):
        ...

    async def authenticate(
        self,
        phone: str,
        code_callback: Callable,
        password_callback: Optional[Callable] = None,
    ) -> str:
        """
        Complete authentication flow.

        Returns:
            Session string for future connections.
        """
```

**Flow:**
1. Send code to phone
2. User enters code via callback
3. If 2FA enabled, prompt for password
4. Return session string

---

### `src/ai/local_llm.py`

**Purpose:** Interface with Ollama server.

**Key Class:**

```python
class OllamaClient:
    """Client for local Ollama LLM server."""

    def __init__(self, model: str = "llama3.1:8b", host: str = "http://localhost:11434"):
        ...

    async def is_available(self) -> bool:
        """Check if Ollama server is running and model is available."""

    async def pull_model(self) -> bool:
        """Download the model if not present."""

    async def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 500,
    ) -> str:
        """Generate text from a prompt."""

    async def chat(
        self,
        messages: List[Dict[str, str]],
        system: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 500,
    ) -> str:
        """Chat-style completion with conversation history."""
```

**Example:**
```python
llm = OllamaClient(model="llama3.1:8b")
response = await llm.generate(
    prompt="Reply to: hey what's up?",
    system="You text casually with no caps.",
)
```

---

### `src/ai/style_analyzer.py`

**Purpose:** Extract texting style patterns from messages.

**Key Class:**

```python
class StyleAnalyzer:
    """Analyzes message patterns to understand writing style."""

    def __init__(self, llm_client: Optional[OllamaClient] = None):
        ...

    def analyze_basic(self, messages: List[str]) -> Dict[str, Any]:
        """
        Extract basic patterns without LLM.

        Returns:
            {
                "avg_message_length": int,
                "emoji_frequency": float,
                "top_emojis": List[str],
                "capitalization": str,
                "punctuation": Dict[str, float],
                "common_words": List[str],
            }
        """

    async def analyze_with_llm(self, messages: List[str]) -> Dict[str, Any]:
        """
        Use LLM for deeper style analysis.

        Returns:
            {
                "tone": str,
                "vocabulary_level": str,
                "personality_traits": List[str],
                "writing_quirks": List[str],
            }
        """

    async def create_full_profile(self, messages: List[str]) -> Dict[str, Any]:
        """Combine basic and LLM analysis."""

    def summarize_style(self, profile: Dict[str, Any]) -> str:
        """Generate human-readable style summary."""
```

**Extracted Patterns:**

| Pattern | Type | Example |
|---------|------|---------|
| `avg_message_length` | int | 8 |
| `emoji_frequency` | float | 0.35 |
| `top_emojis` | list | ["😂", "🔥", "👍"] |
| `capitalization` | str | "rarely_capitalize" |
| `punctuation` | dict | {"periods": 0.05, "exclamation": 0.15} |
| `tone` | str | "casual, friendly" |

---

### `src/ai/reply_generator.py`

**Purpose:** Generate replies matching user's style.

**Key Class:**

```python
class ReplyGenerator:
    """Generates replies that match user's writing style."""

    def __init__(self, llm_client: OllamaClient, style_analyzer: StyleAnalyzer):
        ...

    async def generate_reply(
        self,
        message: str,
        context: List[Dict[str, str]],
        style_profile: Dict[str, Any],
    ) -> Tuple[str, float]:
        """
        Generate a reply matching the style profile.

        Args:
            message: The message to reply to
            context: Previous messages in conversation
            style_profile: User's style characteristics

        Returns:
            (reply_text, confidence_score)
        """

    def build_system_prompt(self, style_profile: Dict[str, Any]) -> str:
        """Create system prompt from style profile."""

    def calculate_confidence(
        self,
        reply: str,
        style_profile: Dict[str, Any],
        original_message: str,
    ) -> float:
        """Calculate confidence score (0.0 to 1.0)."""

    def should_auto_reply(
        self,
        confidence: float,
        threshold: float = 0.85,
    ) -> bool:
        """Determine if reply should be auto-sent."""
```

**Example:**
```python
reply, confidence = await generator.generate_reply(
    message="yo you free tonight?",
    context=last_10_messages,
    style_profile=profile,
)
# reply: "yea should be what's up"
# confidence: 0.89
```

---

### `src/services/priority_service.py`

**Purpose:** Calculate message urgency scores.

**Key Class:**

```python
class PriorityScorer:
    """Calculates priority scores for incoming messages."""

    # Keyword sets
    URGENT_KEYWORDS = {"urgent", "asap", "emergency", "help", "now", ...}
    RESPONSE_EXPECTED = {"?", "what", "when", "where", "how", "why", ...}
    LOW_PRIORITY_KEYWORDS = {"fyi", "no rush", "whenever", ...}

    def calculate(
        self,
        message: str,
        sender_importance: float = 0.5,
        message_age_minutes: int = 0,
    ) -> float:
        """
        Calculate priority score (0.0 to 1.0).

        Score = (urgency × 0.30) + (response_needed × 0.25) +
                (sender_importance × 0.25) + (recency × 0.15) -
                (low_priority_penalty × 0.05)
        """

    def categorize(self, score: float) -> str:
        """
        Categorize by score.

        Returns: "critical" | "urgent" | "normal" | "low"
        """
```

**Score Ranges:**

| Score | Category | Meaning |
|-------|----------|---------|
| 0.8-1.0 | Critical | Needs immediate attention |
| 0.6-0.8 | Urgent | Should respond soon |
| 0.4-0.6 | Normal | Regular conversation |
| 0.0-0.4 | Low | No rush to respond |

---

### `src/services/rate_limiter.py`

**Purpose:** Prevent Telegram rate limit violations.

**Key Classes:**

```python
class RateLimiter:
    """Global rate limiter using token bucket algorithm."""

    def __init__(
        self,
        messages_per_minute: int = 20,
        burst_limit: int = 5,
    ):
        ...

    async def acquire(self) -> bool:
        """Wait until a token is available."""

    def can_send_now(self) -> bool:
        """Check if sending is allowed without waiting."""


class PerChatRateLimiter:
    """Per-chat rate limiting."""

    def __init__(self, messages_per_minute: int = 3):
        ...

    async def can_send(self, chat_id: int) -> bool:
        """Check if can send to specific chat."""

    async def record_send(self, chat_id: int) -> None:
        """Record that a message was sent."""
```

**Limits:**
- Global: 20 messages/minute
- Burst: 5 messages quickly
- Per-chat: 3 messages/minute

---

### `src/storage/database.py`

**Purpose:** SQLite database with optional encryption.

**Key Class:**

```python
class Database:
    """Async SQLite database for message storage."""

    def __init__(
        self,
        db_path: Path,
        encryption_manager: Optional[EncryptionManager] = None,
    ):
        ...

    async def connect(self) -> None:
        """Initialize database and create tables."""

    # Contact operations
    async def save_contact(self, contact: Dict) -> int
    async def get_contact(self, telegram_id: str) -> Optional[Dict]
    async def update_contact_importance(self, telegram_id: str, score: float) -> None

    # Message operations
    async def save_message(self, message: Dict) -> int
    async def get_messages(self, contact_id: int, limit: int = 100) -> List[Dict]
    async def get_message_count(self) -> int
    async def get_outgoing_messages(self, limit: int = 1000) -> List[str]

    # Reply operations
    async def save_draft_reply(self, message_id: int, draft: str, confidence: float) -> int
    async def save_sent_reply(self, message_id: int, text: str, confidence: float) -> int
    async def get_pending_replies(self) -> List[Dict]
    async def mark_reply_sent(self, reply_id: int) -> None

    # Style operations
    async def save_style_profile(self, profile: Dict) -> None
    async def get_style_profile(self) -> Optional[Dict]
```

**Tables:**
- `contacts` - People you chat with
- `messages` - Encrypted message storage
- `replies` - Generated/sent replies
- `style_profiles` - Your style analysis

---

### `src/storage/encryption.py`

**Purpose:** AES-256 encryption for message content.

**Key Class:**

```python
class EncryptionManager:
    """Handles encryption/decryption of sensitive data."""

    def __init__(self, password: str, salt_path: Path):
        """
        Initialize with password and salt.

        Uses PBKDF2 with 480,000 iterations for key derivation.
        """

    def encrypt(self, plaintext: str) -> str:
        """Encrypt string, return base64-encoded ciphertext."""

    def decrypt(self, ciphertext: str) -> str:
        """Decrypt base64-encoded ciphertext."""
```

**Algorithm:**
- Encryption: AES-256 (Fernet)
- Key derivation: PBKDF2 with SHA256
- Iterations: 480,000
- Salt: Random, stored in `data/.salt`

---

### `src/storage/credentials.py`

**Purpose:** Secure credential storage using OS keyring.

**Key Class:**

```python
class CredentialManager:
    """Manages credentials in OS keyring."""

    SERVICE_NAME = "telegram-ai-assistant"

    def store_api_id(self, api_id: int) -> None
    def get_api_id(self) -> Optional[int]

    def store_api_hash(self, api_hash: str) -> None
    def get_api_hash(self) -> Optional[str]

    def store_session_string(self, session: str) -> None
    def get_session_string(self) -> Optional[str]

    def store_encryption_key(self, key: str) -> None
    def get_encryption_key(self) -> Optional[str]

    def is_configured(self) -> bool:
        """Check if all required credentials are stored."""

    def clear_all(self) -> None:
        """Remove all stored credentials."""
```

**Storage Locations:**
- macOS: Keychain
- Windows: Credential Manager
- Linux: Secret Service (GNOME Keyring)

---

### `src/handlers/message_handler.py`

**Purpose:** Central orchestrator that ties everything together.

**Key Class:**

```python
class MessageHandler:
    """Coordinates message processing pipeline."""

    def __init__(
        self,
        telegram_client: TelegramAssistant,
        database: Database,
        settings: Settings,
    ):
        ...

    async def initialize(self) -> None:
        """Initialize LLM client and style analyzer."""

    async def handle_incoming_message(self, message: Message) -> None:
        """
        Process an incoming message:
        1. Store in database
        2. Calculate priority
        3. Generate reply
        4. Decide: auto-send or draft
        """

    async def sync_all_chats(self) -> Dict[str, int]:
        """
        Sync messages from all chats.

        Returns:
            {"chats_synced": int, "total_messages": int, "errors": int}
        """

    async def update_style_profile(self) -> Dict[str, Any]:
        """Re-analyze style from stored messages."""

    async def send_pending_reply(self, reply_id: int) -> bool:
        """Send a draft reply."""

    async def start_listening(self) -> None:
        """Start real-time message listener."""

    def set_callbacks(
        self,
        on_message: Callable,
        on_reply: Callable,
    ) -> None:
        """Set callbacks for UI updates."""
```

---

### `src/ui/dashboard.py`

**Purpose:** Rich-based CLI interface.

**Key Class:**

```python
class Dashboard:
    """Terminal UI using Rich library."""

    def __init__(self):
        self.console = Console()

    def print_header(self) -> None:
        """Display welcome banner."""

    def print_help(self) -> None:
        """Show available commands."""

    def print_status(
        self,
        connected: bool,
        llm_available: bool,
        auto_reply: bool,
    ) -> None:
        """Display current status."""

    def print_stats(self) -> None:
        """Show message statistics."""

    def print_recent_messages(self) -> None:
        """Display recent messages."""

    def print_pending_replies(self, replies: List[Dict]) -> None:
        """Show pending draft replies."""

    def log_message(self, message: str, chat: str) -> None:
        """Log incoming message to console."""

    def log_reply(
        self,
        original: str,
        reply: str,
        confidence: float,
        auto_sent: bool,
    ) -> None:
        """Log generated reply."""

    def log_info(self, message: str) -> None
    def log_error(self, message: str) -> None
    def log_warning(self, message: str) -> None

    def prompt_input(self, prompt: str) -> str:
        """Get user input."""

    def prompt_password(self, prompt: str) -> str:
        """Get password input (hidden)."""

    def confirm(self, message: str) -> bool:
        """Get yes/no confirmation."""
```

---

## Test Files

### `tests/test_priority.py`
Tests for priority scoring logic.

### `tests/test_style_analyzer.py`
Tests for style extraction.

### `tests/test_rate_limiter.py`
Tests for rate limiting.

### `tests/test_database.py`
Tests for database operations.

### `tests/test_encryption.py`
Tests for encryption/decryption.

## Running Tests

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=src

# Run specific test file
pytest tests/test_priority.py

# Run specific test
pytest tests/test_priority.py::test_urgent_keywords
```
