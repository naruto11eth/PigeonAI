# How It Works

A step-by-step explanation of how the Telegram AI Assistant processes messages.

## The Big Picture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                          MESSAGE LIFECYCLE                                    │
│                                                                               │
│   1. RECEIVE      2. ANALYZE      3. GENERATE      4. DECIDE      5. ACT    │
│   ─────────►     ─────────►     ─────────►      ─────────►    ─────────►   │
│                                                                               │
│   Message        Priority +      Reply in        Confidence     Auto-send    │
│   arrives        Style check     your voice      threshold      or Draft     │
│                                                                               │
└─────────────────────────────────────────────────────────────────────────────┘
```

## Step 1: Message Reception

When someone sends you a message on Telegram:

```
Telegram Servers ──MTProto──► Telethon Client ──Event──► Message Handler
```

### What Happens:

1. **Telethon** (our Telegram library) maintains a persistent connection via MTProto
2. When a new message arrives, Telethon fires an event
3. Our `MessageHandler` catches the event and starts processing

### Code Path:
```
src/telegram/client.py → TelegramAssistant.listen_for_messages()
    ↓
src/handlers/message_handler.py → MessageHandler.handle_incoming_message()
```

### Example Event:
```python
# What we receive from Telegram
event = {
    "message": {
        "id": 12345,
        "text": "Hey, are you free tonight?",
        "from_id": 987654321,
        "date": "2024-01-15T18:30:00",
        "chat_id": -100123456789,  # Negative = group
    }
}
```

## Step 2: Message Analysis

Once received, the message goes through two analysis pipelines:

### Priority Scoring

The `PriorityScorer` calculates how urgent the message is:

```python
# Score formula (0.0 to 1.0)
score = (
    urgency_score × 0.30 +      # Keywords like "URGENT", "ASAP"
    response_score × 0.25 +      # Is a question? Request?
    sender_score × 0.25 +        # VIP vs normal vs muted
    recency_score × 0.15 -       # How recent is the message?
    low_priority_penalty × 0.05  # "FYI", "no rush"
)
```

**Priority Categories:**
| Score | Category | Examples |
|-------|----------|----------|
| 0.8+ | Critical | "EMERGENCY", "URGENT HELP" |
| 0.6-0.8 | Urgent | Questions, requests |
| 0.4-0.6 | Normal | Regular conversation |
| 0.0-0.4 | Low | "FYI", newsletters |

### Style Profile Loading

Your writing style profile is loaded from the database:

```json
{
  "avg_message_length": 8,
  "emoji_frequency": 0.3,
  "top_emojis": ["😂", "🔥", "👍"],
  "capitalization": "rarely_capitalize",
  "punctuation": "no_periods",
  "common_phrases": ["lol", "brb", "ngl"],
  "tone": "casual_friendly"
}
```

## Step 3: Reply Generation

The `ReplyGenerator` creates a response that sounds like you:

### Building the System Prompt

```python
system_prompt = f"""
You are {user_name}, texting a friend. Match this style EXACTLY:

Writing patterns:
- Average message length: {style['avg_message_length']} words
- Capitalization: {style['capitalization']}
- Punctuation: {style['punctuation']}

Emoji usage:
- Use emojis in {style['emoji_frequency']*100}% of messages
- Favorite emojis: {style['top_emojis']}

Common phrases: {style['common_phrases']}

Tone: {style['tone']}

CRITICAL: Sound natural. Don't be formal. Match the example messages.
"""
```

### Sending to Llama

```python
# Context includes last 10 messages in conversation
context = [
    {"role": "user", "content": "Friend: what u doing?"},
    {"role": "assistant", "content": "You: nm just chillin"},
    {"role": "user", "content": "Friend: wanna grab food later?"},
    {"role": "assistant", "content": "You: yea im down where at"},
    {"role": "user", "content": "Friend: Hey, are you free tonight?"},
]

response = await ollama.chat(
    messages=context,
    system=system_prompt,
    temperature=0.7,  # Some creativity
    max_tokens=150,   # Keep it short
)

