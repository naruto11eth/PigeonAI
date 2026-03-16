"""Reusable UI components for PigeonAI CLI."""

import sys
import termios
import tty
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional

from rich.console import Console
from rich.panel import Panel
from rich.text import Text


class KeyCode(Enum):
    """Special key codes."""

    UP = "up"
    DOWN = "down"
    LEFT = "left"
    RIGHT = "right"
    ENTER = "enter"
    ESCAPE = "escape"
    BACKSPACE = "backspace"
    TAB = "tab"
    SPACE = "space"


def read_key() -> str | KeyCode:
    """Read a single keypress from stdin.

    Returns:
        Character or KeyCode for special keys.
    """
    fd = sys.stdin.fileno()
    try:
        old_settings = termios.tcgetattr(fd)
    except termios.error:
        # Fallback for non-TTY environments (pipes, some IDE terminals)
        ch = sys.stdin.read(1)
        if not ch:
            raise KeyboardInterrupt
        if ch == "\r" or ch == "\n":
            return KeyCode.ENTER
        return ch
    try:
        tty.setraw(fd)
        ch = sys.stdin.read(1)

        # Handle escape sequences (arrow keys, etc.)
        if ch == "\x1b":
            ch2 = sys.stdin.read(1)
            if ch2 == "[":
                ch3 = sys.stdin.read(1)
                if ch3 == "A":
                    return KeyCode.UP
                elif ch3 == "B":
                    return KeyCode.DOWN
                elif ch3 == "C":
                    return KeyCode.RIGHT
                elif ch3 == "D":
                    return KeyCode.LEFT
            return KeyCode.ESCAPE

        # Handle special characters
        if ch == "\r" or ch == "\n":
            return KeyCode.ENTER
        elif ch == "\x7f":
            return KeyCode.BACKSPACE
        elif ch == "\t":
            return KeyCode.TAB
        elif ch == " ":
            return KeyCode.SPACE
        elif ch == "\x03":  # Ctrl+C
            raise KeyboardInterrupt

        return ch
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)


@dataclass
class MenuItem:
    """A menu item with label and optional submenu or action."""

    label: str
    key: str  # Shortcut key (e.g., "1", "q")
    icon: str = ""
    badge: int = 0  # Badge count (e.g., pending suggestions)
    action: Optional[Callable] = None  # Async callable or None for submenu
    submenu: Optional[list["MenuItem"]] = None
    enabled: bool = True


@dataclass
class MenuState:
    """Current state of menu navigation."""

    selected_index: int = 0
    items: list[MenuItem] = field(default_factory=list)
    title: str = ""
    subtitle: str = ""


class BoxDrawer:
    """Draw boxes and borders using Unicode characters."""

    # Box drawing characters (rounded style)
    TOP_LEFT = "╭"
    TOP_RIGHT = "╮"
    BOTTOM_LEFT = "╰"
    BOTTOM_RIGHT = "╯"
    HORIZONTAL = "─"
    VERTICAL = "│"
    T_RIGHT = "├"
    T_LEFT = "┤"

    @classmethod
    def draw_box(
        cls,
        console: Console,
        content: list[str],
        width: int = 45,
        title: str = "",
        title_right: str = "",
        border_style: str = "blue",
    ) -> None:
        """Draw a box with content.

        Args:
            console: Rich console
            content: Lines of content
            width: Box width (including borders)
            title: Title on top left
            title_right: Title on top right (e.g., badge count)
            border_style: Color for border
        """
        inner_width = width - 2

        # Top border with title
        top_line = cls.TOP_LEFT
        if title:
            plain_title = Text.from_markup(title).plain
            top_line += f" {title} "
            remaining = inner_width - len(plain_title) - 2
        else:
            remaining = inner_width

        if title_right:
            plain_right = Text.from_markup(title_right).plain
            top_line += cls.HORIZONTAL * max(0, remaining - len(plain_right) - 2)
            top_line += f" {title_right} "
        else:
            top_line += cls.HORIZONTAL * remaining
        top_line += cls.TOP_RIGHT

        console.print(f"[{border_style}]{top_line}[/{border_style}]")

        # Content lines
        for line in content:
            # Strip ANSI codes for length calculation
            plain_line = Text.from_markup(line).plain
            padding = inner_width - len(plain_line)
            console.print(
                f"[{border_style}]{cls.VERTICAL}[/{border_style}]"
                f"{line}{' ' * max(0, padding)}"
                f"[{border_style}]{cls.VERTICAL}[/{border_style}]"
            )

        # Bottom border
        bottom_line = cls.BOTTOM_LEFT + cls.HORIZONTAL * inner_width + cls.BOTTOM_RIGHT
        console.print(f"[{border_style}]{bottom_line}[/{border_style}]")

    @classmethod
    def draw_divider(cls, console: Console, width: int = 45, style: str = "blue") -> None:
        """Draw a horizontal divider."""
        line = cls.T_RIGHT + cls.HORIZONTAL * (width - 2) + cls.T_LEFT
        console.print(f"[{style}]{line}[/{style}]")


