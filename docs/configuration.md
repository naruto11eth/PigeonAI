# Configuration

All settings and environment variables explained.

## Configuration Sources

The application loads configuration from multiple sources (in order of priority):

1. **Environment variables** (highest priority)
2. **`.env` file** in project root
3. **OS keyring** for sensitive credentials
4. **Default values** (lowest priority)

## Environment Variables

### Telegram Settings

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `TELEGRAM_API_ID` | Yes* | - | Your Telegram API ID (integer) |
| `TELEGRAM_API_HASH` | Yes* | - | Your Telegram API hash (string) |
| `TELEGRAM_PHONE` | No | - | Phone number for faster auth |

*Required if not stored in keyring.

**Getting API credentials:**
1. Go to [my.telegram.org/apps](https://my.telegram.org/apps)
2. Log in with your phone number
3. Create an application
4. Copy `api_id` and `api_hash`

### LLM Settings

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `OLLAMA_MODEL` | No | `llama3.1:8b` | Model to use |
| `OLLAMA_HOST` | No | `http://localhost:11434` | Ollama server URL |

**Available models:**

```bash
# List installed models
ollama list

# Recommended models
ollama pull llama3.1:8b    # Best quality (4.9GB)
ollama pull llama3.2:3b    # Faster, smaller (2GB)
```

### Auto-Reply Settings

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `AUTO_REPLY_ENABLED` | No | `true` | Enable/disable auto-reply |
| `CONFIDENCE_THRESHOLD` | No | `0.85` | Min confidence for auto-send |

**Threshold explained:**
- `0.95` - Very conservative, rarely auto-sends
- `0.85` - Balanced (recommended)
- `0.70` - More auto-sends, occasional mistakes
- `0.50` - Aggressive, may send inappropriate replies

### Rate Limiting

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `RATE_LIMIT_MESSAGES_PER_MINUTE` | No | `20` | Global message limit |
| `RATE_LIMIT_BURST` | No | `5` | Max burst messages |
| `RATE_LIMIT_PER_CHAT` | No | `3` | Per-chat limit/minute |

**Why rate limiting matters:**
- Telegram will temporarily ban accounts that send too fast
- These defaults are safe for normal usage
- Lower them if you get `FloodWaitError`

### Storage Settings

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `DATA_DIR` | No | `./data` | Directory for data files |
| `DATABASE_PATH` | No | `./data/assistant.db` | SQLite database path |

### Logging

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `LOG_LEVEL` | No | `INFO` | Logging verbosity |

**Log levels:** `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`

## Example `.env` File

```bash
# ===================
# TELEGRAM SETTINGS
# ===================
# Get these from https://my.telegram.org/apps
TELEGRAM_API_ID=12345678
TELEGRAM_API_HASH=abcdef1234567890abcdef1234567890

# Optional: pre-fill phone number for auth
# TELEGRAM_PHONE=+1234567890

# ===================
# LLM SETTINGS
# ===================
# Model to use (run 'ollama list' to see available)
OLLAMA_MODEL=llama3.1:8b

# Ollama server URL (default is local)
OLLAMA_HOST=http://localhost:11434

# ===================
# AUTO-REPLY SETTINGS
# ===================
# Enable automatic replies
AUTO_REPLY_ENABLED=true

# Minimum confidence to auto-send (0.0 to 1.0)
CONFIDENCE_THRESHOLD=0.85

# ===================
# RATE LIMITING
# ===================
# Messages per minute (global)
RATE_LIMIT_MESSAGES_PER_MINUTE=20

# Max burst messages
RATE_LIMIT_BURST=5

# ===================
# STORAGE
# ===================
# DATA_DIR=./data
# DATABASE_PATH=./data/assistant.db

# ===================
# LOGGING
# ===================
LOG_LEVEL=INFO
```

## Runtime Configuration

Some settings can be changed at runtime via CLI commands:

### Toggle Auto-Reply

```
> auto on   # Enable auto-reply
> auto off  # Disable auto-reply
```

### Adjust Confidence Threshold

```
> threshold 0.9   # More conservative
> threshold 0.7   # More aggressive
```

### View Current Config

```
> config

Model: llama3.1:8b
Auto-reply: true
Confidence threshold: 0.85
Rate limit: 20/min
```

## Credential Storage

Sensitive credentials are stored in the OS keyring:

| Credential | Keyring Key | Description |
|------------|-------------|-------------|
| API ID | `telegram-ai-assistant/api_id` | Telegram API ID |
| API Hash | `telegram-ai-assistant/api_hash` | Telegram API hash |
| Session | `telegram-ai-assistant/session` | Telegram session string |
| Encryption Key | `telegram-ai-assistant/encryption_key` | Database encryption key |

**Managing keyring credentials:**

```python
from src.storage.credentials import CredentialManager

creds = CredentialManager()

# Store
creds.store_api_id(12345678)
creds.store_api_hash("your_hash_here")

# Retrieve
api_id = creds.get_api_id()
api_hash = creds.get_api_hash()

# Clear all
creds.clear_all()
```

**Keyring locations by OS:**
- macOS: Keychain Access
- Windows: Credential Manager
- Linux: GNOME Keyring / KWallet

## Contact-Specific Settings

Per-contact settings are stored in the database:

```sql
-- Contact settings
UPDATE contacts
SET
    category = 'vip',              -- vip, important, normal, low, muted
    importance_score = 0.9,        -- 0.0 to 1.0
    auto_reply_enabled = 1,        -- 0 or 1
    confidence_threshold = 0.90    -- Override global threshold
WHERE telegram_id = '123456789';
```

**Contact categories:**

| Category | Importance | Description |
|----------|------------|-------------|
| `vip` | 1.0 | Most important contacts |
| `important` | 0.8 | Business/family |
| `normal` | 0.5 | Regular contacts |
| `low` | 0.3 | Acquaintances |
| `muted` | 0.0 | No auto-reply |

## Directory Structure

```
telegram-assistant-compound/
├── .env                    # Your configuration (gitignored)
├── .env.example            # Template for .env
├── data/                   # Created at runtime
│   ├── assistant.db        # SQLite database
│   └── .salt               # Encryption salt
└── session/                # Created at runtime
    └── telegram.session    # Telegram session file
```

## Configuration Precedence

When the same setting is defined in multiple places:

```
Environment Variable  >  .env File  >  Keyring  >  Default Value
```

Example:
```bash
# .env file
TELEGRAM_API_ID=111

# Environment variable (takes precedence)
export TELEGRAM_API_ID=222

# Result: api_id = 222
```

## Validation

Settings are validated using Pydantic:

```python
class Settings(BaseSettings):
    telegram_api_id: Optional[int] = Field(
        default=None,
        ge=1,  # Must be >= 1
    )

    confidence_threshold: float = Field(
        default=0.85,
        ge=0.0,  # Must be >= 0
        le=1.0,  # Must be <= 1
    )
```

Invalid values will raise a validation error at startup.

## Common Issues

### Settings Not Loading

```bash
# Check .env file exists
ls -la .env

# Check environment variables
env | grep TELEGRAM

# Debug: print loaded settings
python -c "from src.config.settings import get_settings; print(get_settings())"
```

### Keyring Access Denied

On Linux, you may need to install a keyring backend:

```bash
# GNOME
sudo apt install gnome-keyring

# KDE
sudo apt install kwalletmanager
```

### Rate Limit Errors

If you see `FloodWaitError`:

1. Lower rate limits in `.env`:
   ```bash
   RATE_LIMIT_MESSAGES_PER_MINUTE=10
   RATE_LIMIT_BURST=3
   ```

2. Wait for the indicated time
3. The app handles this automatically

### Model Not Found

```bash
# Check if model is installed
ollama list

# Pull the model
ollama pull llama3.1:8b

# Verify Ollama is running
curl http://localhost:11434/api/tags
```
