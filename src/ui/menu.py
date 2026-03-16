"""Interactive menu system for PigeonAI."""

import asyncio
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Callable, Optional

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from src.ui.components import BoxDrawer, KeyCode, MenuItem, read_key


async def async_read_key() -> str | KeyCode:
    """Non-blocking read_key that doesn't freeze the asyncio event loop."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, read_key)


@dataclass
class MenuConfig:
    """Menu configuration."""

    title: str = "PigeonAI"
    subtitle: str = ""
    badge_count: int = 0
    width: int = 45
    show_help_hint: bool = True
    show_search_hint: bool = True


class Menu:
    """Interactive menu with numbered keys and arrow navigation."""

    def __init__(
        self,
        console: Console,
        items: list[MenuItem],
        config: Optional[MenuConfig] = None,
    ):
        """Initialize menu.

        Args:
            console: Rich console
            items: Menu items
            config: Menu configuration
        """
        self.console = console
        self.items = items
        self.config = config or MenuConfig()
        self.selected_index = 0
        self._running = False

    def render(self) -> None:
        """Render the menu."""
        lines = []

        for i, item in enumerate(self.items):
            # Selection indicator
            prefix = " → " if i == self.selected_index else "   "

            # Build line
            key_display = f"[{item.key}]"
            icon = f"{item.icon} " if item.icon else ""
            label = item.label

            # Badge
            badge = ""
            if item.badge > 0:
                badge = f" [yellow]({item.badge} pending)[/yellow]"

            # Dim if disabled
            if not item.enabled:
                line = f"{prefix}[dim]{key_display} {icon}{label}{badge}[/dim]"
            else:
                line = f"{prefix}[cyan]{key_display}[/cyan] {icon}{label}{badge}"

            lines.append(line)

        # Add empty line and hints
        lines.append("")
        hints = []
        if self.config.show_help_hint:
            hints.append("[cyan][?][/cyan] Help")
        if self.config.show_search_hint:
            hints.append("[cyan]\\[/][/cyan] Search")
        hints.append("[cyan][q][/cyan] Quit")

        lines.append("  " + "   ".join(hints))

        # Build title with badge
        title = f"  {self.config.title}"
        title_right = ""
        if self.config.badge_count > 0:
            title_right = f"[yellow][{self.config.badge_count} new][/yellow]"

        BoxDrawer.draw_box(
            self.console,
            lines,
            width=self.config.width,
            title=title,
            title_right=title_right,
            border_style="blue",
        )

        # Subtitle/hint below menu
        if self.config.subtitle:
            self.console.print(f"\n  [dim]{self.config.subtitle}[/dim]")

        self.console.print("\n  [dim]Navigation: Arrow keys or press 1-6[/dim]")

    def handle_key(self, key: str | KeyCode) -> Optional[MenuItem]:
        """Handle a keypress.

        Args:
            key: Key pressed

        Returns:
            Selected MenuItem if action should be taken, None otherwise
        """
        if key == KeyCode.UP:
            self.selected_index = (self.selected_index - 1) % len(self.items)
        elif key == KeyCode.DOWN:
            self.selected_index = (self.selected_index + 1) % len(self.items)
        elif key == KeyCode.ENTER:
            item = self.items[self.selected_index]
            if item.enabled:
                return item
        elif isinstance(key, str):
            # Check for number/letter shortcuts
            for i, item in enumerate(self.items):
                if key == item.key and item.enabled:
                    self.selected_index = i
                    return item
        return None

    async def run(self) -> Optional[MenuItem]:
        """Run the menu loop.

        Returns:
            Selected menu item or None if quit
        """
        self._running = True

        while self._running:
            self.console.clear()
            self.render()

            key = await async_read_key()

            if key in ("q", "Q", KeyCode.ESCAPE):
                self._running = False
                return None
            elif key == "?":
                # Show help (handled by caller)
                return MenuItem(label="Help", key="?", action=None)
            elif key == "/":
                # Search (handled by caller)
                return MenuItem(label="Search", key="/", action=None)
            else:
                result = self.handle_key(key)
                if result:
                    return result

        return None

    def stop(self) -> None:
        """Stop the menu loop."""
        self._running = False


class SubMenu(Menu):
    """Submenu with back option."""

    def __init__(
        self,
        console: Console,
        items: list[MenuItem],
        title: str,
        parent_title: str = "Main Menu",
    ):
        """Initialize submenu.

        Args:
            console: Rich console
            items: Menu items
            title: Submenu title
            parent_title: Parent menu title for back button
        """
        # Add back button
        back_item = MenuItem(label="Back", key="b", icon="←", action=None)
        all_items = items + [back_item]

        config = MenuConfig(
            title=title,
            subtitle=f"← [b] Back to {parent_title}",
            show_search_hint=False,
        )

        super().__init__(console, all_items, config)
        self.back_key = "b"

    async def run(self) -> Optional[MenuItem]:
        """Run submenu.

        Returns:
            Selected item, or None for back/quit
        """
        while True:
            self.console.clear()
            self.render()

            key = await async_read_key()

            if key in ("q", "Q", KeyCode.ESCAPE, "b", "B"):
                return None
            else:
                result = self.handle_key(key)
                if result:
                    if result.key == "b":
                        return None
                    return result


class SearchMenu:
    """Command search interface."""

    def __init__(self, console: Console, commands: list[tuple[str, str, Callable]]):
        """Initialize search menu.

        Args:
            console: Rich console
            commands: List of (name, description, action) tuples
        """
        self.console = console
        self.commands = commands
        self.query = ""
        self.selected_index = 0
        self.filtered: list[tuple[str, str, Callable]] = []

    def filter_commands(self) -> None:
        """Filter commands based on query."""
        if not self.query:
            self.filtered = self.commands[:10]
        else:
            query_lower = self.query.lower()
            self.filtered = [
                cmd
                for cmd in self.commands
                if query_lower in cmd[0].lower() or query_lower in cmd[1].lower()
            ][:10]

        # Reset selection if out of bounds
        if self.selected_index >= len(self.filtered):
            self.selected_index = max(0, len(self.filtered) - 1)

    def render(self) -> None:
        """Render search interface."""
        lines = [
            f"  [cyan]Search:[/cyan] {self.query}_",
            "",
        ]

        if not self.filtered:
            lines.append("  [dim]No matching commands[/dim]")
        else:
            for i, (name, desc, _) in enumerate(self.filtered):
                prefix = " → " if i == self.selected_index else "   "
                lines.append(f"{prefix}[cyan]{name}[/cyan] - [dim]{desc}[/dim]")

        lines.append("")
        lines.append("  [dim]Enter: select | Esc: cancel[/dim]")

        BoxDrawer.draw_box(
            self.console,
            lines,
            width=55,
            title="Command Search",
            border_style="cyan",
        )

    async def run(self) -> Optional[Callable]:
        """Run search interface.

        Returns:
            Selected command action or None
        """
        self.filter_commands()

        while True:
            self.console.clear()
            self.render()

            key = await async_read_key()

            if key == KeyCode.ESCAPE:
                return None
            elif key == KeyCode.ENTER:
                if self.filtered:
                    return self.filtered[self.selected_index][2]
                return None
            elif key == KeyCode.UP:
                self.selected_index = (self.selected_index - 1) % max(1, len(self.filtered))
            elif key == KeyCode.DOWN:
                self.selected_index = (self.selected_index + 1) % max(1, len(self.filtered))
            elif key == KeyCode.BACKSPACE:
                self.query = self.query[:-1]
                self.filter_commands()
            elif isinstance(key, str) and key.isprintable():
                self.query += key
                self.filter_commands()


class MainMenu:
    """Main application menu with all features."""

    def __init__(
        self,
        console: Console,
        get_suggestion_count: Callable[[], int],
        handlers: dict[str, Callable],
    ):
        """Initialize main menu.

        Args:
            console: Rich console
            get_suggestion_count: Callable to get pending suggestion count
            handlers: Dict of handler functions
        """
        self.console = console
        self.get_suggestion_count = get_suggestion_count
        self.handlers = handlers
        self._build_menu_items()

    def _build_menu_items(self) -> None:
        """Build the main menu items."""
        suggestion_count = self.get_suggestion_count()

        self.items = [
            MenuItem(
                label="Suggestions",
                key="1",
                icon="💬",
                badge=suggestion_count,
                action=self.handlers.get("suggestions"),
            ),
            MenuItem(
                label="Dashboard & Stats",
                key="2",
                icon="📊",
                action=self.handlers.get("dashboard"),
            ),
            MenuItem(
                label="Contacts & Folders",
                key="3",
                icon="👥",
                action=self.handlers.get("contacts"),
            ),
            MenuItem(
                label="Settings",
                key="4",
                icon="⚙️",
                action=self.handlers.get("settings"),
            ),
            MenuItem(
                label="Voice Mode",
                key="5",
                icon="🎤",
                action=self.handlers.get("voice"),
            ),
            MenuItem(
                label="Autonomous Mode",
                key="6",
                icon="🤖",
                action=self.handlers.get("autonomous"),
            ),
        ]

    def refresh_badges(self) -> None:
        """Refresh badge counts."""
        self._build_menu_items()

    async def run(self) -> None:
        """Run the main menu loop."""
        while True:
            self.refresh_badges()

            config = MenuConfig(
                title="PigeonAI",
                badge_count=self.get_suggestion_count(),
            )

            menu = Menu(self.console, self.items, config)
            result = await menu.run()

            if result is None:
                # Quit
                if self._confirm_quit():
                    break
            elif result.key == "?":
                await self._show_help()
            elif result.key == "/":
                await self._show_search()
            elif result.action:
                await result.action()

    def _confirm_quit(self) -> bool:
        """Confirm quit."""
        self.console.print("\n[cyan]Exit PigeonAI? (y/n)[/cyan] ", end="")
        key = read_key()
        return key in ("y", "Y", KeyCode.ENTER)

    async def _show_help(self) -> None:
        """Show help screen."""
        help_text = """
