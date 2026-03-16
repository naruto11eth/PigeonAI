"""Main entry point for PigeonAI."""

import asyncio
import logging
import sys
from pathlib import Path

import click
from dotenv import load_dotenv

# Suppress noisy Telethon warnings about old messages
logging.getLogger("telethon").setLevel(logging.ERROR)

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

# New UI imports
from src.ui.menu import (
    Menu,
    MenuConfig,
    MenuItem,
    SubMenu,
    MainMenu,
    build_suggestions_submenu,
    build_dashboard_submenu,
    build_contacts_submenu,
    build_settings_submenu,
    build_autonomous_submenu,
)
from src.ui.components import (
    BoxDrawer,
    SuggestionPopup,
    SelectList,
    SelectOption,
    ConfirmDialog,
    read_key,
    KeyCode,
)
from src.ui.menu import async_read_key
from src.ui.onboarding import OnboardingWizard, OnboardingResult
from src.ui.voice import VoiceModeUI, VoiceConfig, VoiceMode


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
            dashboard.log_info(f"Ollama model ({settings.ollama_model}) is ready")
            return llm

        model_name = settings.ollama_model.replace("[", "\\[")
        dashboard.console.print()
        dashboard.console.print(
            f"[yellow]Ollama model ({model_name}) not found[/yellow]\n"
            "To install Ollama and download the model:\n"
            "1. Install Ollama: [link=https://ollama.com]ollama.com[/link]\n"
            f"2. Run: [cyan]ollama pull {model_name}[/cyan]\n"
        )

        if dashboard.confirm("Would you like to try pulling the model now?"):
            dashboard.log_info(f"Pulling {settings.ollama_model}... (this may take a while)")
            if await llm.pull_model():
                dashboard.log_info("Model downloaded successfully!")
                return llm
            else:
                dashboard.log_error("Failed to pull model. Please install manually.")

        return None


