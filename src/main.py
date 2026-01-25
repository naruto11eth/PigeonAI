"""Main entry point for Telegram AI Assistant."""

import asyncio
import sys
from pathlib import Path

import click
from dotenv import load_dotenv

from src.config.settings import get_settings, Settings
from src.storage.credentials import CredentialManager
from src.storage.database import Database
from src.storage.encryption import EncryptionManager
from src.telegram.auth import TelegramAuthenticator
from src.telegram.client import TelegramAssistant
from src.telegram.folders import FolderManager
from src.ai.local_llm import OllamaClient
from src.handlers.message_handler import MessageHandler

# Optional Claude support
try:
    from src.ai.claude_llm import ClaudeClient
    CLAUDE_AVAILABLE = True
except ImportError:
    CLAUDE_AVAILABLE = False

# Optional Claude OAuth support (for Pro/Max subscription users)
try:
    from src.ai.claude_oauth import ClaudeOAuthClient
    CLAUDE_OAUTH_AVAILABLE = True
except ImportError:
    CLAUDE_OAUTH_AVAILABLE = False
from src.services.statistics_service import StatisticsService
from src.services.feedback_service import FeedbackService
from src.services.interaction_tracker import InteractionTracker
from src.ai.continuous_learner import ContinuousLearner
from src.config.autonomous_config import AutonomousConfig
from src.services.autonomous_service import AutonomousService
from src.ui.dashboard import Dashboard


# Load environment variables
load_dotenv()


async def setup_credentials(dashboard: Dashboard, creds: CredentialManager) -> bool:
    """Interactive credential setup.

    Returns:
        True if credentials are configured
    """
    dashboard.print_header()
    dashboard.log_info("First-time setup - let's configure your credentials")
    dashboard.console.print()

    dashboard.console.print(
        "[bold]Step 1:[/bold] Get your Telegram API credentials\n"
        "1. Go to [link=https://my.telegram.org/apps]my.telegram.org/apps[/link]\n"
        "2. Log in with your phone number\n"
        "3. Create a new application (any name is fine)\n"
        "4. Copy the [cyan]api_id[/cyan] and [cyan]api_hash[/cyan]\n"
    )

    api_id_str = dashboard.prompt_input("Enter your API ID:")
    try:
        api_id = int(api_id_str)
    except ValueError:
        dashboard.log_error("API ID must be a number")
        return False

    api_hash = dashboard.prompt_input("Enter your API Hash:")
    if not api_hash or len(api_hash) < 10:
        dashboard.log_error("Invalid API hash")
        return False

    # Store credentials
    creds.store_api_id(api_id)
    creds.store_api_hash(api_hash)

    dashboard.log_info("Credentials saved securely")
    return True


async def authenticate_telegram(
    dashboard: Dashboard,
    creds: CredentialManager,
    settings: Settings,
    api_id: int,
    api_hash: str,
) -> str:
    """Authenticate with Telegram.

    Returns:
        Session string
    """
    auth = TelegramAuthenticator(api_id, api_hash)

    dashboard.console.print()
    dashboard.console.print("[bold]Step 2:[/bold] Authenticate with Telegram")

    phone = settings.telegram_phone
    if not phone:
        phone = dashboard.prompt_input("Enter your phone number (with country code, e.g., +1234567890):")

    async def get_code():
        dashboard.console.print("[yellow]A verification code has been sent to your Telegram[/yellow]")
        return dashboard.prompt_input("Enter the verification code:")

    async def get_password():
        dashboard.console.print("[yellow]Two-factor authentication is enabled[/yellow]")
        return dashboard.prompt_password("Enter your 2FA password:")

    session = await auth.authenticate(
        phone=phone,
        code_callback=get_code,
        password_callback=get_password,
    )

    # Store session
    creds.store_session_string(session)
    dashboard.log_info("Successfully authenticated with Telegram!")

    return session