[bold]Navigation[/bold]
  [cyan]↑/↓[/cyan]     Arrow keys to navigate
  [cyan]1-6[/cyan]     Number keys for direct selection
  [cyan]Enter[/cyan]   Select highlighted item
  [cyan]/[/cyan]       Search commands
  [cyan]?[/cyan]       Show this help
  [cyan]q[/cyan]       Quit / Go back

[bold]Quick Actions[/bold]
  From any screen, you can use number keys
  to jump directly to menu items.

[bold]Suggestions[/bold]
  When new suggestions arrive, they'll popup
  automatically. Use [a]pprove, [e]dit,
  [r]eject, or [i]gnore.

[bold]Voice Mode[/bold]
  Hold Space for push-to-talk, or toggle
  continuous mode with Tab.
"""
        self.console.clear()
        self.console.print(
            Panel(help_text, title="Help", border_style="blue", width=50)
        )
        self.console.print("\n[dim]Press any key to continue...[/dim]")
        read_key()

    async def _show_search(self) -> None:
        """Show command search."""
        commands = [
            ("suggestions", "View pending suggestions", self.handlers.get("suggestions")),
            ("approve", "Approve a suggestion", self.handlers.get("approve")),
            ("reject", "Reject a suggestion", self.handlers.get("reject")),
            ("status", "Show status", self.handlers.get("status")),
            ("stats", "Show statistics", self.handlers.get("stats")),
            ("contacts", "Manage contacts", self.handlers.get("contacts")),
            ("folders", "Manage folders", self.handlers.get("folders")),
            ("mute", "Mute a contact", self.handlers.get("mute")),
            ("vip", "Mark contact as VIP", self.handlers.get("vip")),
            ("sync", "Sync messages", self.handlers.get("sync")),
            ("listen", "Start listener", self.handlers.get("listen")),
            ("autonomous start", "Start autonomous mode", self.handlers.get("autonomous_start")),
            ("autonomous stop", "Stop autonomous mode", self.handlers.get("autonomous_stop")),
            ("config", "Show configuration", self.handlers.get("config")),
            ("auto on", "Enable auto-reply", self.handlers.get("auto_on")),
            ("auto off", "Disable auto-reply", self.handlers.get("auto_off")),
        ]

        search = SearchMenu(self.console, commands)
        action = await search.run()

        if action:
            await action()


# Submenu builders


def build_suggestions_submenu(
    console: Console,
    handlers: dict[str, Callable],
) -> SubMenu:
    """Build suggestions submenu."""
    items = [
        MenuItem(label="View all pending", key="1", action=handlers.get("view_pending")),
        MenuItem(label="Approve next", key="2", action=handlers.get("approve_next")),
        MenuItem(label="Bulk actions", key="3", action=handlers.get("bulk_actions")),
    ]
    return SubMenu(console, items, "Suggestions")


def build_dashboard_submenu(
    console: Console,
    handlers: dict[str, Callable],
) -> SubMenu:
    """Build dashboard submenu."""
    items = [
        MenuItem(label="Status overview", key="1", action=handlers.get("status")),
        MenuItem(label="Message stats", key="2", action=handlers.get("stats")),
        MenuItem(label="Style profile", key="3", action=handlers.get("style")),
        MenuItem(label="Sync history", key="4", action=handlers.get("sync_history")),
    ]
    return SubMenu(console, items, "Dashboard & Stats")


def build_contacts_submenu(
    console: Console,
    handlers: dict[str, Callable],
) -> SubMenu:
    """Build contacts submenu."""
    items = [
        MenuItem(label="List contacts", key="1", action=handlers.get("list_contacts")),
        MenuItem(label="Manage VIPs", key="2", action=handlers.get("manage_vips")),
        MenuItem(label="Mute/unmute", key="3", action=handlers.get("mute_unmute")),
        MenuItem(label="Folder settings", key="4", action=handlers.get("folder_settings")),
    ]
    return SubMenu(console, items, "Contacts & Folders")


def build_settings_submenu(
    console: Console,
    handlers: dict[str, Callable],
    current_settings: dict,
) -> SubMenu:
    """Build settings submenu."""
    auto_status = "ON" if current_settings.get("auto_reply") else "OFF"

    items = [
        MenuItem(
            label=f"Auto-reply ({auto_status})",
            key="1",
            action=handlers.get("toggle_auto"),
        ),
        MenuItem(
            label=f"Confidence threshold ({current_settings.get('threshold', 0.85):.0%})",
            key="2",
            action=handlers.get("set_threshold"),
        ),
        MenuItem(label="LLM configuration", key="3", action=handlers.get("llm_config")),
        MenuItem(label="Voice settings", key="4", action=handlers.get("voice_settings")),
    ]
    return SubMenu(console, items, "Settings")


def build_autonomous_submenu(
    console: Console,
    handlers: dict[str, Callable],
    is_running: bool,
) -> SubMenu:
    """Build autonomous mode submenu."""
    status_label = "Stop" if is_running else "Start"
    status_icon = "⏹" if is_running else "▶"

    items = [
        MenuItem(
            label=status_label,
            key="1",
            icon=status_icon,
            action=handlers.get("toggle_autonomous"),
        ),
        MenuItem(label="View status", key="2", action=handlers.get("view_status")),
        MenuItem(label="View logs", key="3", action=handlers.get("view_logs")),
        MenuItem(label="Configure", key="4", action=handlers.get("configure")),
    ]
    return SubMenu(console, items, "Autonomous Mode")
