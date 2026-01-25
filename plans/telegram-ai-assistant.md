# Telegram AI Assistant - Personal Message Manager

> **Plan Created:** January 2025
> **Status:** Ready for Review
> **Complexity:** A LOT (Comprehensive)

---

## Overview

Build a personal AI assistant that connects to your Telegram account to:
1. **Read all messages** from personal chats, groups, and channels
2. **Learn your texting style** (vocabulary, tone, emoji patterns, message length)
3. **Generate replies** in your voice (auto-send or draft for approval)
4. **Prioritize conversations** based on urgency and importance

**Two Implementation Paths:**
- **Option A:** Cloud-based (Telegram MTProto + Claude API)
- **Option B:** Local LLM (Fine-tuned Llama/Mistral with QLoRA)

---

## Problem Statement / Motivation

### The Problem
- Too many Telegram messages to respond to promptly
- Missing important messages buried among less urgent ones
- Time spent on routine replies that could be automated
- Desire to maintain personal voice even with AI assistance

### Why This Matters
- Stay responsive without being constantly available
- Never miss urgent messages from important contacts
- Reclaim time while maintaining authentic communication
- Learn about local LLM fine-tuning and AI integration

---

## Critical Decision: Telegram Bot API vs MTProto Client API

| Feature | Bot API | MTProto (Telethon) |
|---------|---------|-------------------|
| **Read Personal Chats** | ❌ No | ✅ Yes |
| **Read All Messages** | ❌ Only messages sent to bot | ✅ Full history access |
| **File Size Limits** | 50MB upload / 20MB download | Up to 2,000MB |
| **Session Type** | Bot accounts only | User accounts |
| **Use Case** | Public bots | Personal automation |

**Verdict:** You MUST use **MTProto Client API** (via Telethon) to read your personal messages. The Bot API cannot access your personal chats.

---

## Proposed Solution: Two-Option Architecture

### Option A: Cloud-Based (Claude API)

```
┌─────────────────────────────────────────────────────────────────┐
│                     OPTION A: CLOUD-BASED                       │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌────────────────┐         ┌─────────────────────────────┐     │
│  │   Telegram     │         │      Message Router         │     │
│  │   MTProto      │ ──────> │  (Priority Queue)           │     │
│  │   (Telethon)   │         └─────────────────────────────┘     │
│  └────────────────┘                     │                       │
│                                         │                       │
│         ┌───────────────────────────────┼───────────────────┐   │
│         v                               v                   v   │
│  ┌──────────────┐        ┌──────────────────────┐    ┌─────────┐│
│  │ Rule Engine  │        │ Claude API (Batched) │    │ Sender  ││
│  │ (Fast Check) │        │ - Style Analysis     │    │ Scoring ││
│  └──────────────┘        │ - Reply Generation   │    └─────────┘│
│                          └──────────────────────┘               │
│                                    │                            │
│                                    v                            │
│                          ┌──────────────────┐                   │
│                          │ Response Handler │                   │
│                          │ (Draft or Send)  │                   │
│                          └──────────────────┘                   │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

**Pros:**
- Faster to implement
- No GPU required
- Better quality replies (Claude is more capable)
- Uses batching for 50% cost reduction

**Cons:**
- Ongoing API costs ($10-50/month)
- Messages sent to external API (privacy consideration)
- Dependent on cloud availability

**Important Note on Claude Pro Subscription:**
Your $200 Claude Pro/Max subscription does **NOT** include API access. They are separate products:
- **Claude Pro/Max:** Web/mobile chat interface + Claude Code CLI
- **Claude API:** Programmatic access, pay-per-token

However, you can use **Claude Code** (included with Pro/Max) for some programmatic access via the SDK.

### Option B: Local LLM (Fine-Tuned)

```
┌─────────────────────────────────────────────────────────────────┐
│                     OPTION B: LOCAL LLM                         │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌────────────────┐         ┌─────────────────────────────┐     │
│  │   Telegram     │         │      Message Router         │     │
│  │   MTProto      │ ──────> │  (Priority Queue)           │     │
│  │   (Telethon)   │         └─────────────────────────────┘     │
│  └────────────────┘                     │                       │
│                                         │                       │
│         ┌───────────────────────────────┼───────────────────┐   │
│         v                               v                   v   │
│  ┌──────────────┐        ┌──────────────────────┐    ┌─────────┐│
│  │ Rule Engine  │        │   Local LLM (Ollama) │    │ Sender  ││
│  │ (Fast Check) │        │   Fine-tuned on      │    │ Scoring ││
│  └──────────────┘        │   YOUR messages      │    └─────────┘│
│                          └──────────────────────┘               │
│                                    │                            │
│                                    v                            │
│                          ┌──────────────────┐                   │
│                          │ Response Handler │                   │
│                          │ (Draft or Send)  │                   │
│                          └──────────────────┘                   │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