async def check_llm(dashboard: Dashboard, settings: Settings):
    """Check if LLM is available and return the client.

    Returns:
        LLM client (OllamaClient, ClaudeClient, or ClaudeOAuthClient) or None
    """
    if settings.llm_provider == "claude_oauth":
        # Claude Pro/Max subscription via OAuth
        if not CLAUDE_OAUTH_AVAILABLE:
            dashboard.log_error("Claude OAuth requires: pip install aiohttp")
            return None

        dashboard.console.print()
        dashboard.console.print(
            "[bold cyan]Using Claude via OAuth (Pro/Max subscription)[/bold cyan]\n"
            "This lets you use your Claude Pro/Max subscription for API access.\n"
        )

        llm = ClaudeOAuthClient(
            token_path=settings.data_dir / "claude_oauth.json",
            model=settings.claude_model,
        )

        if await llm.is_available():
            dashboard.log_info(f"Claude OAuth [{settings.claude_model}] is ready")
            return llm
        else:
            # Need to authenticate
            dashboard.log_info("Claude OAuth authentication required...")
            try:
                await llm.authenticate()
                if await llm.is_available():
                    dashboard.log_info(f"Claude OAuth [{settings.claude_model}] is ready")
                    return llm
            except Exception as e:
                dashboard.log_error(f"OAuth authentication failed: {e}")
            return None

    elif settings.llm_provider == "claude":
        if not CLAUDE_AVAILABLE:
            dashboard.log_error("Claude support requires: pip install anthropic")
            return None

        if not settings.anthropic_api_key:
            dashboard.console.print()
            dashboard.console.print(
                "[yellow]Claude API key not configured[/yellow]\n"
                "Get your API key from: [link=https://console.anthropic.com]console.anthropic.com[/link]\n"
                "\n[dim]Tip: If you have Claude Pro/Max, use LLM_PROVIDER=claude_oauth instead![/dim]\n"
            )
            api_key = dashboard.prompt_password("Enter your Anthropic API key:")
            if api_key:
                settings.anthropic_api_key = api_key
            else:
                return None

        llm = ClaudeClient(api_key=settings.anthropic_api_key, model=settings.claude_model)
        if await llm.is_available():
            dashboard.log_info(f"Claude [{settings.claude_model}] is ready")
            return llm
        else:
            dashboard.log_error("Failed to connect to Claude API. Check your API key.")
            return None

    else:  # ollama
        llm = OllamaClient(model=settings.ollama_model, host=settings.ollama_host)

        if await llm.is_available():
            dashboard.log_info(f"Ollama model [{settings.ollama_model}] is ready")
            return llm

        dashboard.console.print()
        dashboard.console.print(
            f"[yellow]Ollama model [{settings.ollama_model}] not found[/yellow]\n"
            "To install Ollama and download the model:\n"
            "1. Install Ollama: [link=https://ollama.com]ollama.com[/link]\n"
            f"2. Run: [cyan]ollama pull {settings.ollama_model}[/cyan]\n"
        )

        if dashboard.confirm("Would you like to try pulling the model now?"):
            dashboard.log_info(f"Pulling {settings.ollama_model}... (this may take a while)")
            if await llm.pull_model():
                dashboard.log_info("Model downloaded successfully!")
                return llm
            else:
                dashboard.log_error("Failed to pull model. Please install manually.")

        return None