class MenuController:
    """Controller for the new interactive menu system."""

    def __init__(
        self,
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
    ):
        """Initialize menu controller."""
        self.dashboard = dashboard
        self.handler = handler
        self.db = db
        self.settings = settings
        self.folder_manager = folder_manager
        self.stats_service = stats_service
        self.feedback_service = feedback_service
        self.interaction_tracker = interaction_tracker
        self.continuous_learner = continuous_learner
        self.autonomous_service = autonomous_service

        self._running = False
        self._suggestion_popup = SuggestionPopup(dashboard.console)
        self._pending_notifications: asyncio.Queue = asyncio.Queue()

        # Wire suggestion notification callback
        if hasattr(handler, 'suggestion_service') and handler.suggestion_service:
            handler.suggestion_service.set_callbacks(
                on_suggestion=self._on_new_suggestion,
            )

    def _get_suggestion_count(self) -> int:
        """Get pending suggestion count (sync wrapper)."""
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # Can't run async from sync in running loop, return cached
                return getattr(self, "_cached_suggestion_count", 0)
            return loop.run_until_complete(self._async_get_suggestion_count())
        except Exception:
            return 0

    async def _async_get_suggestion_count(self) -> int:
        """Get pending suggestion count."""
        try:
            suggestions = await self.handler.suggestion_service.get_pending_suggestions()
            count = len(suggestions)
            self._cached_suggestion_count = count
            return count
        except Exception:
            return 0

    async def _on_new_suggestion(self, suggestion) -> None:
        """Called when a new suggestion is created. Queues it for popup."""
        await self._pending_notifications.put(suggestion)

    async def _check_notifications(self) -> None:
        """Check for pending suggestion notifications and show popups."""
        while not self._pending_notifications.empty():
            try:
                suggestion = self._pending_notifications.get_nowait()
                remaining = self._pending_notifications.qsize()

                self.dashboard.console.clear()
                action = await self._suggestion_popup.show(suggestion.to_dict(), remaining)
                await self._handle_suggestion_action(suggestion, action)
            except asyncio.QueueEmpty:
                break

    def _get_db_size(self) -> str:
        """Get human-readable database file size."""
        try:
            size_bytes = self.settings.database_path.stat().st_size
            if size_bytes < 1024:
                return f"{size_bytes}B"
            elif size_bytes < 1024 * 1024:
                return f"{size_bytes / 1024:.0f}KB"
            elif size_bytes < 1024 * 1024 * 1024:
                return f"{size_bytes / (1024 * 1024):.1f}MB"
            else:
                return f"{size_bytes / (1024 * 1024 * 1024):.2f}GB"
        except (OSError, AttributeError):
            return "N/A"

    # ============ Suggestion handlers ============

    async def _handle_suggestions_menu(self) -> None:
        """Handle suggestions submenu."""
        handlers = {
            "view_pending": self._view_pending_suggestions,
            "approve_next": self._approve_next_suggestion,
            "bulk_actions": self._bulk_suggestion_actions,
        }

        while True:
            submenu = build_suggestions_submenu(self.dashboard.console, handlers)
            result = await submenu.run()

            if result is None:
                break
            elif result.action:
                await result.action()

    async def _view_pending_suggestions(self) -> None:
        """View all pending suggestions."""
        self.dashboard.console.clear()
        suggestions = await self.handler.suggestion_service.get_pending_suggestions()
        self.dashboard.print_suggestions([s.to_dict() for s in suggestions])

        self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
        await async_read_key()

    async def _approve_next_suggestion(self) -> None:
        """Approve the next pending suggestion, then show next one."""
        while True:
            suggestions = await self.handler.suggestion_service.get_pending_suggestions()

            if not suggestions:
                self.dashboard.console.clear()
                self.dashboard.console.print("[dim]No more pending suggestions[/dim]")
                self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
                await async_read_key()
                return

            suggestion = suggestions[0]
            remaining = len(suggestions) - 1

            self.dashboard.console.clear()
            action = await self._suggestion_popup.show(suggestion.to_dict(), remaining)

            if action == "m":
                # Return to menu
                return

            await self._handle_suggestion_action(suggestion, action)

            # After action, loop continues to show next suggestion

    async def _handle_suggestion_action(self, suggestion, action: str) -> None:
        """Handle a suggestion action."""
        try:
            if action == "a":
                # Approve
                await self.handler.suggestion_service.approve_suggestion(suggestion.id)
                chat_id = int(suggestion.telegram_id)
                await self.handler.telegram.send_message(chat_id, suggestion.draft_text)
                await self.handler.suggestion_service.update_status(suggestion.id, "sent")
                self.dashboard.log_info(f"Sent reply to {suggestion.contact_name}")

            elif action == "e":
                # Edit
                self.dashboard.console.print("\n[cyan]Enter new text:[/cyan] ", end="")
                new_text = self.dashboard.prompt_input("")
                if new_text:
                    await self.handler.suggestion_service.edit_suggestion(suggestion.id, new_text)
                    chat_id = int(suggestion.telegram_id)
                    await self.handler.telegram.send_message(chat_id, new_text)
                    await self.handler.suggestion_service.update_status(suggestion.id, "sent")
                    self.dashboard.log_info(f"Sent edited reply to {suggestion.contact_name}")

            elif action == "r":
                # Reject
                await self.handler.suggestion_service.reject_suggestion(suggestion.id)
                self.dashboard.log_info(f"Rejected suggestion for {suggestion.contact_name}")

            elif action == "i":
                # Ignore - do nothing
                pass

        except Exception as e:
            error_msg = str(e)
            if "Could not find the input entity" in error_msg:
                self.dashboard.log_error(f"Can't send to {suggestion.contact_name} - chat not accessible")
                # Mark as failed so it doesn't keep showing
                await self.handler.suggestion_service.update_status(suggestion.id, "failed")
            else:
                self.dashboard.log_error(f"Error: {error_msg[:50]}")

        await asyncio.sleep(0.5)

    async def _bulk_suggestion_actions(self) -> None:
        """Bulk suggestion actions."""
        suggestions = await self.handler.suggestion_service.get_pending_suggestions()

        if not suggestions:
            self.dashboard.console.clear()
            self.dashboard.console.print("[dim]No pending suggestions[/dim]")
            self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
            await async_read_key()
            return

        self.dashboard.console.clear()
        self.dashboard.console.print(f"\n[bold]Bulk Actions ({len(suggestions)} suggestions)[/bold]\n")
        self.dashboard.console.print("[cyan][1][/cyan] Approve all high-confidence (>85%)")
        self.dashboard.console.print("[cyan][2][/cyan] Reject all low-confidence (<70%)")
        self.dashboard.console.print("[cyan][b][/cyan] Back\n")

        key = await async_read_key()

        if key == "1":
            count = 0
            for s in suggestions:
                if s.confidence >= 0.85:
                    await self.handler.suggestion_service.approve_suggestion(s.id)
                    chat_id = int(s.telegram_id)
                    await self.handler.telegram.send_message(chat_id, s.draft_text)
                    await self.handler.suggestion_service.update_status(s.id, "sent")
                    count += 1
            self.dashboard.log_info(f"Approved and sent {count} suggestions")

        elif key == "2":
            count = 0
            for s in suggestions:
                if s.confidence < 0.70:
                    await self.handler.suggestion_service.reject_suggestion(s.id)
                    count += 1
            self.dashboard.log_info(f"Rejected {count} suggestions")

        await asyncio.sleep(1)

    # ============ Dashboard handlers ============

    async def _handle_dashboard_menu(self) -> None:
        """Handle dashboard submenu."""
        handlers = {
            "status": self._show_status,
            "stats": self._show_stats,
            "style": self._show_style,
            "sync_history": self._show_sync_history,
        }

        while True:
            submenu = build_dashboard_submenu(self.dashboard.console, handlers)
            result = await submenu.run()

            if result is None:
                break
            elif result.action:
                await result.action()

    async def _show_status(self) -> None:
        """Show status overview."""
        self.dashboard.console.clear()
        connected = await self.handler.telegram.client.is_user_authorized()
        llm_available = await self.handler.llm.is_available()
        self.dashboard.print_status(
            connected=connected,
            llm_available=llm_available,
            auto_reply=self.settings.auto_reply_enabled,
        )
        self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
        await async_read_key()

    async def _show_stats(self) -> None:
        """Show overview stats."""
        self.dashboard.console.clear()
        overview = await self.stats_service.get_overview_stats()
        self.dashboard.print_overview_stats(overview)
        self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
        await async_read_key()

    async def _show_style(self) -> None:
        """Show style profile."""
        self.dashboard.console.clear()
        style_stats = await self.stats_service.get_style_stats()
        self.dashboard.print_style_stats(style_stats)
        self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
        await async_read_key()

    async def _show_sync_history(self) -> None:
        """Show sync history."""
        self.dashboard.console.clear()
        sync_stats = await self.stats_service.get_sync_stats()
        self.dashboard.print_sync_history(sync_stats.get("history", []))
        self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
        await async_read_key()

    # ============ Contacts handlers ============

    async def _handle_contacts_menu(self) -> None:
        """Handle contacts submenu."""
        handlers = {
            "list_contacts": self._list_contacts,
            "manage_vips": self._manage_vips,
            "mute_unmute": self._mute_unmute,
            "folder_settings": self._folder_settings,
        }

        while True:
            submenu = build_contacts_submenu(self.dashboard.console, handlers)
            result = await submenu.run()

            if result is None:
                break
            elif result.action:
                await result.action()

    async def _list_contacts(self) -> None:
        """List all contacts."""
        self.dashboard.console.clear()
        contacts = await self.db.get_contacts_with_stats()
        self.dashboard.print_contacts(contacts)
        self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
        await async_read_key()

    async def _manage_vips(self) -> None:
        """Manage VIP contacts."""
        self.dashboard.console.clear()
        contacts = await self.db.get_contacts_with_stats()

        if not contacts:
            self.dashboard.console.print("[dim]No contacts found[/dim]")
            self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
            await async_read_key()
            return

        # Build selection list
        options = []
        for c in contacts[:30]:
            options.append(
                SelectOption(
                    label=c.get("name", "Unknown"),
                    value=str(c.get("telegram_id")),
                    description="",
                    selected=c.get("category") == "vip",
                )
            )

        selector = SelectList(
            self.dashboard.console,
            options,
            multi_select=True,
            title="Select VIP Contacts",
        )

        result = selector.run()

        if result:
            # Update VIP status
            selected_ids = {opt.value for opt in result}
            for c in contacts[:30]:
                tid = str(c.get("telegram_id"))
                if tid in selected_ids:
                    await self.db.update_contact_settings(
                        c["telegram_id"],
                        importance_score=1.0,
                        category="vip",
                    )
                elif c.get("category") == "vip":
                    # Remove VIP status
                    await self.db.update_contact_settings(
                        c["telegram_id"],
                        importance_score=0.5,
                        category="normal",
                    )

            self.dashboard.log_info("VIP contacts updated")
            await asyncio.sleep(1)

    async def _mute_unmute(self) -> None:
        """Mute/unmute contacts."""
        self.dashboard.console.clear()
        contacts = await self.db.get_contacts_with_stats()

        if not contacts:
            self.dashboard.console.print("[dim]No contacts found[/dim]")
            self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
            await async_read_key()
            return

        # Build selection list - selected = muted
        options = []
        for c in contacts[:30]:
            options.append(
                SelectOption(
                    label=c.get("name", "Unknown"),
                    value=str(c.get("telegram_id")),
                    description="",
                    selected=c.get("category") == "muted",
                )
            )

        selector = SelectList(
            self.dashboard.console,
            options,
            multi_select=True,
            title="Select contacts to MUTE",
        )

        result = selector.run()

        if result is not None:
            muted_ids = {opt.value for opt in result}
            for c in contacts[:30]:
                tid = str(c.get("telegram_id"))
                if tid in muted_ids:
                    await self.db.update_contact_settings(
                        c["telegram_id"],
                        auto_reply_enabled=False,
                        category="muted",
                    )
                elif c.get("category") == "muted":
                    # Unmute
                    await self.db.update_contact_settings(
                        c["telegram_id"],
                        auto_reply_enabled=True,
                        category="normal",
                    )

            self.dashboard.log_info("Mute settings updated")
            await asyncio.sleep(1)

    async def _folder_settings(self) -> None:
        """Manage folder monitoring settings."""
        self.dashboard.console.clear()
        self.dashboard.log_info("Fetching folders...")

        folders = await self.folder_manager.get_all_folders()
        db_folders = await self.db.get_all_folders()

        if not folders:
            self.dashboard.console.print("[dim]No folders found[/dim]")
            self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
            await async_read_key()
            return

        # Merge with DB info
        for folder in folders:
            db_folder = next(
                (f for f in db_folders if f["folder_id"] == folder["folder_id"]),
                None
            )
            folder["is_monitored"] = db_folder.get("is_monitored", False) if db_folder else False

        # Build selection
        options = []
        for f in folders:
            options.append(
                SelectOption(
                    label=f.get("title", "Unknown"),
                    value=str(f.get("folder_id")),
                    description=f"{f.get('chat_count', 0)} chats",
                    selected=f.get("is_monitored", False),
                )
            )

        selector = SelectList(
            self.dashboard.console,
            options,
            multi_select=True,
            title="Select folders to monitor",
        )

        result = selector.run()

        if result is not None:
            monitored_ids = {int(opt.value) for opt in result}
            for f in folders:
                fid = f.get("folder_id")
                if fid in monitored_ids:
                    await self.folder_manager.set_folder_monitored(fid, True)
                else:
                    await self.folder_manager.set_folder_monitored(fid, False)

            self.dashboard.log_info("Folder settings updated")
            await asyncio.sleep(1)

    # ============ Settings handlers ============

    async def _handle_settings_menu(self) -> None:
        """Handle settings submenu."""
        handlers = {
            "toggle_auto": self._toggle_auto_reply,
            "set_threshold": self._set_threshold,
            "llm_config": self._llm_config,
            "voice_settings": self._voice_settings,
        }

        while True:
            current_settings = {
                "auto_reply": self.settings.auto_reply_enabled,
                "threshold": self.settings.confidence_threshold,
            }
            submenu = build_settings_submenu(
                self.dashboard.console, handlers, current_settings
            )
            result = await submenu.run()

            if result is None:
                break
            elif result.action:
                await result.action()

    def _persist_setting(self, key: str, value) -> None:
        """Persist a setting to user config file."""
        config_path = self.settings.data_dir / "user_config.json"
        _save_user_config(config_path, {key: value})

    async def _toggle_auto_reply(self) -> None:
        """Toggle auto-reply setting."""
        self.settings.auto_reply_enabled = not self.settings.auto_reply_enabled
        self._persist_setting("auto_reply_enabled", self.settings.auto_reply_enabled)
        status = "enabled" if self.settings.auto_reply_enabled else "disabled"
        self.dashboard.log_info(f"Auto-reply {status}")
        await asyncio.sleep(0.5)

    async def _set_threshold(self) -> None:
        """Set confidence threshold."""
        self.dashboard.console.clear()

        options = [
            SelectOption(label="95%", value="0.95", description="Very conservative"),
            SelectOption(label="85%", value="0.85", description="Recommended"),
            SelectOption(label="75%", value="0.75", description="More aggressive"),
            SelectOption(label="65%", value="0.65", description="Aggressive"),
        ]

        # Mark current
        for opt in options:
            if abs(float(opt.value) - self.settings.confidence_threshold) < 0.05:
                opt.selected = True
                break

        selector = SelectList(
            self.dashboard.console,
            options,
            multi_select=False,
            title="Confidence Threshold",
        )

        result = selector.run()

        if result:
            self.settings.confidence_threshold = float(result[0].value)
            self._persist_setting("confidence_threshold", self.settings.confidence_threshold)
            self.dashboard.log_info(f"Threshold set to {self.settings.confidence_threshold:.0%}")
            await asyncio.sleep(0.5)

    async def _llm_config(self) -> None:
        """Show LLM configuration."""
        self.dashboard.console.clear()
        self.dashboard.console.print("\n[bold]LLM Configuration[/bold]")
        self.dashboard.console.print(f"Provider: {self.settings.llm_provider}")
        if self.settings.llm_provider == "ollama":
            self.dashboard.console.print(f"Model: {self.settings.ollama_model}")
            self.dashboard.console.print(f"Host: {self.settings.ollama_host}")
        else:
            self.dashboard.console.print(f"Model: {self.settings.claude_model}")

        available = await self.handler.llm.is_available()
        status = "[green]Available[/green]" if available else "[red]Unavailable[/red]"
        self.dashboard.console.print(f"Status: {status}")

        self.dashboard.console.print("\n[dim]Configure in .env file[/dim]")
        self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
        await async_read_key()

    async def _voice_settings(self) -> None:
        """Voice settings."""
        self.dashboard.console.clear()
        self.dashboard.console.print("\n[bold]Voice Settings[/bold]")

        mode = "Push-to-Talk" if self.settings.voice_push_to_talk else "Continuous"
        self.dashboard.console.print(f"Mode: {mode}")
        self.dashboard.console.print(f"Model: {self.settings.voice_model}")

        self.dashboard.console.print("\n[cyan][1][/cyan] Toggle mode")
        self.dashboard.console.print("[cyan][b][/cyan] Back\n")

        key = await async_read_key()

        if key == "1":
            self.settings.voice_push_to_talk = not self.settings.voice_push_to_talk
            self._persist_setting("voice_push_to_talk", self.settings.voice_push_to_talk)
            new_mode = "Push-to-Talk" if self.settings.voice_push_to_talk else "Continuous"
            self.dashboard.log_info(f"Voice mode set to {new_mode}")
            await asyncio.sleep(0.5)

    # ============ Voice mode ============

    async def _handle_voice_mode(self) -> None:
        """Handle voice mode."""
        config = VoiceConfig(
            mode=VoiceMode.PUSH_TO_TALK if self.settings.voice_push_to_talk else VoiceMode.CONTINUOUS,
            model=self.settings.voice_model,
        )

        voice_ui = VoiceModeUI(self.dashboard.console, config)
        result = await voice_ui.run()

        if result:
            # Handle voice command
            from src.ui.voice import VoiceCommand

            if result.command == VoiceCommand.APPROVE:
                await self._approve_next_suggestion()
            elif result.command == VoiceCommand.MENU:
                pass  # Return to menu
            elif result.command == VoiceCommand.CUSTOM and result.text:
                self.dashboard.console.print(f"\n[dim]Transcribed: {result.text}[/dim]")
                self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
                await async_read_key()

    # ============ Autonomous handlers ============

    async def _handle_autonomous_menu(self) -> None:
        """Handle autonomous mode submenu."""
        handlers = {
            "toggle_autonomous": self._toggle_autonomous,
            "view_status": self._view_autonomous_status,
            "view_logs": self._view_autonomous_logs,
            "configure": self._configure_autonomous,
        }

        while True:
            status = await self.autonomous_service.get_status()
            is_running = status.get("running", False)

            submenu = build_autonomous_submenu(
                self.dashboard.console, handlers, is_running
            )
            result = await submenu.run()

            if result is None:
                break
            elif result.action:
                await result.action()

    async def _toggle_autonomous(self) -> None:
        """Toggle autonomous mode."""
        status = await self.autonomous_service.get_status()

        if status.get("running"):
            await self.autonomous_service.stop()
            self.dashboard.log_info("Autonomous mode stopped")
        else:
            await self.autonomous_service.start()
            self.dashboard.log_info("Autonomous mode started")

        await asyncio.sleep(0.5)

    async def _view_autonomous_status(self) -> None:
        """View autonomous status."""
        self.dashboard.console.clear()
        status = await self.autonomous_service.get_status()

        self.dashboard.console.print("\n[bold]Autonomous Mode Status[/bold]")
        running_status = "[green]Running[/green]" if status["running"] else "[red]Stopped[/red]"
        self.dashboard.console.print(f"Status: {running_status}")
        self.dashboard.console.print(f"Suggest only: {'Yes' if status['suggest_only'] else 'No'}")
        self.dashboard.console.print(f"Within active hours: {'Yes' if status['within_active_hours'] else 'No'}")
        self.dashboard.console.print(f"Active hours: {status['active_hours']}")
        self.dashboard.console.print(f"Confidence threshold: {status['confidence_threshold']:.0%}")
        self.dashboard.console.print(f"Sends this hour: {status['sends_this_hour']}/{status['max_per_hour']}")
        self.dashboard.console.print(f"Pending suggestions: {status['pending_suggestions']}")

        self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
        await async_read_key()

    async def _view_autonomous_logs(self) -> None:
        """View autonomous logs."""
        self.dashboard.console.clear()
        logs = await self.db.get_autonomous_logs(limit=20)
        self.dashboard.print_autonomous_logs(logs)
        self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
        await async_read_key()

    async def _configure_autonomous(self) -> None:
        """Configure autonomous mode."""
        self.dashboard.console.clear()
        config = self.autonomous_service.config.to_dict()

        self.dashboard.console.print("\n[bold]Autonomous Configuration[/bold]")
        for key, value in config.items():
            self.dashboard.console.print(f"  {key}: {value}")

        self.dashboard.console.print("\n[dim]Edit via 'autonomous config <key> <value>'[/dim]")
        self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
        await async_read_key()

    # ============ Summary ============

    async def _handle_summary(self) -> None:
        """Generate a summary of unread chats needing attention."""
        from rich.panel import Panel
        from rich.markup import escape

        self.dashboard.console.clear()
        self.dashboard.console.print(
            Panel("[dim]Fetching unread chats...[/dim]", border_style="cyan", width=70)
        )

        try:
            dialogs = await self.handler.telegram.get_dialogs(limit=50)
        except Exception as e:
            self.dashboard.log_error(f"Failed to fetch dialogs: {e}")
            await async_read_key()
            return

        # Filter to unread chats in monitored folders
        monitored_folders = []
        if self.folder_manager:
            monitored_folders = await self.db.get_monitored_folders()

        unread_chats = []
        for d in dialogs:
            if d.get("unread_count", 0) == 0:
                continue
            if monitored_folders:
                is_mon = await self.folder_manager.is_dialog_monitored(d["id"])
                if not is_mon:
                    continue
            unread_chats.append(d)

        if not unread_chats:
            self.dashboard.console.clear()
            self.dashboard.console.print(
                Panel("[green]All caught up! No unread messages in monitored folders.[/green]",
                      title="Summary", border_style="green", width=70)
            )
            self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
            await async_read_key()
            return

        unread_chats.sort(key=lambda x: x.get("unread_count", 0), reverse=True)

        # Fetch recent messages from top unread chats
        self.dashboard.console.clear()
        total_unread = sum(c.get("unread_count", 0) for c in unread_chats)
        self.dashboard.console.print(
            Panel(f"[dim]Loading {len(unread_chats)} chats ({total_unread} unread messages)...[/dim]",
                  border_style="cyan", width=70)
        )

        chat_summaries = []
        for chat in unread_chats[:10]:
            try:
                limit = min(chat.get("unread_count", 5), 10)
                messages = await self.handler.telegram.get_messages(chat["id"], limit=limit)
                texts = [m["text"] for m in messages if m.get("text")][:10]
                if texts:
                    chat_summaries.append({
                        "name": chat["name"],
                        "unread": chat["unread_count"],
                        "messages": texts,
                    })
            except Exception:
                chat_summaries.append({
                    "name": chat["name"],
                    "unread": chat["unread_count"],
                    "messages": [],
                })

        # Generate LLM summary
        if self.handler.llm and chat_summaries:
            self.dashboard.console.clear()
            self.dashboard.console.print(
                Panel("[dim]Generating AI summary...[/dim]", border_style="cyan", width=70)
            )

            summary_prompt = "Summarize these unread Telegram chats concisely.\n\nFor EACH chat:\n- Who/what is it\n- Key topic or request\n- Does it need a reply? (YES/NO)\n\nFormat:\n**Chat Name** (N unread)\nSummary here. Reply needed: YES/NO\n\n"
            for cs in chat_summaries:
                summary_prompt += f"=== {cs['name']} ({cs['unread']} unread) ===\n"
                for msg in cs["messages"][:5]:
                    clean = msg.replace("\n", " ")[:200]
                    summary_prompt += f"  > {clean}\n"
                summary_prompt += "\n"

            try:
                summary = await self.handler.llm.generate(
                    prompt=summary_prompt,
                    system="You summarize Telegram messages. Be concise: 1-2 lines per chat. Flag urgent items. Do not include the raw messages — only your summary.",
                    temperature=0.3,
                    max_tokens=600,
                )

                self.dashboard.console.clear()
                self.dashboard.console.print(
                    Panel(
                        escape(summary.strip()),
                        title=f"[bold cyan]Unread Summary[/bold cyan] [dim]({len(chat_summaries)} chats, {total_unread} messages)[/dim]",
                        border_style="cyan",
                        width=70,
                        padding=(1, 2),
                    )
                )
            except Exception as e:
                self.dashboard.console.clear()
                self.dashboard.log_error(f"LLM summary failed: {e}")
                self._print_basic_summary(chat_summaries)
        else:
            self.dashboard.console.clear()
            self._print_basic_summary(chat_summaries)

        self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
        await async_read_key()

    def _print_basic_summary(self, chat_summaries: list[dict]) -> None:
        """Print basic summary without LLM."""
        from rich.table import Table
        from rich.markup import escape

        table = Table(title="Unread Chats", border_style="cyan")
        table.add_column("Chat", style="cyan", width=25)
        table.add_column("Unread", justify="right", width=8)
        table.add_column("Latest Message", width=40)

        for cs in chat_summaries:
            latest = cs["messages"][0][:40] if cs["messages"] else "[dim]no text[/dim]"
            table.add_row(
                escape(cs["name"]),
                str(cs["unread"]),
                escape(latest),
            )

        self.dashboard.console.print(table)

    # ============ Main menu ============

    async def _background_sync(self) -> None:
        """Background task that syncs recent messages periodically.

        Light sync: only 5 recent messages from 10 most active chats.
        Real-time detection handles new messages — this catches gaps.
        """
        sync_interval = 300  # 5 minutes
        while self._running:
            try:
                await asyncio.sleep(sync_interval)
                if not self._running:
                    break
                sync_id = await self.db.start_sync("background", None)
                try:
                    results = await self.handler.sync_all_chats(limit_per_chat=5, max_chats=10)
                    await self.db.complete_sync(
                        sync_id,
                        results.get("chats_synced", 0),
                        results.get("total_messages", 0),
                    )
                except Exception:
                    await self.db.complete_sync(sync_id, 0, 0, status="failed")
            except asyncio.CancelledError:
                break
            except Exception:
                pass

    async def run(self) -> None:
        """Run the main menu loop."""
        self._running = True

        # Start background sync
        sync_task = asyncio.create_task(self._background_sync())

        # Update cached suggestion count
        self._cached_suggestion_count = await self._async_get_suggestion_count()

        while self._running:
            # Check for pending suggestion notifications
            await self._check_notifications()

            # Build main menu items
            suggestion_count = await self._async_get_suggestion_count()

            items = [
                MenuItem(
                    label="Suggestions",
                    key="1",
                    icon="💬",
                    badge=suggestion_count,
                    action=self._handle_suggestions_menu,
                ),
                MenuItem(
                    label="Dashboard & Stats",
                    key="2",
                    icon="📊",
                    action=self._handle_dashboard_menu,
                ),
                MenuItem(
                    label="Contacts & Folders",
                    key="3",
                    icon="👥",
                    action=self._handle_contacts_menu,
                ),
                MenuItem(
                    label="Settings",
                    key="4",
                    icon="⚙️",
                    action=self._handle_settings_menu,
                ),
                MenuItem(
                    label="Voice Mode",
                    key="5",
                    icon="🎤",
                    action=self._handle_voice_mode,
                ),
                MenuItem(
                    label="Autonomous Mode",
                    key="6",
                    icon="🤖",
                    action=self._handle_autonomous_menu,
                ),
                MenuItem(
                    label="Summary",
                    key="7",
                    icon="📋",
                    action=self._handle_summary,
                ),
            ]

            db_size = self._get_db_size()

            config = MenuConfig(
                title="PigeonAI",
                subtitle=f"DB: {db_size}",
                badge_count=suggestion_count,
            )

            menu = Menu(self.dashboard.console, items, config)

            try:
                result = await menu.run()

                if result is None:
                    if await self._confirm_quit():
                        break
                    continue
                elif result.key == "?":
                    await self._show_help()
                elif result.action:
                    await result.action()

            except KeyboardInterrupt:
                if await self._confirm_quit():
                    break

        # Clean up background sync
        sync_task.cancel()
        try:
            await sync_task
        except asyncio.CancelledError:
            pass

    async def _confirm_quit(self) -> bool:
        """Confirm quit."""
        self.dashboard.console.print("\n[cyan]Exit PigeonAI? (y/n)[/cyan] ", end="")
        key = await async_read_key()
        self.dashboard.console.print()
        return key in ("y", "Y", KeyCode.ENTER)

    async def _show_help(self) -> None:
        """Show help screen."""
        from rich.panel import Panel

        help_text = """
[bold]Navigation[/bold]
  [cyan]Arrow keys[/cyan]  Navigate menu items
  [cyan]1-7[/cyan]         Direct selection
  [cyan]Enter[/cyan]       Select item
  [cyan]/[/cyan]           Search commands
  [cyan]?[/cyan]           This help
  [cyan]q[/cyan]           Quit / Go back

[bold]Suggestions[/bold]
  New suggestions popup automatically.
  [cyan][a][/cyan]pprove  [cyan][e][/cyan]dit  [cyan][r][/cyan]eject  [cyan][i][/cyan]gnore

[bold]Voice Mode[/bold]
  Hold [cyan]Space[/cyan] for push-to-talk
  [cyan]Tab[/cyan] to toggle continuous mode

[bold]Tips[/bold]
  - Use number keys for quick access
  - Badge shows pending items
  - Settings persist across sessions
"""
        self.dashboard.console.clear()
        self.dashboard.console.print(
            Panel(help_text, title="Help", border_style="blue", width=50)
        )
        self.dashboard.console.print("\n[dim]Press any key to continue...[/dim]")
        await async_read_key()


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
    """Run interactive menu system."""
    controller = MenuController(
        dashboard=dashboard,
        handler=handler,
        db=db,
        settings=settings,
        folder_manager=folder_manager,
        stats_service=stats_service,
        feedback_service=feedback_service,
        interaction_tracker=interaction_tracker,
        continuous_learner=continuous_learner,
        autonomous_service=autonomous_service,
    )

    await controller.run()