**Pros:**
- Complete privacy (data never leaves your machine)
- No ongoing API costs
- Truly learns YOUR writing style
- Works offline

**Cons:**
- Requires GPU (RTX 3080+ recommended, RTX 4090 ideal)
- Training takes time and expertise
- Lower quality than Claude (7B/8B models)
- Initial setup complexity

**Recommended Base Models:**
| Model | Size | VRAM (QLoRA) | Quality |
|-------|------|--------------|---------|
| **Llama 3.2 3B** | 3B | 4GB | Good |
| **Mistral 7B** | 7B | 6GB | Better |
| **Llama 3.1 8B** | 8B | 8GB | Best |

---

## Technical Approach

### Core Components

#### 1. Telegram Client (MTProto via Telethon)

```python
# src/telegram/client.py
from telethon import TelegramClient
from telethon.sessions import StringSession

class TelegramAssistant:
    def __init__(self, api_id: int, api_hash: str, session_string: str = None):
        self.client = TelegramClient(
            StringSession(session_string),
            api_id,
            api_hash
        )

    async def get_recent_messages(self, chat, limit: int = 100):
        """Fetch recent messages from a chat."""
        messages = []
        async for message in self.client.iter_messages(chat, limit=limit):
            messages.append({
                'id': message.id,
                'text': message.text,
                'date': message.date,
                'sender_id': message.sender_id,
                'is_outgoing': message.out
            })
        return messages

    async def send_message(self, chat, text: str):
        """Send a message to a chat."""
        await self.client.send_message(chat, text)
```

#### 2. Style Analyzer (Claude or Local)

```python
# src/ai/style_analyzer.py
from anthropic import AsyncAnthropic

class StyleAnalyzer:
    def __init__(self):
        self.client = AsyncAnthropic()

    async def analyze_style(self, messages: list[str]) -> dict:
        """Analyze writing style from message samples."""
        response = await self.client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=1024,
            system="""Analyze these messages and extract:
            - Tone (formal/casual/playful)
            - Common phrases and expressions
            - Emoji usage patterns
            - Typical message length
            - Grammar quirks (abbreviations, punctuation)
            Return as JSON.""",
            messages=[{"role": "user", "content": "\n---\n".join(messages)}]
        )
        return response.content[0].text
```

#### 3. Priority Scorer

```python
# src/services/priority_service.py
class PriorityScorer:
    URGENT_KEYWORDS = ['urgent', 'asap', 'emergency', 'immediately', 'help']

    def calculate_priority(self, message: dict, sender_info: dict) -> float:
        """Calculate priority score 0-1."""
        scores = {
            'urgency': self._check_urgency(message['text']),
            'sender_importance': sender_info.get('importance', 0.5),
            'needs_response': self._needs_response(message['text']),
            'recency': self._recency_score(message['date'])
        }

        weights = {
            'urgency': 0.3,
            'sender_importance': 0.3,
            'needs_response': 0.25,
            'recency': 0.15
        }

        return sum(scores[k] * weights[k] for k in scores)

    def _check_urgency(self, text: str) -> float:
        text_lower = text.lower()
        if any(kw in text_lower for kw in self.URGENT_KEYWORDS):
            return 1.0
        if '?' in text:
            return 0.6
        return 0.3
```

#### 4. Reply Generator

```python
# src/ai/reply_generator.py
class ReplyGenerator:
    async def generate_reply(
        self,
        conversation_history: list,
        user_style: dict,
        confidence_threshold: float = 0.85
    ) -> tuple[str, float]:
        """Generate a reply matching user's style."""

        system_prompt = f"""You are writing messages exactly like this person:
        - Tone: {user_style['tone']}
        - Common phrases: {user_style['phrases']}
        - Emoji patterns: {user_style['emoji_usage']}
        - Message length: {user_style['avg_length']} words typical

        Reply naturally as if you ARE this person. Match their exact style."""

        response = await self.client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=256,
            system=system_prompt,
            messages=conversation_history
        )

        reply = response.content[0].text
        confidence = self._calculate_confidence(reply, user_style)

        return reply, confidence
```