class ProgressBar:
    """Simple progress bar for wizards."""

    @staticmethod
    def render(current: int, total: int, width: int = 35) -> str:
        """Render a progress bar.

        Args:
            current: Current step (1-indexed)
            total: Total steps
            width: Bar width in characters

        Returns:
            Formatted progress string
        """
        filled = int((current / total) * width)
        bar = "━" * filled + "●" + "━" * (width - filled - 1)
        return bar


@dataclass
class SelectOption:
    """An option in a selection list."""

    label: str
    value: str
    description: str = ""
    selected: bool = False


class SelectList:
    """Multi-select or single-select list component."""

    def __init__(
        self,
        console: Console,
        options: list[SelectOption],
        multi_select: bool = True,
        title: str = "",
    ):
        """Initialize select list.

        Args:
            console: Rich console
            options: List of options
            multi_select: Allow multiple selections
            title: Title for the list
        """
        self.console = console
        self.options = options
        self.multi_select = multi_select
        self.title = title
        self.cursor = 0

    def render(self) -> None:
        """Render the selection list."""
        self.console.clear()

        lines = []
        if self.title:
            lines.append(f"  [bold]{self.title}[/bold]")
            lines.append("")

        for i, opt in enumerate(self.options):
            prefix = " → " if i == self.cursor else "   "

            if self.multi_select:
                checkbox = "[x]" if opt.selected else "[ ]"
            else:
                checkbox = "(●)" if opt.selected else "( )"

            line = f"{prefix}{checkbox} {opt.label}"
            if opt.description:
                line += f" [dim]({opt.description})[/dim]"

            lines.append(line)

        lines.append("")
        if self.multi_select:
            lines.append("  [dim]Space: toggle | Enter: confirm | q: cancel[/dim]")
        else:
            lines.append("  [dim]Enter: select | q: cancel[/dim]")

        BoxDrawer.draw_box(self.console, lines, width=50)

    def run(self) -> list[SelectOption] | None:
        """Run the selection interface.

        Returns:
            Selected options or None if cancelled.
        """
        while True:
            self.render()

            key = read_key()

            if key == KeyCode.UP:
                self.cursor = (self.cursor - 1) % len(self.options)
            elif key == KeyCode.DOWN:
                self.cursor = (self.cursor + 1) % len(self.options)
            elif key == KeyCode.SPACE and self.multi_select:
                self.options[self.cursor].selected = not self.options[self.cursor].selected
            elif key == KeyCode.ENTER:
                if not self.multi_select:
                    # Single select - mark current as selected
                    for opt in self.options:
                        opt.selected = False
                    self.options[self.cursor].selected = True
                return [opt for opt in self.options if opt.selected]
            elif key in ("q", "Q", KeyCode.ESCAPE):
                return None

        return None


class InputField:
    """Text input field with editing support."""

    def __init__(
        self,
        console: Console,
        prompt: str,
        initial_value: str = "",
        password: bool = False,
    ):
        """Initialize input field.

        Args:
            console: Rich console
            prompt: Prompt text
            initial_value: Starting value
            password: Hide input
        """
        self.console = console
        self.prompt = prompt
        self.value = initial_value
        self.password = password
        self.cursor_pos = len(initial_value)

    def render(self) -> None:
        """Render the input field."""
        display_value = "*" * len(self.value) if self.password else self.value

        # Insert cursor
        before = display_value[: self.cursor_pos]
        after = display_value[self.cursor_pos :]
        cursor_display = f"{before}[reverse] [/reverse]{after}"

        self.console.print(f"[cyan]{self.prompt}[/cyan] {cursor_display}", end="\r")

    def run(self) -> str | None:
        """Run the input interface.

        Returns:
            Entered text or None if cancelled.
        """
        self.console.print(f"[cyan]{self.prompt}[/cyan] ", end="")

        while True:
            key = read_key()

            if key == KeyCode.ENTER:
                self.console.print()
                return self.value
            elif key == KeyCode.ESCAPE:
                self.console.print()
                return None
            elif key == KeyCode.BACKSPACE:
                if self.cursor_pos > 0:
                    self.value = self.value[: self.cursor_pos - 1] + self.value[self.cursor_pos :]
                    self.cursor_pos -= 1
            elif key == KeyCode.LEFT:
                self.cursor_pos = max(0, self.cursor_pos - 1)
            elif key == KeyCode.RIGHT:
                self.cursor_pos = min(len(self.value), self.cursor_pos + 1)
            elif isinstance(key, str) and len(key) == 1 and key.isprintable():
                self.value = self.value[: self.cursor_pos] + key + self.value[self.cursor_pos :]
                self.cursor_pos += 1

            # Redraw
            display = "*" * len(self.value) if self.password else self.value
            self.console.print(f"\r[cyan]{self.prompt}[/cyan] {display} ", end="")

        return None


