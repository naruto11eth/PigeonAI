"""Onboarding wizard for first-time PigeonAI setup."""

from dataclasses import dataclass
from typing import Callable, Optional

from rich.console import Console
from rich.panel import Panel

from src.ui.components import (
    BoxDrawer,
    ConfirmDialog,
    KeyCode,
    ProgressBar,
    SelectList,
    SelectOption,
    read_key,
)


@dataclass
class OnboardingResult:
    """Result of the onboarding wizard."""

    completed: bool = False
    skipped: bool = False
    # Credentials (step 1)
    api_id: Optional[int] = None
    api_hash: Optional[str] = None
    # Folders (step 2)
    monitored_folders: list[int] = None
    # VIP contacts (step 3)
    vip_contacts: list[int] = None
    # Preferences (step 4)
    auto_reply_enabled: bool = True
    confidence_threshold: float = 0.85
    draft_mode: bool = True  # Draft vs auto-send

    def __post_init__(self):
        if self.monitored_folders is None:
            self.monitored_folders = []
        if self.vip_contacts is None:
            self.vip_contacts = []


class OnboardingWizard:
    """Step-by-step onboarding wizard."""

    TOTAL_STEPS = 4

    def __init__(
        self,
        console: Console,
        get_folders: Callable,  # async () -> list[dict]
        get_contacts: Callable,  # async () -> list[dict]
        authenticate_telegram: Callable,  # async (api_id, api_hash) -> bool
    ):
        """Initialize wizard.

        Args:
            console: Rich console
            get_folders: Async function to get Telegram folders
            get_contacts: Async function to get contacts
            authenticate_telegram: Async function to authenticate
        """
        self.console = console
        self.get_folders = get_folders
        self.get_contacts = get_contacts
        self.authenticate_telegram = authenticate_telegram
        self.result = OnboardingResult()

    def _render_header(self, step: int, title: str) -> None:
        """Render step header with progress bar."""
        progress = ProgressBar.render(step, self.TOTAL_STEPS)

        lines = [
            f"  [bold]{title}[/bold]",
            f"  [dim]{progress}[/dim]",
            "",
        ]

        self.console.print()
        for line in lines:
            self.console.print(line)

    def _show_welcome(self) -> bool:
        """Show welcome screen.

        Returns:
            True to start setup, False to skip
        """
        self.console.clear()

        lines = [
            "",
            "  [bold]Welcome to PigeonAI![/bold]",
            "",
            "  Your personal AI assistant for Telegram.",
            "  Let's get you set up in just a few steps.",
            "",
            "  [cyan][Enter][/cyan] Start Setup    [cyan][s][/cyan] Skip",
            "",
        ]

        BoxDrawer.draw_box(
            self.console,
            lines,
            width=45,
            title="",
            border_style="blue",
        )

        while True:
            key = read_key()
            if key == KeyCode.ENTER:
                return True
            elif key in ("s", "S", KeyCode.ESCAPE):
                return False

    async def _step_credentials(self) -> bool:
        """Step 1: Telegram credentials.

        Returns:
            True if completed, False if skipped
        """
        self.console.clear()
        self._render_header(1, "Telegram Credentials")

        self.console.print("  [bold]Get your API credentials:[/bold]")
        self.console.print("  1. Go to [link=https://my.telegram.org/apps]my.telegram.org/apps[/link]")
        self.console.print("  2. Log in with your phone number")
        self.console.print("  3. Create a new application")
        self.console.print("  4. Copy the [cyan]api_id[/cyan] and [cyan]api_hash[/cyan]")
        self.console.print()

        # Get API ID
        self.console.print("[cyan]Enter your API ID:[/cyan] ", end="")
        api_id_str = ""
        while True:
            key = read_key()
            if key == KeyCode.ENTER:
                self.console.print()
                break
            elif key == KeyCode.ESCAPE:
                return False
            elif key == KeyCode.BACKSPACE:
                api_id_str = api_id_str[:-1]
                self.console.print(f"\r[cyan]Enter your API ID:[/cyan] {api_id_str} ", end="")
            elif isinstance(key, str) and key.isdigit():
                api_id_str += key
                self.console.print(f"\r[cyan]Enter your API ID:[/cyan] {api_id_str}", end="")

        if not api_id_str:
            return False

        try:
            self.result.api_id = int(api_id_str)
        except ValueError:
            self.console.print("[red]Invalid API ID[/red]")
            return False

        # Get API Hash
        self.console.print("[cyan]Enter your API Hash:[/cyan] ", end="")
        api_hash = ""
        while True:
            key = read_key()
            if key == KeyCode.ENTER:
                self.console.print()
                break
            elif key == KeyCode.ESCAPE:
                return False
            elif key == KeyCode.BACKSPACE:
                api_hash = api_hash[:-1]
                self.console.print(f"\r[cyan]Enter your API Hash:[/cyan] {api_hash} ", end="")
            elif isinstance(key, str) and key.isprintable():
                api_hash += key
                self.console.print(f"\r[cyan]Enter your API Hash:[/cyan] {api_hash}", end="")

        if len(api_hash) < 10:
            self.console.print("[red]Invalid API Hash[/red]")
            return False

        self.result.api_hash = api_hash

        # Authenticate
        self.console.print("\n[dim]Authenticating...[/dim]")
        try:
            success = await self.authenticate_telegram(self.result.api_id, self.result.api_hash)
            if success:
                self.console.print("[green]Successfully authenticated![/green]")
                self.console.print("\n[dim]Press any key to continue...[/dim]")
                read_key()
                return True
            else:
                self.console.print("[red]Authentication failed[/red]")
                return False
        except Exception as e:
            self.console.print(f"[red]Error: {e}[/red]")
            return False

    async def _step_folders(self) -> bool:
        """Step 2: Select folders to monitor.

        Returns:
            True if completed, False if skipped
        """
        self.console.clear()
        self._render_header(2, "Select Folders")

        self.console.print("  [dim]Loading folders...[/dim]")

        try:
            folders = await self.get_folders()
        except Exception as e:
            self.console.print(f"  [yellow]Couldn't load folders: {e}[/yellow]")
            folders = []

        if not folders:
            self.console.print("  [dim]No folders found. You can set this up later.[/dim]")
            self.console.print("\n  [dim]Press any key to continue...[/dim]")
            read_key()
            return True

        # Convert to SelectOptions
        options = []
        for folder in folders:
            chat_count = folder.get("chat_count", 0)
            options.append(
                SelectOption(
                    label=folder.get("title", "Unknown"),
                    value=str(folder.get("folder_id")),
                    description=f"{chat_count} chats",
                    selected=False,
                )
            )

        # Show tip
        self.console.print("\n  [dim]Tip: Start with personal chats only[/dim]")
        self.console.print()

        selector = SelectList(
            self.console,
            options,
            multi_select=True,
            title="Which folders should I monitor?",
        )

        result = selector.run()

        if result is None:
            return False

        self.result.monitored_folders = [int(opt.value) for opt in result]
        return True

    async def _step_vips(self) -> bool:
        """Step 3: Select VIP contacts.

        Returns:
            True if completed, False if skipped
        """
        self.console.clear()
        self._render_header(3, "VIP Contacts")

        self.console.print("  [dim]Loading contacts...[/dim]")

        try:
            contacts = await self.get_contacts()
        except Exception as e:
            self.console.print(f"  [yellow]Couldn't load contacts: {e}[/yellow]")
            contacts = []

        if not contacts:
            self.console.print("  [dim]No contacts found. You can set this up later.[/dim]")
            self.console.print("\n  [dim]Press any key to continue...[/dim]")
            read_key()
            return True

        # Sort by message count (most active first)
        contacts.sort(key=lambda c: c.get("message_count", 0), reverse=True)

        # Convert to SelectOptions (top 20)
        options = []
        for contact in contacts[:20]:
            msg_count = contact.get("message_count", 0)
            options.append(
                SelectOption(
                    label=contact.get("name", "Unknown"),
                    value=str(contact.get("telegram_id")),
                    description=f"{msg_count} messages" if msg_count else "",
                    selected=False,
                )
            )

        self.console.print("\n  [dim]VIPs get priority handling and notifications[/dim]")
        self.console.print()

        selector = SelectList(
            self.console,
            options,
            multi_select=True,
            title="Who matters most?",
        )

        result = selector.run()

        if result is None:
            return False

        self.result.vip_contacts = [int(opt.value) for opt in result]
        return True

    async def _step_preferences(self) -> bool:
        """Step 4: Reply preferences.

        Returns:
            True if completed, False if skipped
        """
        self.console.clear()
        self._render_header(4, "Reply Preferences")

        # Mode selection
        self.console.print("\n  [bold]How should I handle suggestions?[/bold]\n")

        mode_options = [
            SelectOption(
                label="Draft Mode (Recommended)",
                value="draft",
                description="Review before sending",
                selected=True,
            ),
            SelectOption(
                label="Auto Mode",
                value="auto",
                description="Send high-confidence replies automatically",
                selected=False,
            ),
        ]

        selector = SelectList(
            self.console,
            mode_options,
            multi_select=False,
            title="Reply Mode",
        )

        result = selector.run()

        if result is None:
            return False

        self.result.draft_mode = result[0].value == "draft"
        self.result.auto_reply_enabled = not self.result.draft_mode

        # Confidence threshold
        if not self.result.draft_mode:
            self.console.clear()
            self._render_header(4, "Reply Preferences")

            self.console.print("\n  [bold]Confidence threshold for auto-send:[/bold]\n")

            threshold_options = [
                SelectOption(label="95%", value="0.95", description="Very conservative"),
                SelectOption(
                    label="85%",
                    value="0.85",
                    description="Recommended",
                    selected=True,
                ),
                SelectOption(label="75%", value="0.75", description="More aggressive"),
            ]

            selector = SelectList(
                self.console,
                threshold_options,
                multi_select=False,
                title="Minimum confidence to auto-send",
            )

            result = selector.run()

            if result is None:
                return False

            self.result.confidence_threshold = float(result[0].value)

        return True

    def _show_complete(self) -> None:
        """Show completion screen."""
        self.console.clear()

        lines = [
            "",
            "  [bold green]Setup Complete![/bold green]",
            "",
            "  [bold]Your configuration:[/bold]",
            "",
        ]

        # Show what was configured
        if self.result.monitored_folders:
            lines.append(
                f"  [cyan]Folders:[/cyan] {len(self.result.monitored_folders)} selected"
            )
        else:
            lines.append("  [cyan]Folders:[/cyan] None (configure in Settings)")

        if self.result.vip_contacts:
            lines.append(f"  [cyan]VIPs:[/cyan] {len(self.result.vip_contacts)} contacts")
        else:
            lines.append("  [cyan]VIPs:[/cyan] None (configure in Contacts)")

        mode = "Draft" if self.result.draft_mode else "Auto"
        lines.append(f"  [cyan]Mode:[/cyan] {mode}")

        if not self.result.draft_mode:
            lines.append(
                f"  [cyan]Threshold:[/cyan] {self.result.confidence_threshold:.0%}"
            )

        lines.extend(
            [
                "",
                "  [dim]You can change these settings anytime.[/dim]",
                "",
                "  [cyan][Enter][/cyan] Continue to Main Menu",
                "",
            ]
        )

        BoxDrawer.draw_box(
            self.console,
            lines,
            width=50,
            title="",
            border_style="green",
        )

        read_key()

    async def run(self) -> OnboardingResult:
        """Run the onboarding wizard.

        Returns:
            OnboardingResult with user's choices
        """
        # Welcome screen
        if not self._show_welcome():
            self.result.skipped = True
            return self.result

        # Step 1: Credentials
        step1_done = await self._step_credentials()
        if not step1_done:
            # Can't continue without credentials
            self.console.print("\n[yellow]Setup incomplete. Run 'pigeonai --setup' to try again.[/yellow]")
            read_key()
            return self.result

        # Step 2: Folders (skippable)
        await self._step_folders()

        # Step 3: VIPs (skippable)
        await self._step_vips()

        # Step 4: Preferences (skippable)
        await self._step_preferences()

        # Complete
        self.result.completed = True
        self._show_complete()

        return self.result