def _load_user_config(config_path: Path) -> dict:
    """Load persisted user config from JSON file."""
    import json
    if config_path.exists():
        try:
            return json.loads(config_path.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _save_user_config(config_path: Path, updates: dict) -> None:
    """Save user config updates to JSON file."""
    import json
    config = _load_user_config(config_path)
    config.update(updates)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(config, indent=2))


async def async_main(setup: bool = False, sync: bool = False, listen: bool = False) -> None:
    """Async main function."""
    settings = get_settings()
    dashboard = Dashboard()
    creds = CredentialManager()

    # Restore persisted user config
    user_config = _load_user_config(settings.data_dir / "user_config.json")
    if user_config.get("onboarding_completed"):
        settings.onboarding_completed = True
    if "auto_reply_enabled" in user_config:
        settings.auto_reply_enabled = user_config["auto_reply_enabled"]
    if "confidence_threshold" in user_config:
        settings.confidence_threshold = user_config["confidence_threshold"]
    if "voice_push_to_talk" in user_config:
        settings.voice_push_to_talk = user_config["voice_push_to_talk"]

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

        # Run onboarding wizard for first-time users
        if setup or not settings.onboarding_completed:
            async def _get_folders():
                return await folder_manager.get_all_folders()

            async def _get_contacts():
                return await db.get_contacts_with_stats()

            async def _authenticate(api_id_val, api_hash_val):
                return True  # Already authenticated at this point

            wizard = OnboardingWizard(
                console=dashboard.console,
                get_folders=_get_folders,
                get_contacts=_get_contacts,
                authenticate_telegram=_authenticate,
            )
            result = await wizard.run()

            if result.completed or result.skipped:
                settings.onboarding_completed = True
                # Persist to config
                config_path = settings.data_dir / "user_config.json"
                _save_user_config(config_path, {"onboarding_completed": True})

                if result.completed:
                    # Apply wizard selections
                    for folder_id in result.monitored_folders:
                        await folder_manager.set_folder_monitored(folder_id, True)
                    for contact_id in result.vip_contacts:
                        await db.update_contact_settings(
                            str(contact_id), importance_score=1.0, category="vip",
                        )
                    settings.auto_reply_enabled = result.auto_reply_enabled
                    settings.confidence_threshold = result.confidence_threshold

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

        # Register real-time message handlers (non-blocking)
        telegram.register_message_handlers(
            handler.handle_incoming_message,
            outgoing_callback=handler.handle_outgoing_message,
        )

        # Handle CLI flags for non-interactive modes
        if sync:
            dashboard.log_info("Syncing messages...")
            results = await handler.sync_all_chats(limit_per_chat=100, max_chats=50)
            dashboard.log_info(
                f"Synced {results['total_messages']} messages "
                f"from {results['chats_synced']} chats"
            )
            return

        if listen:
            dashboard.log_info("Starting message listener... (Ctrl+C to stop)")
            await handler.start_listening()
            return

        # Run interactive menu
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
@click.option("--classic", is_flag=True, help="Use classic command-line interface")
def main(setup: bool, sync: bool, listen: bool, classic: bool) -> None:
    """PigeonAI - Personal message manager with local LLM."""
    try:
        asyncio.run(async_main(setup=setup, sync=sync, listen=listen))
    except KeyboardInterrupt:
        print("\nGoodbye!")
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