# Generated: "yea should be free wbu"
```

## Step 4: Confidence Calculation

Before sending, we calculate how confident we are in the reply:

### Confidence Factors

```python
confidence = calculate_confidence(
    reply=generated_reply,
    style_profile=style,
    original_message=message,
)
```

**What affects confidence:**

| Factor | Weight | Description |
|--------|--------|-------------|
| Style match | 40% | Does reply match your patterns? |
| Length match | 20% | Is length appropriate? |
| Context fit | 20% | Does it make sense as a response? |
| Safety check | 20% | No sensitive topics detected? |

### Safety Checks

Certain messages reduce confidence:

- Contains emotional content (breakups, deaths, serious topics)
- Asks for financial/legal advice
- Contains personal information requests
- Involves medical questions

## Step 5: Action Decision

Based on confidence, the system decides what to do:

```
                          ┌─────────────────┐
                          │  Confidence     │
                          │  Threshold: 0.85│
                          └────────┬────────┘
                                   │
                    ┌──────────────┴──────────────┐
                    │                             │
              confidence >= 0.85            confidence < 0.85
                    │                             │
                    ▼                             ▼
           ┌──────────────┐              ┌──────────────┐
           │  AUTO-SEND   │              │  SAVE DRAFT  │
           │              │              │              │
           │ Rate limit   │              │ Store for    │
           │ check first  │              │ user review  │
           └──────────────┘              └──────────────┘
```

### Auto-Send Path

If confidence is high:

```python
# 1. Check rate limits
if await rate_limiter.can_send(chat_id):
    # 2. Send the message
    await telegram.send_message(chat_id, reply)

    # 3. Log it
    await db.save_sent_reply(message_id, reply, confidence)
```

### Draft Path

If confidence is below threshold:

```python
# Save draft for user review
await db.save_draft_reply(
    message_id=message_id,
    draft_text=reply,
    confidence=confidence,
    status="pending",
)

# Notify user
dashboard.show_pending_draft(message, reply, confidence)
```

## Style Learning Process

How does the system learn your style?

### Collection Phase

```
Your Telegram Messages
        │
        ▼
┌─────────────────┐
│  Sync Command   │
│                 │
│  Fetches last   │
│  1000+ messages │
│  you sent       │
└────────┬────────┘
        │
        ▼
┌─────────────────┐
│  Filter         │
│                 │
│  Only YOUR      │
│  outgoing       │
│  messages       │
└────────┬────────┘
        │
        ▼
   (Encrypted)
   Database
```

### Analysis Phase

```python
# Basic analysis (no LLM needed)
basic_stats = {
    "avg_length": mean([len(m.split()) for m in messages]),
    "emoji_count": count_emojis(messages),
    "caps_ratio": count_caps(messages) / total_chars,
    "punctuation": analyze_punctuation(messages),
}

# Advanced analysis (with LLM)
llm_analysis = await ollama.generate(
    prompt=f"Analyze these messages and describe the writing style:\n{sample_messages}",
    system="You are a linguistic analyst. Identify patterns in vocabulary, tone, and structure.",
)
```

### Profile Creation

```python
style_profile = {
    # Quantitative metrics
    "avg_message_length": 8.3,
    "emoji_frequency": 0.35,
    "top_emojis": ["😂", "🔥", "💀"],
    "caps_percentage": 0.02,
    "period_usage": 0.05,
    "exclamation_usage": 0.15,

    # Qualitative analysis
    "tone": "casual, friendly, uses humor",
    "vocabulary": "informal, uses slang like 'ngl', 'lowkey', 'fr'",
    "patterns": "short messages, often uses reactions, rarely formal",

    # Common phrases
    "phrases": ["lol", "bruh", "bet", "deadass"],

    # Sample count
    "sample_count": 1247,
}
```

## Rate Limiting

To prevent Telegram bans, all outgoing messages go through rate limiting:

```
                    Outgoing Message
                           │
                           ▼
                ┌─────────────────────┐
                │   Global Limiter    │
                │                     │
                │   20 msg/minute     │
                │   5 msg burst       │
                └──────────┬──────────┘
                           │
                           ▼
                ┌─────────────────────┐
                │  Per-Chat Limiter   │
                │                     │
                │   3 msg/minute      │
                │   per conversation  │
                └──────────┬──────────┘
                           │
                           ▼
                ┌─────────────────────┐
                │  FloodWait Handler  │
                │                     │
                │   If Telegram says  │
                │   "slow down" →     │
                │   wait and retry    │
                └──────────┬──────────┘
                           │
                           ▼
                      Send Message
