# Telegram AI Assistant - Documentation

Welcome to the documentation for the Telegram AI Assistant, a personal message manager powered by local LLMs.

## Documentation Index

| Document | Description |
|----------|-------------|
| [Architecture](./architecture.md) | System design, components, and data flow |
| [How It Works](./how-it-works.md) | Step-by-step explanation of the message processing pipeline |
| [Setup Guide](./setup-guide.md) | Installation and configuration instructions |
| [Why Local LLM](./why-local-llm.md) | Rationale for using Ollama/Llama instead of cloud APIs |
| [Code Reference](./code-reference.md) | Key files and their responsibilities |
| [Configuration](./configuration.md) | All settings and environment variables |
| [Security](./security.md) | How your data is protected |
| [API Reference](./api-reference.md) | Internal APIs and classes |
| [Solutions](./solutions/README.md) | Documented fixes for common issues |

## Quick Overview

This project creates a personal AI assistant that:

1. **Connects to your Telegram** via MTProto (not the limited Bot API)
2. **Reads all your messages** from personal chats, groups, and channels
3. **Learns your texting style** by analyzing your message patterns
4. **Generates replies** that sound like you wrote them
5. **Prioritizes conversations** so you never miss urgent messages
6. **Auto-replies** when confident, or saves drafts for your review

## Tech Stack

| Component | Technology | Purpose |
|-----------|------------|---------|
| Telegram Client | Telethon (MTProto) | Full access to personal messages |
| Local LLM | Ollama + Llama 3.1 8B | Privacy-first AI generation |
| Database | SQLite + AES-256 | Encrypted message storage |
| CLI | Rich + Click | Beautiful terminal interface |
| Language | Python 3.11+ | Async-first architecture |

## Project Status

- [x] Core infrastructure
- [x] Telegram authentication
- [x] Message syncing and storage
- [x] Style analysis
- [x] Reply generation
- [x] Priority scoring
- [x] Auto-reply with confidence threshold
- [x] Rate limiting
- [x] CLI dashboard
- [ ] Fine-tuning support (optional advanced feature)
- [ ] Web dashboard (future)

## License

MIT - Use responsibly. Automated messaging may violate Telegram's Terms of Service.