async def run_interactive(
    dashboard: Dashboard,
    handler: MessageHandler,
    db: Database,
    settings: Settings,
    folder_manager: FolderManager,
    stats_service: StatisticsService,
    feedback_service: FeedbackService,
    interaction_tracker: InteractionTracker,
    continuous_learner: ContinuousLearner,
    autonomous_service: AutonomousService,
) -> None:
    """Run interactive command loop."""
    dashboard.print_help()

    while True:
        try:
            cmd = dashboard.prompt_input("\n>").strip().lower()

            if not cmd:
                continue

            parts = cmd.split()
            command = parts[0]

            if command in ("quit", "exit", "q"):
                dashboard.log_info("Shutting down...")
                break

            elif command == "help":
                dashboard.print_help()

            elif command == "status":
                connected = await handler.telegram.client.is_user_authorized()
                llm_available = await handler.llm.is_available()
                dashboard.print_status(
                    connected=connected,
                    llm_available=llm_available,
                    auto_reply=settings.auto_reply_enabled,
                )

            elif command == "stats":
                if len(parts) == 1:
                    # Overview stats
                    overview = await stats_service.get_overview_stats()
                    dashboard.print_overview_stats(overview)
                elif parts[1] == "sync":
                    sync_stats = await stats_service.get_sync_stats()
                    dashboard.print_sync_history(sync_stats.get("history", []))
                    dashboard.console.print(f"\nTotal syncs (30 days): {sync_stats.get('total_syncs', 0)}")
                    dashboard.console.print(f"Total messages synced: {sync_stats.get('total_messages_synced', 0)}")
                elif parts[1] == "style":
                    style_stats = await stats_service.get_style_stats()
                    dashboard.print_style_stats(style_stats)
                elif parts[1] == "replies":
                    reply_stats = await stats_service.get_reply_analytics()
                    dashboard.print_feedback_stats(reply_stats)
                else:
                    dashboard.log_error("Usage: stats | stats sync | stats style | stats replies")

            elif command == "messages":
                dashboard.print_recent_messages()

            elif command == "pending":
                replies = await db.get_pending_replies()
                dashboard.print_pending_replies(replies)

            elif command == "send" and len(parts) > 1:
                try:
                    reply_id = int(parts[1])
                    if await handler.send_pending_reply(reply_id):
                        dashboard.log_info(f"Reply {reply_id} sent!")
                    else:
                        dashboard.log_error("Failed to send reply")
                except ValueError:
                    dashboard.log_error("Invalid reply ID")

            elif command == "sync":
                # Check for "sync folder <id>" first
                if len(parts) > 1 and parts[1] == "folder":
                    if len(parts) > 2:
                        try:
                            folder_id = int(parts[2])
                            # Optional: limit per chat (default 100)
                            limit_per_chat = int(parts[3]) if len(parts) > 3 else 100

                            dashboard.log_info(f"Syncing up to {limit_per_chat} messages per chat from folder {folder_id}...")

                            sync_id = await db.start_sync("folder", folder_id)
                            dialogs = await folder_manager.get_dialogs_in_folder(folder_id)

                            total_messages = 0
                            for dialog in dialogs:
                                try:
                                    count = await handler.sync_messages(dialog["id"], limit=limit_per_chat)
                                    total_messages += count
                                except Exception:
                                    pass

                            await db.complete_sync(sync_id, len(dialogs), total_messages)
                            dashboard.log_info(
                                f"Synced {total_messages} messages from {len(dialogs)} chats in folder {folder_id}"
                            )
                        except ValueError:
                            dashboard.log_error("Invalid folder ID")
                    else:
                        dashboard.log_error("Usage: sync folder <id> [messages_per_chat]")
                else:
                    # Regular sync: sync [messages_per_chat] [max_chats]
                    limit_per_chat = 100
                    max_chats = 50
                    if len(parts) >= 2 and parts[1].isdigit():
                        limit_per_chat = int(parts[1])
                    if len(parts) >= 3 and parts[2].isdigit():
                        max_chats = int(parts[2])

                    dashboard.log_info(f"Syncing up to {limit_per_chat} messages from up to {max_chats} chats...")
                    results = await handler.sync_all_chats(
                        limit_per_chat=limit_per_chat,
                        max_chats=max_chats,
                    )
                    dashboard.log_info(
                        f"Synced {results['total_messages']} messages "
                        f"from {results['chats_synced']} chats "
                        f"({results['errors']} errors)"
                    )

            elif command == "style":
                dashboard.log_info("Analyzing your writing style...")
                profile = await handler.update_style_profile()
                summary = handler.style_analyzer.summarize_style(profile)
                dashboard.console.print(f"\n[bold]Your style:[/bold] {summary}")
                dashboard.console.print(f"Sample count: {profile.get('sample_count', 0)}")

            elif command == "config":
                dashboard.console.print(f"LLM Provider: {settings.llm_provider}")
                if settings.llm_provider == "ollama":
                    dashboard.console.print(f"Model: {settings.ollama_model}")
                else:
                    dashboard.console.print(f"Model: {settings.claude_model}")
                dashboard.console.print(f"Auto-reply: {settings.auto_reply_enabled}")
                dashboard.console.print(f"Confidence threshold: {settings.confidence_threshold}")
                dashboard.console.print(f"Rate limit: {settings.rate_limit_messages_per_minute}/min")

            elif command == "llm":
                if len(parts) == 1:
                    # Show LLM status
                    dashboard.console.print(f"\n[bold]LLM Configuration[/bold]")
                    dashboard.console.print(f"Provider: {settings.llm_provider}")
                    if settings.llm_provider == "ollama":
                        dashboard.console.print(f"Model: {settings.ollama_model}")
                        dashboard.console.print(f"Host: {settings.ollama_host}")
                    else:
                        dashboard.console.print(f"Model: {settings.claude_model}")
                    dashboard.console.print(f"\n[dim]Available providers: ollama, claude (API key), claude_oauth (Pro/Max)[/dim]")
                    dashboard.console.print(f"[dim]Set in .env: LLM_PROVIDER=claude_oauth[/dim]")

                elif parts[1] == "login" and settings.llm_provider == "claude_oauth":
                    # Force re-authenticate
                    if CLAUDE_OAUTH_AVAILABLE and hasattr(handler.llm, 'authenticate'):
                        dashboard.log_info("Starting Claude OAuth authentication...")
                        try:
                            await handler.llm.authenticate(force=True)
                            dashboard.log_info("OAuth authentication successful!")
                        except Exception as e:
                            dashboard.log_error(f"Authentication failed: {e}")
                    else:
                        dashboard.log_error("OAuth login only available with claude_oauth provider")

                elif parts[1] == "logout" and settings.llm_provider == "claude_oauth":
                    # Clear OAuth tokens
                    if CLAUDE_OAUTH_AVAILABLE and hasattr(handler.llm, 'logout'):
                        handler.llm.logout()
                        dashboard.log_info("Logged out from Claude OAuth")
                    else:
                        dashboard.log_error("OAuth logout only available with claude_oauth provider")

                elif parts[1] == "status":
                    available = await handler.llm.is_available()
                    if available:
                        dashboard.console.print(f"[green]LLM is available[/green]")
                    else:
                        dashboard.console.print(f"[red]LLM is not available[/red]")

                else:
                    dashboard.log_error("Usage: llm | llm login | llm logout | llm status")

            elif command == "auto":
                if len(parts) > 1:
                    if parts[1] in ("on", "true", "1"):
                        settings.auto_reply_enabled = True
                        dashboard.log_info("Auto-reply enabled")
                    elif parts[1] in ("off", "false", "0"):
                        settings.auto_reply_enabled = False
                        dashboard.log_info("Auto-reply disabled")

            elif command == "threshold" and len(parts) > 1:
                try:
                    threshold = float(parts[1])
                    if 0 <= threshold <= 1:
                        settings.confidence_threshold = threshold
                        dashboard.log_info(f"Confidence threshold set to {threshold}")
                    else:
                        dashboard.log_error("Threshold must be between 0 and 1")
                except ValueError:
                    dashboard.log_error("Invalid threshold value")

            elif command == "listen":
                dashboard.log_info("Starting message listener... (Ctrl+C to stop)")
                try:
                    await handler.start_listening()
                except KeyboardInterrupt:
                    dashboard.log_info("Listener stopped")

            # Contact management commands
            elif command == "contacts":
                contacts = await db.get_contacts_with_stats()
                dashboard.print_contacts(contacts)

            elif command == "mute" and len(parts) > 1:
                contact_name = " ".join(parts[1:])
                contacts = await db.get_all_contacts()
                contact = next(
                    (c for c in contacts if contact_name.lower() in (c.get("name") or "").lower()),
                    None
                )
                if contact:
                    await db.update_contact_settings(
                        contact["telegram_id"],
                        auto_reply_enabled=False,
                        category="muted",
                    )
                    dashboard.log_info(f"Muted {contact.get('name')}")
                else:
                    dashboard.log_error(f"Contact not found: {contact_name}")

            elif command == "unmute" and len(parts) > 1:
                contact_name = " ".join(parts[1:])
                contacts = await db.get_all_contacts()
                contact = next(
                    (c for c in contacts if contact_name.lower() in (c.get("name") or "").lower()),
                    None
                )
                if contact:
                    await db.update_contact_settings(
                        contact["telegram_id"],
                        auto_reply_enabled=True,
                        category="normal",
                    )
                    dashboard.log_info(f"Unmuted {contact.get('name')}")
                else:
                    dashboard.log_error(f"Contact not found: {contact_name}")

            elif command == "vip" and len(parts) > 1:
                contact_name = " ".join(parts[1:])
                contacts = await db.get_all_contacts()
                contact = next(
                    (c for c in contacts if contact_name.lower() in (c.get("name") or "").lower()),
                    None
                )
                if contact:
                    await db.update_contact_settings(
                        contact["telegram_id"],
                        importance_score=1.0,
                        category="vip",
                    )
                    dashboard.log_info(f"Marked {contact.get('name')} as VIP")
                else:
                    dashboard.log_error(f"Contact not found: {contact_name}")

            # Folder management commands
            elif command == "folders":
                if len(parts) == 1:
                    # List folders
                    dashboard.log_info("Fetching folders from Telegram...")
                    folders = await folder_manager.get_all_folders()
                    db_folders = await db.get_all_folders()

                    # Merge with DB info
                    for folder in folders:
                        db_folder = next(
                            (f for f in db_folders if f["folder_id"] == folder["folder_id"]),
                            None
                        )
                        if db_folder:
                            folder["is_monitored"] = db_folder.get("is_monitored", False)
                        else:
                            folder["is_monitored"] = False

                    dashboard.print_folders(folders)

                elif parts[1] == "monitor" and len(parts) > 2:
                    try:
                        folder_id = int(parts[2])
                        if await folder_manager.set_folder_monitored(folder_id, True):
                            dashboard.log_info(f"Now monitoring folder {folder_id}")
                        else:
                            dashboard.log_error(f"Folder {folder_id} not found")
                    except ValueError:
                        dashboard.log_error("Invalid folder ID")

                elif parts[1] == "unmonitor" and len(parts) > 2:
                    try:
                        folder_id = int(parts[2])
                        if await folder_manager.set_folder_monitored(folder_id, False):
                            dashboard.log_info(f"Stopped monitoring folder {folder_id}")
                        else:
                            dashboard.log_error(f"Folder {folder_id} not found")
                    except ValueError:
                        dashboard.log_error("Invalid folder ID")

                else:
                    dashboard.log_error("Usage: folders | folders monitor <id> | folders unmonitor <id>")

            # Suggestion commands
            elif command == "suggestions":
                suggestions = await handler.suggestion_service.get_pending_suggestions()
                dashboard.print_suggestions([s.to_dict() for s in suggestions])

            elif command == "approve" and len(parts) > 1:
                try:
                    suggestion_id = int(parts[1])
                    suggestion = await handler.suggestion_service.approve_suggestion(suggestion_id)
                    if suggestion:
                        # Send the message
                        chat_id = int(suggestion.telegram_id)
                        await handler.telegram.send_message(chat_id, suggestion.draft_text)
                        await handler.suggestion_service.update_status(suggestion_id, "sent")
                        dashboard.log_info(f"Sent reply to {suggestion.contact_name}")
                    else:
                        dashboard.log_error(f"Suggestion {suggestion_id} not found")
                except ValueError:
                    dashboard.log_error("Invalid suggestion ID")

            elif command == "reject" and len(parts) > 1:
                try:
                    suggestion_id = int(parts[1])
                    if await handler.suggestion_service.reject_suggestion(suggestion_id):
                        dashboard.log_info(f"Rejected suggestion {suggestion_id}")
                    else:
                        dashboard.log_error(f"Suggestion {suggestion_id} not found")
                except ValueError:
                    dashboard.log_error("Invalid suggestion ID")

            elif command == "edit" and len(parts) > 2:
                try:
                    suggestion_id = int(parts[1])
                    new_text = " ".join(parts[2:])
                    suggestion = await handler.suggestion_service.edit_suggestion(suggestion_id, new_text)
                    if suggestion:
                        # Send the edited message
                        chat_id = int(suggestion.telegram_id)
                        await handler.telegram.send_message(chat_id, new_text)
                        await handler.suggestion_service.update_status(suggestion_id, "sent")
                        dashboard.log_info(f"Sent edited reply to {suggestion.contact_name}")
                    else:
                        dashboard.log_error(f"Suggestion {suggestion_id} not found")
                except ValueError:
                    dashboard.log_error("Invalid suggestion ID")


            # Learning commands
            elif command == "learn":
                if len(parts) == 1:
                    # Show learning summary
                    summary = await continuous_learner.get_learning_summary()
                    dashboard.console.print("\n[bold]Learning Summary[/bold]")
                    dashboard.console.print(f"Total examples: {summary.get('total_examples', 0)}")
                    dashboard.console.print(f"Approved: {summary.get('approved', 0)}")
                    dashboard.console.print(f"Edited: {summary.get('edited', 0)}")
                    dashboard.console.print(f"Avg response length: {summary.get('avg_response_length', 0):.0f} chars")

                    if summary.get("learned_patterns"):
                        dashboard.console.print("\n[bold]Learned Patterns:[/bold]")
                        for pattern in summary["learned_patterns"]:
                            dashboard.console.print(f"  - {pattern}")

                    if summary.get("profile_age"):
                        dashboard.console.print(f"\nStyle profile age: {summary.get('profile_age'):.1f} hours")

                elif parts[1] == "refresh":
                    dashboard.log_info("Refreshing style profile...")
                    profile = await continuous_learner.refresh_style_profile()
                    dashboard.log_info(f"Style profile updated with {profile.get('sample_count', 0)} samples")

                    # Also analyze corrections
                    patterns = await continuous_learner.analyze_corrections()
                    if patterns:
                        dashboard.console.print("\n[bold]Learned from your corrections:[/bold]")
                        for pattern in patterns:
                            dashboard.console.print(f"  - {pattern}")

                    # Update reply generator with feedback insights
                    feedback_insights = await feedback_service.get_learning_insights()
                    handler.reply_generator.set_feedback_insights(feedback_insights)

                elif parts[1] == "examples":
                    examples = continuous_learner.export_training_data()
                    if not examples:
                        dashboard.console.print("[dim]No learning examples yet[/dim]")
                    else:
                        dashboard.console.print(f"\n[bold]Learning Examples ({len(examples)} total)[/bold]")
                        for ex in examples[:10]:
                            context = ex.get("context", "")[:40]
                            response = ex.get("response", "")[:40]
                            status = "approved" if ex.get("was_approved") else ("edited" if ex.get("was_edited") else "rejected")
                            dashboard.console.print(f"  [{status}] \"{context}\" -> \"{response}\"")

                else:
                    dashboard.log_error("Usage: learn | learn refresh | learn examples")

            # Autonomous commands
            elif command == "autonomous":
                if len(parts) == 1:
                    dashboard.log_error("Usage: autonomous start|stop|status|config|logs")

                elif parts[1] == "start":
                    if await autonomous_service.start():
                        dashboard.log_info("Autonomous mode started")
                        dashboard.console.print(
                            f"[dim]Confidence threshold: {autonomous_service.config.min_confidence_for_auto:.0%}[/dim]"
                        )
                        dashboard.console.print(
                            f"[dim]Active hours: {autonomous_service.config.active_hours_start}:00 - {autonomous_service.config.active_hours_end}:00[/dim]"
                        )
                    else:
                        dashboard.log_error("Autonomous mode already running")

                elif parts[1] == "stop":
                    if await autonomous_service.stop():
                        dashboard.log_info("Autonomous mode stopped")
                    else:
                        dashboard.log_error("Autonomous mode not running")

                elif parts[1] == "status":
                    status = await autonomous_service.get_status()
                    dashboard.console.print("\n[bold]Autonomous Mode Status[/bold]")
                    running_status = "[green]Running[/green]" if status["running"] else "[red]Stopped[/red]"
                    dashboard.console.print(f"Status: {running_status}")
                    dashboard.console.print(f"Suggest only: {'Yes' if status['suggest_only'] else 'No'}")
                    dashboard.console.print(f"Within active hours: {'Yes' if status['within_active_hours'] else 'No'}")
                    dashboard.console.print(f"Active hours: {status['active_hours']}")
                    dashboard.console.print(f"Confidence threshold: {status['confidence_threshold']:.0%}")
                    dashboard.console.print(f"Sends this hour: {status['sends_this_hour']}/{status['max_per_hour']}")
                    dashboard.console.print(f"Pending suggestions: {status['pending_suggestions']}")

                elif parts[1] == "config":
                    if len(parts) == 2:
                        # Show config
                        config = autonomous_service.config.to_dict()
                        dashboard.console.print("\n[bold]Autonomous Configuration[/bold]")
                        for key, value in config.items():
                            dashboard.console.print(f"  {key}: {value}")
                    elif len(parts) >= 4:
                        # Set config value
                        key = parts[2]
                        value = " ".join(parts[3:])

                        try:
                            config = autonomous_service.config
                            if key == "min_confidence_for_auto":
                                config.min_confidence_for_auto = float(value)
                            elif key == "max_auto_per_hour":
                                config.max_auto_per_hour = int(value)
                            elif key == "active_hours_start":
                                config.active_hours_start = int(value)
                            elif key == "active_hours_end":
                                config.active_hours_end = int(value)
                            elif key == "suggest_only":
                                config.suggest_only = value.lower() in ("true", "1", "yes")
                            else:
                                dashboard.log_error(f"Unknown config key: {key}")
                                return

                            autonomous_service.set_config(config)
                            config.save(settings.data_dir / "autonomous_config.json")
                            dashboard.log_info(f"Set {key} = {value}")
                        except ValueError:
                            dashboard.log_error(f"Invalid value for {key}")
                    else:
                        dashboard.log_error("Usage: autonomous config | autonomous config <key> <value>")

                elif parts[1] == "logs":
                    logs = await db.get_autonomous_logs(limit=20)
                    dashboard.print_autonomous_logs(logs)

                else:
                    dashboard.log_error("Usage: autonomous start|stop|status|config|logs")

            else:
                dashboard.log_error(f"Unknown command: {command}")
                dashboard.console.print("Type [cyan]help[/cyan] for available commands")

        except KeyboardInterrupt:
            dashboard.console.print()
            if dashboard.confirm("Exit?"):
                break

        except Exception as e:
            dashboard.log_error(str(e))