```

## Real-Time Listening Mode

When you run the `listen` command:

```python
async def listen_for_messages():
    @client.on(events.NewMessage(incoming=True))
    async def handler(event):
        # Skip channels, bots, etc.
        if should_skip(event):
            return

        # Process the message
        await handle_incoming_message(event.message)

    # Keep running until interrupted
    await client.run_until_disconnected()
```

### Event Flow

```
┌─────────┐     ┌─────────┐     ┌─────────┐     ┌─────────┐
│ Telegram│────►│ Telethon│────►│ Handler │────►│Dashboard│
│ Server  │     │  Event  │     │ Process │     │ Display │
└─────────┘     └─────────┘     └─────────┘     └─────────┘
                                      │
                                      ▼
                               ┌─────────────┐
                               │ Store in DB │
                               │ (encrypted) │
                               └─────────────┘
                                      │
                                      ▼
                               ┌─────────────┐
                               │ Generate    │
                               │ Reply       │
                               └─────────────┘
                                      │
                                      ▼
                               ┌─────────────┐
                               │ Auto-send   │
                               │ or Draft    │
                               └─────────────┘
```

## Example Complete Flow

Let's trace a real message through the system:

### Input
```
Friend "Alex" sends: "yo you coming to the party tonight?"
```

### Step 1: Reception
```python
event.message = Message(
    id=54321,
    text="yo you coming to the party tonight?",
    from_id=User(id=111222333, name="Alex"),
    chat_id=111222333,
    date=datetime(2024, 1, 15, 20, 30),
)
```

### Step 2: Priority Analysis
```python
priority = scorer.calculate(message)
# Result: 0.65 (urgent - it's a question expecting response)
```

### Step 3: Style Loading
```python
style = await db.get_style_profile()
# {avg_length: 5, emoji_freq: 0.4, tone: "casual", ...}
```

### Step 4: Reply Generation
```python
reply = await generator.generate(
    message="yo you coming to the party tonight?",
    context=last_10_messages,
    style=style,
)
# Result: "yea prob gonna swing by around 10 🔥"
```

### Step 5: Confidence Check
```python
confidence = 0.89
threshold = 0.85
# 0.89 >= 0.85 → AUTO-SEND
```

### Step 6: Rate Limit Check
```python
can_send = await rate_limiter.can_send(chat_id=111222333)
# Result: True (haven't sent recently)
```

### Step 7: Send
```python
await telegram.send_message(
    chat_id=111222333,
    text="yea prob gonna swing by around 10 🔥",
)
# Message sent!
```

### Step 8: Log
```python
await db.save_sent_reply(
    original_message_id=54321,
    reply_text="yea prob gonna swing by around 10 🔥",
    confidence=0.89,
    sent_at=datetime.now(),
)
```

### Dashboard Output
```
[20:30:15] 📨 Alex: yo you coming to the party tonight?
[20:30:17] ✅ Auto-replied (89% confidence): yea prob gonna swing by around 10 🔥
```

## Summary

The system works as a pipeline:

1. **Receive** - MTProto connection catches incoming messages
2. **Analyze** - Calculate priority, load your style profile
3. **Generate** - Use Llama to create a reply matching your voice
4. **Decide** - Check confidence against threshold
5. **Act** - Auto-send if confident, save draft if not
6. **Rate Limit** - Ensure we don't trigger Telegram's spam protection
7. **Log** - Store everything (encrypted) for future reference

All of this happens in under 5 seconds from when you receive a message.