### Local LLM Fine-Tuning (Option B)

#### Data Preparation

```python
# training/prepare_data.py
def prepare_training_data(messages: list[dict]) -> list[dict]:
    """Convert messages to training format for fine-tuning."""
    training_examples = []

    # Group messages into conversations
    conversations = group_by_conversation(messages)

    for conv in conversations:
        for i, msg in enumerate(conv):
            if msg['is_outgoing']:  # Only train on YOUR messages
                # Get context (previous messages)
                context = conv[max(0, i-5):i]

                training_examples.append({
                    "instruction": "Reply to this conversation in your natural style.",
                    "input": format_context(context),
                    "output": msg['text']
                })

    return training_examples
```

#### QLoRA Fine-Tuning Script

```python
# training/fine_tune.py
from unsloth import FastLanguageModel
from trl import SFTTrainer
from transformers import TrainingArguments

# Load base model with 4-bit quantization
model, tokenizer = FastLanguageModel.from_pretrained(
    model_name="unsloth/llama-3-8b-Instruct",
    max_seq_length=2048,
    load_in_4bit=True,
)

# Apply LoRA adapters
model = FastLanguageModel.get_peft_model(
    model,
    r=16,                    # LoRA rank
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                    "gate_proj", "up_proj", "down_proj"],
    lora_alpha=16,
    lora_dropout=0,
    bias="none",
    use_gradient_checkpointing=True,
)

# Training configuration
training_args = TrainingArguments(
    per_device_train_batch_size=2,
    gradient_accumulation_steps=4,
    warmup_steps=5,
    max_steps=100,  # Adjust based on dataset size
    learning_rate=2e-4,
    fp16=True,
    output_dir="outputs",
)

# Train
trainer = SFTTrainer(
    model=model,
    tokenizer=tokenizer,
    train_dataset=dataset,
    args=training_args,
)
trainer.train()

# Save for Ollama
model.save_pretrained_merged("my_style_model", tokenizer)
```

#### Serving with Ollama

```bash
# Create Ollama Modelfile
cat << 'EOF' > Modelfile
FROM llama3:8b
ADAPTER ./my_style_model.gguf
PARAMETER temperature 0.7
SYSTEM "You write messages exactly like [User]. Match their vocabulary, sentence structure, emoji usage, and overall vibe."
EOF

# Create and run the model
ollama create my-telegram-style -f Modelfile
ollama run my-telegram-style
```

---

## Implementation Phases

### Phase 1: Foundation (Core Infrastructure)

**Tasks:**
- [ ] Set up project structure with Python 3.11+
- [ ] Implement Telegram MTProto client with Telethon
- [ ] Create secure credential storage (keyring + encryption)
- [ ] Build message fetching and storage system
- [ ] Design encrypted SQLite database for messages
- [ ] Implement basic CLI for authentication

**Files to create:**
```
src/
├── __init__.py
├── main.py
├── config/
│   ├── __init__.py
│   └── settings.py
├── telegram/
│   ├── __init__.py
│   ├── client.py
│   └── auth.py
├── storage/
│   ├── __init__.py
│   ├── database.py
│   └── encryption.py
└── utils/
    ├── __init__.py
    └── logging.py
```

**Success criteria:**
- Can authenticate with Telegram
- Can fetch and store messages securely
- Session persists across restarts

---

### Phase 2: AI Integration

**Tasks:**
- [ ] Implement style analyzer (extract patterns from messages)
- [ ] Build reply generator with style matching
- [ ] Create conversation context management
- [ ] Add Claude API integration with batching (50% cost savings)
- [ ] OR set up Ollama for local LLM inference

**Files to create:**
```
src/
├── ai/
│   ├── __init__.py
│   ├── style_analyzer.py
│   ├── reply_generator.py
│   ├── claude_client.py      # Option A
│   └── local_llm.py          # Option B
```