class ConfirmDialog:
    """Yes/No confirmation dialog."""

    @staticmethod
    def show(console: Console, message: str, default: bool = False) -> bool:
        """Show confirmation dialog.

        Args:
            console: Rich console
            message: Question to ask
            default: Default value if Enter pressed

        Returns:
            User's choice
        """
        hint = "(Y/n)" if default else "(y/N)"
        console.print(f"[cyan]{message}[/cyan] {hint} ", end="")

        while True:
            key = read_key()

            if key == KeyCode.ENTER:
                console.print()
                return default
            elif key in ("y", "Y"):
                console.print("yes")
                return True
            elif key in ("n", "N"):
                console.print("no")
                return False
            elif key == KeyCode.ESCAPE:
                console.print("no")
                return False


class SuggestionPopup:
    """Popup for displaying and acting on suggestions."""

    def __init__(self, console: Console):
        """Initialize popup.

        Args:
            console: Rich console
        """
        self.console = console

    async def show(self, suggestion: dict, remaining: int = 0) -> str:
        """Show suggestion popup and get user action.

        Args:
            suggestion: Suggestion data dict
            remaining: Number of remaining suggestions

        Returns:
            User action: 'a' (approve), 'e' (edit), 'r' (reject), 'i' (ignore), 'm' (menu)
        """
        from rich.markup import escape

        confidence = suggestion.get("confidence", 0)
        conf_color = "green" if confidence >= 0.85 else "yellow" if confidence >= 0.7 else "red"

        contact = escape(str(suggestion.get("contact_name", "Unknown")))
        original = escape(str(suggestion.get("original_message", ""))[:50])
        draft = escape(str(suggestion.get("draft_text", ""))[:60])

        lines = [
            f"  [bold]From:[/bold] {contact} (Personal)",
            f"  [dim]\"{original}\"[/dim]",
            "",
            f"  [bold]Draft[/bold] [{conf_color}]({confidence:.0%})[/{conf_color}]: "
            f"\"{draft}\"",
            "",
            "  [cyan][a][/cyan] Approve  [cyan][e][/cyan] Edit  [cyan][r][/cyan] Reject",
            "  [cyan][i][/cyan] Ignore   [cyan][m][/cyan] Menu",
        ]

        title_right = f"[{conf_color}]{confidence:.0%}[/{conf_color}]"
        BoxDrawer.draw_box(
            self.console,
            lines,
            width=55,
            title="New Suggestion",
            title_right=title_right,
            border_style="cyan",
        )

        if remaining > 0:
            self.console.print(f"  [dim]💬 {remaining} more suggestion(s) waiting...[/dim]")

        # Get user input
        import asyncio
        loop = asyncio.get_running_loop()
        while True:
            key = await loop.run_in_executor(None, read_key)

            if isinstance(key, str):
                if key.lower() in ("a", "e", "r", "i", "m"):
                    return key.lower()
            elif key == KeyCode.ENTER:
                return "a"  # Default to approve on Enter
            elif key == KeyCode.ESCAPE:
                return "m"  # Go to menu on Escape

        return "i"


class Spinner:
    """Simple spinner for async operations."""

    FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

    def __init__(self, console: Console, message: str):
        """Initialize spinner.

        Args:
            console: Rich console
            message: Message to show
        """
        self.console = console
        self.message = message
        self.frame = 0

    def update(self) -> None:
        """Update spinner frame."""
        frame_char = self.FRAMES[self.frame % len(self.FRAMES)]
        self.console.print(f"\r[cyan]{frame_char}[/cyan] {self.message}", end="")
        self.frame += 1

    def finish(self, success: bool = True) -> None:
        """Finish spinner with status."""
        icon = "[green]✓[/green]" if success else "[red]✗[/red]"
        self.console.print(f"\r{icon} {self.message}")
