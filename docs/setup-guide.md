# Setup Guide

Complete installation and configuration instructions.

## Prerequisites

Before starting, ensure you have:

- **Python 3.11+** installed
- **macOS, Linux, or Windows**
- **A Telegram account** (with phone number)
- **4-8GB free RAM** (for running the LLM)

### Check Python Version

```bash
python --version
# Should show Python 3.11 or higher
```

If you need to install Python:
- macOS: `brew install python@3.11`
- Ubuntu: `sudo apt install python3.11`
- Windows: Download from [python.org](https://www.python.org/downloads/)

## Step 1: Clone and Setup Project

### Get the Code

```bash
cd ~/Desktop/web3_projects
# If you don't have the repo yet:
# git clone <repo-url> telegram-assistant-compound

cd telegram-assistant-compound
```

### Create Virtual Environment

```bash
# Create venv
python -m venv venv

# Activate it
# macOS/Linux:
source venv/bin/activate

# Windows:
venv\Scripts\activate
```

### Install Dependencies

```bash
# Install the package in editable mode
pip install -e .

# Or use requirements.txt
pip install -r requirements.txt
```

## Step 2: Install Ollama

Ollama is the local LLM server that runs Llama on your machine.

### macOS

```bash
# Using Homebrew
brew install ollama

# Or download from https://ollama.com
```

### Linux

```bash
curl -fsSL https://ollama.com/install.sh | sh
```

### Windows

Download the installer from [ollama.com](https://ollama.com/download/windows)

### Start Ollama Server

```bash
# Start the server (run in background)
ollama serve &

# Verify it's running
curl http://localhost:11434/api/tags
```

### Download the Model

```bash
# Pull Llama 3.1 8B (recommended)
ollama pull llama3.1:8b

# This downloads ~4.9GB - may take a while
```

**Model Options:**

| Model | Size | RAM Needed | Quality |
|-------|------|------------|---------|
| `llama3.1:8b` | 4.9GB | 8GB | Best for quality |
| `llama3.2:3b` | 2.0GB | 4GB | Faster, less accurate |
| `llama3.1:70b` | 40GB | 48GB | Highest quality (overkill) |

We recommend **llama3.1:8b** for the best balance.

## Step 3: Get Telegram API Credentials

You need API credentials to access your messages (not a bot token).

### Create a Telegram Application

1. Go to [my.telegram.org/apps](https://my.telegram.org/apps)
2. Log in with your phone number
3. Click "API development tools"
4. Fill out the form:
   - **App title**: Any name (e.g., "My Assistant")
   - **Short name**: Any short name
   - **Platform**: Desktop
   - **Description**: Optional
5. Click "Create application"
6. Copy your **api_id** and **api_hash**

**Important:** Keep these credentials secret. Never share them.

## Step 4: Configure Environment

### Create .env File

```bash
# Copy the example
cp .env.example .env

# Edit with your credentials
nano .env  # or use any text editor
```

### Required Settings

```bash
# .env file

# Telegram API (REQUIRED)
TELEGRAM_API_ID=your_api_id_here
TELEGRAM_API_HASH=your_api_hash_here

# Optional: Phone number for faster auth
# TELEGRAM_PHONE=+1234567890

# Local LLM
OLLAMA_MODEL=llama3.1:8b
OLLAMA_HOST=http://localhost:11434

# Auto-reply settings
AUTO_REPLY_ENABLED=true
CONFIDENCE_THRESHOLD=0.85

# Rate limiting
RATE_LIMIT_MESSAGES_PER_MINUTE=20
RATE_LIMIT_BURST=5

# Logging
LOG_LEVEL=INFO
```

## Step 5: First Run

### Start the Assistant

```bash
# Make sure venv is activated
source venv/bin/activate

# Make sure Ollama is running
ollama serve &

# Start the assistant
python -m src.main
```

### Telegram Authentication

On first run, you'll be prompted to authenticate:

```
Step 2: Authenticate with Telegram

Enter your phone number (with country code, e.g., +1234567890): +1234567890
```

1. Enter your phone number with country code
2. Telegram will send a verification code to your Telegram app
3. Enter the code when prompted

```
A verification code has been sent to your Telegram
Enter the verification code: 12345
```

If you have 2FA enabled:

```
Two-factor authentication is enabled
Enter your 2FA password: ********
```

### Success!

```
[INFO] Successfully authenticated with Telegram!
[INFO] Logged in as: YourName (@yourusername)
[INFO] Ollama model [llama3.1:8b] is ready

Type 'help' for available commands

>
```

## Step 6: Initial Sync

Before the assistant can learn your style, sync your messages:

```
> sync

[INFO] Syncing messages from all chats...
[INFO] Synced 1,247 messages from 23 chats (0 errors)
```

This fetches your recent messages for style analysis.

## Step 7: Analyze Your Style

Train the style analyzer on your messages:

```
> style

[INFO] Analyzing your writing style...

Your style: casual, friendly tone. Rarely uses capitals or periods.
Uses emojis frequently (30% of messages). Top emojis: 😂, 🔥, 👍.
Common phrases: lol, bruh, ngl. Average message length: 8 words.

Sample count: 1,247
```

## Step 8: Start Listening

Enable real-time message processing:

```
> listen

[INFO] Starting message listener... (Ctrl+C to stop)
```

Now when you receive messages, you'll see:

```
[18:30:15] 📨 Alex: yo you free tonight?
[18:30:17] ✅ Auto-replied (89%): yea should be whats up
```

## Troubleshooting

### Ollama Not Responding

```bash
# Check if Ollama is running
pgrep ollama

# If not, start it
ollama serve &

# Test connection
curl http://localhost:11434/api/tags
```

### Model Not Found

```bash
# List installed models
ollama list

# If empty, pull the model
ollama pull llama3.1:8b
```

### Authentication Failed

Common issues:

1. **Wrong phone format**: Use international format (+1234567890)
2. **Code expired**: Codes expire quickly, enter within 2 minutes
3. **Too many attempts**: Wait 24 hours if blocked
4. **2FA password wrong**: Check your Telegram 2FA settings

### Credentials Not Loading

```bash
# Check your .env file exists
cat .env

# Verify variables are set
echo $TELEGRAM_API_ID
```

### Rate Limited by Telegram

If you see `FloodWaitError`:

- The assistant automatically handles this
- Wait for the indicated time
- Reduce `RATE_LIMIT_MESSAGES_PER_MINUTE` if it happens often

### Low RAM Warnings

If your system is slow:

```bash
# Use a smaller model
# In .env:
OLLAMA_MODEL=llama3.2:3b
```

## Directory Structure After Setup

```
telegram-assistant-compound/
├── .env                    # Your configuration
├── venv/                   # Python virtual environment
├── data/
│   ├── assistant.db        # SQLite database (encrypted)
│   └── .salt               # Encryption salt
└── session/
    └── telegram.session    # Telegram session file
```

## Next Steps

1. **Adjust confidence threshold**: Lower for more auto-replies, higher for more drafts
   ```
   > threshold 0.8
   ```

2. **Toggle auto-reply**: Disable to run in draft-only mode
   ```
   > auto off
   ```

3. **Check pending drafts**: Review replies before sending
   ```
   > pending
   ```

4. **View status**: Check connection and settings
   ```
   > status
   ```

## Security Notes

- Your Telegram session is stored locally
- Messages are encrypted with AES-256 (optional)
- API credentials are stored in OS keyring
- No data is sent to external servers (local LLM)

For more security details, see [Security](./security.md).
