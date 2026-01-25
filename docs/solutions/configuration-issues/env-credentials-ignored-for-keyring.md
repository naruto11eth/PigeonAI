---
title: "Environment Variables Ignored When Keyring Credentials Exist"
category: configuration-issues
tags:
  - telegram-api-credentials
  - environment-variables
  - keyring
  - credential-management
  - configuration-precedence
  - pydantic-settings
component: src/main.py
symptoms:
  - Telegram API credentials not loading from .env file
  - App ignores TELEGRAM_API_ID and TELEGRAM_API_HASH in .env
  - Works only after storing credentials via interactive setup
date_solved: 2026-01-24
severity: medium
area: Credential Management
files_modified:
  - src/main.py
---

# Environment Variables Ignored When Keyring Credentials Exist

## Problem

After configuring Telegram API credentials in the `.env` file, the application was not using them. Instead, it kept prompting for credential setup or failing to authenticate.

### Symptoms

- `TELEGRAM_API_ID` and `TELEGRAM_API_HASH` set in `.env` but not used
- App prompts for credentials even when `.env` is properly configured
- Interactive setup required despite valid environment configuration

### Error Behavior

The app would enter the credential setup flow:

```
First-time setup - let's configure your credentials

Step 1: Get your Telegram API credentials
1. Go to my.telegram.org/apps
...
```

Even though `.env` contained valid credentials:

```bash
TELEGRAM_API_ID=36204665
TELEGRAM_API_HASH=0877ea05309a238d2d6ee92756f3d5e0
```

## Root Cause

The `async_main()` function was checking `creds.is_configured()` first, which queries the OS keyring. If no credentials existed in the keyring, it would enter setup mode - completely ignoring the `.env` file.

### Original Code

```python
async def async_main() -> None:
    settings = get_settings()
    dashboard = Dashboard()
    creds = CredentialManager()

    # BUG: Only checked keyring, ignored settings from .env
    if not creds.is_configured():
        if not await setup_credentials(dashboard, creds):
            return
```

The `is_configured()` method only checks if credentials exist in the OS keyring:

```python
def is_configured(self) -> bool:
    """Check if all required credentials are stored."""
    return bool(self.get_api_id() and self.get_api_hash())
```

## Solution

Modified `async_main()` to check `.env` settings first, then fall back to keyring:

### Fixed Code

```python
async def async_main() -> None:
    settings = get_settings()
    dashboard = Dashboard()
    creds = CredentialManager()

    # FIX: Check .env first, fall back to keyring
    api_id = settings.telegram_api_id or creds.get_api_id()
    api_hash = settings.telegram_api_hash or creds.get_api_hash()

    if not api_id or not api_hash:
        if not await setup_credentials(dashboard, creds):
            return
        api_id = creds.get_api_id()
        api_hash = creds.get_api_hash()
```

### Additional Change

Updated `authenticate_telegram()` function signature to accept credentials as parameters:

```python
# Before
async def authenticate_telegram(
    dashboard: Dashboard,
    creds: CredentialManager,
    settings: Settings,
) -> str:

# After
async def authenticate_telegram(
    dashboard: Dashboard,
    creds: CredentialManager,
    settings: Settings,
    api_id: int,
    api_hash: str,
) -> str:
```

## Configuration Precedence

The fix establishes this priority order (highest to lowest):

1. **Environment variables** (from shell or `.env`)
2. **OS Keyring** (macOS Keychain, Windows Credential Manager, Linux Secret Service)
3. **Interactive setup** (prompts user if nothing else available)

This matches the documented configuration precedence in `docs/configuration.md`.

## Prevention

### For Users

1. Always check your `.env` file first when credentials aren't loading
2. Use `echo $TELEGRAM_API_ID` to verify environment variables are set
3. Run with debug logging to see where credentials are being loaded from

### For Developers

1. When loading credentials from multiple sources, always check user-provided values (env vars) before system stores (keyring)
2. Document the precedence order clearly
3. Add debug logging to show which source provided the credentials

### Testing

To verify the fix works:

```bash
# 1. Clear any keyring credentials
python -c "from src.storage.credentials import CredentialManager; CredentialManager().clear_all()"

# 2. Set credentials in .env only
echo "TELEGRAM_API_ID=12345" >> .env
echo "TELEGRAM_API_HASH=your_hash" >> .env

# 3. Run the app - should use .env credentials without prompting
python -m src.main
```

## Related Documentation

- [Configuration Guide](../../configuration.md) - Full configuration reference
- [Security](../../security.md) - Credential storage security details
- [Setup Guide](../../setup-guide.md) - First-time setup instructions

## Lessons Learned

1. **User expectations**: Users expect `.env` files to "just work" - they shouldn't need to understand the keyring fallback
2. **Principle of least surprise**: Common configuration methods should take precedence over system-specific stores
3. **Explicit over implicit**: The original code implicitly assumed keyring was the primary source without documenting why