class QuickSetupWizard:
    """Simplified wizard for returning users who need to reconfigure."""

    def __init__(self, console: Console):
        """Initialize quick setup.

        Args:
            console: Rich console
        """
        self.console = console

    async def run_folder_setup(self, folders: list[dict]) -> list[int]:
        """Run folder selection wizard.

        Args:
            folders: Available folders

        Returns:
            List of selected folder IDs
        """
        if not folders:
            return []

        options = []
        for folder in folders:
            chat_count = folder.get("chat_count", 0)
            options.append(
                SelectOption(
                    label=folder.get("title", "Unknown"),
                    value=str(folder.get("folder_id")),
                    description=f"{chat_count} chats",
                    selected=folder.get("is_monitored", False),
                )
            )

        selector = SelectList(
            self.console,
            options,
            multi_select=True,
            title="Select folders to monitor",
        )

        result = selector.run()

        if result is None:
            return []

        return [int(opt.value) for opt in result]

    async def run_vip_setup(self, contacts: list[dict]) -> list[int]:
        """Run VIP selection wizard.

        Args:
            contacts: Available contacts

        Returns:
            List of selected contact IDs
        """
        if not contacts:
            return []

        # Sort by message count
        contacts.sort(key=lambda c: c.get("message_count", 0), reverse=True)

        options = []
        for contact in contacts[:30]:
            options.append(
                SelectOption(
                    label=contact.get("name", "Unknown"),
                    value=str(contact.get("telegram_id")),
                    description="",
                    selected=contact.get("category") == "vip",
                )
            )

        selector = SelectList(
            self.console,
            options,
            multi_select=True,
            title="Select VIP contacts",
        )

        result = selector.run()

        if result is None:
            return []

        return [int(opt.value) for opt in result]

    async def run_threshold_setup(self, current: float) -> float:
        """Run threshold selection.

        Args:
            current: Current threshold

        Returns:
            New threshold value
        """
        options = [
            SelectOption(
                label="95%",
                value="0.95",
                description="Very conservative",
                selected=current >= 0.95,
            ),
            SelectOption(
                label="85%",
                value="0.85",
                description="Recommended",
                selected=0.80 <= current < 0.95,
            ),
            SelectOption(
                label="75%",
                value="0.75",
                description="More aggressive",
                selected=current < 0.80,
            ),
        ]

        selector = SelectList(
            self.console,
            options,
            multi_select=False,
            title="Confidence threshold",
        )

        result = selector.run()

        if result is None or not result:
            return current

        return float(result[0].value)