**Success criteria:**
- Can analyze user's writing style from 50+ messages
- Can generate replies that match user's style
- Replies pass human evaluation (you can't tell it's AI)

---

### Phase 3: Prioritization System

**Tasks:**
- [ ] Implement rule-based priority filters
- [ ] Add urgency keyword detection
- [ ] Build sender importance scoring
- [ ] Create priority queue with Redis
- [ ] Add user feedback loop for priority corrections

**Files to create:**
```
src/
├── services/
│   ├── __init__.py
│   ├── priority_service.py
│   ├── sender_scoring.py
│   └── queue_manager.py
```

**Success criteria:**
- Messages correctly ranked by urgency
- User can adjust priority per contact
- System learns from user corrections

---

### Phase 4: Response Handling

**Tasks:**
- [ ] Implement draft mode (generate but don't send)
- [ ] Add auto-reply mode with confidence threshold
- [ ] Create manual override system
- [ ] Build rate limiting to avoid Telegram bans
- [ ] Add conversation termination logic

**Files to create:**
```
src/
├── handlers/
│   ├── __init__.py
│   ├── message_handler.py
│   ├── response_handler.py
│   └── safety_checks.py
```

**Success criteria:**
- Can draft replies for user approval
- Auto-replies work with configurable confidence
- No FloodWait errors from Telegram

---

### Phase 5: User Interface & Polish

**Tasks:**
- [ ] Build CLI dashboard for monitoring
- [ ] Add per-contact configuration
- [ ] Create notification system
- [ ] Implement audit logging
- [ ] Add cost tracking (for Claude API)

**Files to create:**
```
src/
├── ui/
│   ├── __init__.py
│   ├── dashboard.py
│   └── notifications.py
```

**Success criteria:**
- User can monitor activity in real-time
- Per-contact settings work correctly
- All auto-replies are logged

---

## Alternative Approaches Considered

### 1. Telegram Bot API Only
**Rejected because:** Cannot read personal chats - bots can only see messages sent directly to them.

### 2. Full Fine-Tuning (instead of QLoRA)
**Rejected because:** Requires 8x A100 GPUs (~$200k hardware). QLoRA achieves 97-98% quality with consumer GPUs.

### 3. OpenAI GPT-4 Instead of Claude
**Rejected because:** Claude has native "Custom Styles" feature and better context windows. Either works technically.

### 4. Building Native Mobile App
**Rejected because:** Desktop-first is simpler. Telegram monitoring works best on always-on machine. Mobile can be added later.

---

## Acceptance Criteria

### Functional Requirements
- [ ] Authenticates with Telegram via phone number + 2FA
- [ ] Reads messages from all personal chats (not groups initially)
- [ ] Analyzes user's writing style from 50+ sample messages
- [ ] Generates replies matching user's vocabulary, tone, and emoji usage
- [ ] Prioritizes messages as Critical/Urgent/Normal/Low
- [ ] Supports draft mode and auto-reply mode
- [ ] Per-contact configuration (never auto-reply to boss, always draft)
- [ ] Rate limits requests to avoid Telegram bans

### Non-Functional Requirements
- [ ] Reply generation < 5 seconds (Cloud) or < 10 seconds (Local)
- [ ] Encrypted storage for all messages and credentials
- [ ] No data leaves machine for Local LLM option
- [ ] Handles 1000+ messages without performance issues
- [ ] Works on macOS and Linux (Windows later)

### Quality Gates
- [ ] 90%+ test coverage for core logic
- [ ] All credentials stored securely (never in code)
- [ ] Rate limiting tested against FloodWait
- [ ] Style matching validated by human evaluation

---

## Success Metrics

| Metric | Target | How to Measure |
|--------|--------|----------------|
| Style Accuracy | 80%+ | Blind test: can friend tell human vs AI? |
| Response Time | <5s Cloud, <10s Local | Automated timing |
| Priority Accuracy | 85%+ | User feedback on misprioritized messages |
| Uptime | 99%+ | Monitoring dashboard |
| Cost (Cloud) | <$30/month | API usage tracking |

---

## Dependencies & Prerequisites

### Hardware Requirements

**Option A (Cloud):**
- Any computer with internet
- Recommended: Always-on server or Raspberry Pi

**Option B (Local LLM):**
- GPU with 8GB+ VRAM (RTX 3080 minimum)
- 16GB+ RAM
- 50GB+ SSD for models
- Recommended: RTX 4090 (24GB VRAM) for best experience

### Software Dependencies
```
# Core
Python >= 3.11
Telethon >= 2.0
anthropic >= 0.34.0       # Option A only
ollama                     # Option B only

# Storage
SQLite3
Redis (optional, for queuing)
cryptography (for encryption)

# ML (Option B only)
torch >= 2.0
transformers >= 4.35
unsloth                    # For fast fine-tuning
trl                        # For SFTTrainer
```

### External Services
- Telegram API credentials (api_id, api_hash from my.telegram.org)
- Anthropic API key (Option A only)

---

## Risk Analysis & Mitigation

| Risk | Impact | Probability | Mitigation |
|------|--------|-------------|------------|
| **Telegram account ban** | Critical | Medium | Strict rate limiting, avoid bot-like patterns |
| **Privacy breach** | Critical | Low | Encryption at rest, local processing option |
| **Embarrassing auto-reply** | High | Medium | Confidence threshold, draft mode, contact blacklist |
| **API costs exceed budget** | Medium | Medium | Batching (50% savings), daily limits, alerts |
| **Style mismatch** | Medium | Medium | Human evaluation, continuous learning |
| **Session hijacking** | Critical | Low | Encrypted session storage, 2FA on Telegram |

---

## Security & Privacy Considerations

### Data Handling
1. **Session files:** Encrypted with user password, stored in OS keychain
2. **Messages:** Encrypted at rest with AES-256
3. **API keys:** Never committed to code, stored in environment variables
4. **Training data (Local):** Never leaves your machine

### Telegram ToS Compliance
⚠️ **Warning:** Automated message sending may violate Telegram's Terms of Service. Use responsibly:
- Don't spam
- Maintain reasonable rate limits
- Don't automate in commercial contexts
- Keep a backup account

### GDPR Compliance (if applicable)
- Implement data export (JSON format)
- Implement data deletion on request
- Document what data is collected and why
- For Cloud option: Document data sent to Anthropic

---

## Cost Estimates

### Option A: Cloud (Claude API)

| Usage Level | Messages/Day | Monthly Cost |
|-------------|--------------|--------------|
| Light | 50 | $5-10 |
| Moderate | 200 | $20-40 |
| Heavy | 500+ | $50-100 |

*With 50% batching discount applied*

### Option B: Local LLM

| Item | One-Time Cost | Monthly Cost |
|------|---------------|--------------|
| GPU (if needed) | $1,000-2,000 | $0 |
| Electricity | $0 | $5-15 |
| **Total** | $1,000-2,000 | $5-15 |

---

## Future Considerations

### Potential Enhancements
- Mobile app for remote monitoring
- Voice message transcription and response
- Image understanding (describe photos, respond appropriately)
- Multi-account support
- Web dashboard instead of CLI
- Browser extension for notification management

### Extensibility Points
- Plugin system for custom prioritization rules
- Webhook support for external integrations
- API for third-party tools

---

## Questions to Answer Before Implementation

### CRITICAL (Must answer before starting)

1. **Which option do you want to start with?**
   - A: Cloud (Claude API) - Faster setup, ongoing costs
   - B: Local LLM - More work, complete privacy

2. **What GPU do you have?** (if choosing Option B)
   - Needed to select appropriate model size

3. **Draft-only or auto-reply?**
   - Draft: Always review before sending (safest)
   - Auto-reply: Trust AI above confidence threshold

4. **Groups or personal chats only?**
   - Personal only is simpler and safer to start

5. **What contacts should NEVER get auto-replies?**
   - Boss, important clients, etc.

### IMPORTANT (Answer before Phase 3)

6. **How do you want to be notified of high-priority messages?**
   - Desktop notification? Sound? Email?

7. **What's your budget for cloud API?**
   - Need to set spending limits

8. **How long should messages be stored?**
   - 30 days? 90 days? Forever?

---

## Project Structure (Final)

```
telegram-assistant-compound/
├── plans/
│   └── telegram-ai-assistant.md    # This file
├── src/
│   ├── __init__.py
│   ├── main.py                     # Entry point
│   ├── config/
│   │   ├── __init__.py
│   │   └── settings.py             # Configuration management
│   ├── telegram/
│   │   ├── __init__.py
│   │   ├── client.py               # MTProto client wrapper
│   │   ├── auth.py                 # Authentication flow
│   │   └── message_handler.py      # Message processing
│   ├── ai/
│   │   ├── __init__.py
│   │   ├── style_analyzer.py       # Writing style extraction
│   │   ├── reply_generator.py      # Response generation
│   │   ├── claude_client.py        # Claude API (Option A)
│   │   └── local_llm.py            # Ollama client (Option B)
│   ├── services/
│   │   ├── __init__.py
│   │   ├── priority_service.py     # Message prioritization
│   │   ├── sender_scoring.py       # Contact importance
│   │   └── response_service.py     # Reply orchestration
│   ├── storage/
│   │   ├── __init__.py
│   │   ├── database.py             # SQLite operations
│   │   ├── encryption.py           # Data encryption
│   │   └── credentials.py          # Secure key storage
│   └── ui/
│       ├── __init__.py
│       └── dashboard.py            # CLI monitoring
├── training/                        # Option B only
│   ├── prepare_data.py             # Data preprocessing
│   ├── fine_tune.py                # QLoRA training script
│   └── evaluate.py                 # Style metrics
├── tests/
│   ├── __init__.py
│   ├── test_telegram/
│   ├── test_ai/
│   └── test_services/
├── .env.example                     # Environment template
├── .gitignore
├── pyproject.toml
├── requirements.txt
└── README.md
```

---

## References & Research

### Internal References
- Project directory: `/Users/naruto/Desktop/web3_projects/telegram-assistant-compound`

### External References

**Telegram APIs:**
- [Telethon Documentation](https://docs.telethon.dev/en/v2/)
- [Telegram Bot API](https://core.telegram.org/bots/api)
- [MTProto vs Bot API](https://docs.pyrogram.org/topics/mtproto-vs-botapi)

**Claude API:**
- [Anthropic API Documentation](https://platform.claude.com/docs/en/api/)
- [Message Batching (50% discount)](https://platform.claude.com/docs/en/api/messages/batches/create)
- [Claude Custom Styles](https://support.claude.com/en/articles/10181068-configuring-and-using-styles)

**Local LLM Fine-Tuning:**
- [Unsloth (Fast QLoRA)](https://github.com/unslothai/unsloth)
- [LlamaFactory](https://github.com/hiyouga/LlamaFactory)
- [Ollama](https://ollama.com/)
- [MimickMyStyle_LLM](https://github.com/Amirthavarshini-Dhanavel/MimickMyStyle_LLM)

**Best Practices:**
- [Building Telegram Bots 2025](https://stellaray777.medium.com/a-developers-guide-to-building-telegram-bots-in-2025-dbc34cd22337)
- [LLM Fine-tuning Guide 2025](https://tensorblue.com/blog/llm-fine-tuning-complete-guide-tutorial-2025)

---

## ERD: Data Model

```mermaid
erDiagram
    USER ||--o{ CONTACT : "has many"
    USER ||--o{ STYLE_PROFILE : "has one"
    CONTACT ||--o{ MESSAGE : "has many"
    CONTACT ||--o{ CONTACT_SETTINGS : "has one"
    MESSAGE ||--o{ REPLY : "may have"

    USER {
        int id PK
        string telegram_id
        string phone_hash
        blob encrypted_session
        datetime created_at
    }

    CONTACT {
        int id PK
        int user_id FK
        string telegram_id
        string name
        string category
        float importance_score
        datetime last_message_at
    }

    CONTACT_SETTINGS {
        int id PK
        int contact_id FK
        boolean auto_reply_enabled
        float confidence_threshold
        string reply_mode
    }

    MESSAGE {
        int id PK
        int contact_id FK
        string telegram_msg_id
        blob encrypted_text
        boolean is_outgoing
        float priority_score
        datetime sent_at
    }

    REPLY {
        int id PK
        int message_id FK
        blob encrypted_draft
        float confidence
        string status
        datetime generated_at
        datetime sent_at
    }

    STYLE_PROFILE {
        int id PK
        int user_id FK
        json tone_analysis
        json common_phrases
        json emoji_patterns
        int avg_message_length
        datetime last_updated
    }
```

---

*Generated with Claude Code*