async def async_main() -> None:
    """Async main function."""
    settings = get_settings()
    dashboard = Dashboard()
    creds = CredentialManager()

    # Check credentials - prefer .env, fall back to keyring
    api_id = settings.telegram_api_id or creds.get_api_id()
    api_hash = settings.telegram_api_hash or creds.get_api_hash()

    if not api_id or not api_hash:
        if not await setup_credentials(dashboard, creds):
            return
        api_id = creds.get_api_id()
        api_hash = creds.get_api_hash()

    # Check/setup Telegram session
    session = creds.get_session_string()
    if not session:
        session = await authenticate_telegram(dashboard, creds, settings, api_id, api_hash)

    # Check LLM (Ollama or Claude)
    llm_client = await check_llm(dashboard, settings)
    if not llm_client:
        dashboard.log_error("No LLM available. Some features will be disabled.")

    # Initialize database
    encryption = None
    encryption_key = creds.get_encryption_key()
    if encryption_key:
        encryption = EncryptionManager(
            password=encryption_key,
            salt_path=settings.data_dir / ".salt",
        )

    db = Database(
        db_path=settings.database_path,
        encryption_manager=encryption,
    )
    await db.connect()

    # Initialize Telegram client
    telegram = TelegramAssistant(
        api_id=api_id,
        api_hash=api_hash,
        session_string=session,
    )

    try:
        if not await telegram.connect():
            dashboard.log_error("Failed to connect to Telegram")
            return

        me = await telegram.get_me()
        dashboard.log_info(f"Logged in as: {me.first_name} (@{me.username or 'no username'})")

        # Initialize folder manager
        folder_manager = FolderManager(telegram.client, db)

        # Initialize statistics service
        stats_service = StatisticsService(db)

        # Initialize feedback and learning services
        feedback_service = FeedbackService(db)
        interaction_tracker = InteractionTracker(db)
        continuous_learner = ContinuousLearner(
            llm=llm_client,
            db=db,
            style_analyzer=None,  # Will be set after handler initialization
        )

        # Initialize message handler
        handler = MessageHandler(
            telegram_client=telegram,
            database=db,
            settings=settings,
            llm_client=llm_client,
            folder_manager=folder_manager,
        )
        await handler.initialize()

        # Connect continuous learner to style analyzer
        continuous_learner._style_analyzer = handler.style_analyzer

        # Initialize autonomous service
        autonomous_config = AutonomousConfig.load(settings.data_dir / "autonomous_config.json")
        autonomous_service = AutonomousService(
            config=autonomous_config,
            handler=handler,
            database=db,
            folder_manager=folder_manager,
        )

        # Set up suggestion prompt callback
        async def suggestion_prompt(suggestion):
            return dashboard.prompt_suggestion(suggestion.to_dict())

        autonomous_service.set_suggestion_prompt_callback(suggestion_prompt)

        # Set up callbacks for real-time display
        handler.set_callbacks(
            on_message=lambda msg, chat: asyncio.create_task(
                asyncio.to_thread(dashboard.log_message, msg, chat)
            ),
            on_reply=lambda msg, reply, conf: asyncio.create_task(
                asyncio.to_thread(dashboard.log_reply, msg, reply, conf, conf >= settings.confidence_threshold)
            ),
        )

        # Run interactive mode
        await run_interactive(
            dashboard, handler, db, settings, folder_manager,
            stats_service, feedback_service, interaction_tracker, continuous_learner,
            autonomous_service
        )

    finally:
        await telegram.disconnect()
        await db.close()


@click.command()
@click.option("--setup", is_flag=True, help="Run first-time setup")
@click.option("--sync", is_flag=True, help="Sync messages and exit")
@click.option("--listen", is_flag=True, help="Start listening for messages")
def main(setup: bool, sync: bool, listen: bool) -> None:
    """Telegram AI Assistant - Personal message manager with local LLM."""
    try:
        asyncio.run(async_main())
    except KeyboardInterrupt:
        print("\nGoodbye!")
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
