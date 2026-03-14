"""Rich CLI dashboard for monitoring the assistant."""

from datetime import datetime
from typing import Optional

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from src.services.priority_service import PriorityScorer


class Dashboard:
    """CLI dashboard for real-time monitoring."""

    def __init__(self):
        """Initialize dashboard."""
        self.console = Console()
        self.priority_scorer = PriorityScorer()

        # Stats
        self._messages_received = 0
        self._replies_generated = 0
        self._replies_sent = 0
        self._last_message: Optional[dict] = None
        self._last_reply: Optional[str] = None
        self._recent_messages: list = []

    def print_header(self) -> None:
        """Print application header."""
        self.console.print(
            Panel.fit(
                "[bold blue]Telegram AI Assistant[/bold blue]\n"
                "[dim]Local LLM-powered message management[/dim]",
                border_style="blue",
            )
        )

    def print_status(
        self,
        connected: bool,
        llm_available: bool,
        auto_reply: bool,
    ) -> None:
        """Print current status."""
        status_parts = []

        if connected:
            status_parts.append("[green]Connected[/green]")
        else:
            status_parts.append("[red]Disconnected[/red]")

        if llm_available:
            status_parts.append("[green]LLM Ready[/green]")
        else:
            status_parts.append("[yellow]LLM Unavailable[/yellow]")

        if auto_reply:
            status_parts.append("[green]Auto-Reply ON[/green]")
        else:
            status_parts.append("[yellow]Auto-Reply OFF[/yellow]")

        self.console.print(" | ".join(status_parts))
        self.console.print()

    def print_stats(self) -> None:
        """Print message statistics."""
        table = Table(title="Statistics", show_header=False)
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="green")

        table.add_row("Messages Received", str(self._messages_received))
        table.add_row("Replies Generated", str(self._replies_generated))
        table.add_row("Replies Sent", str(self._replies_sent))

        self.console.print(table)
        self.console.print()

    def print_recent_messages(self) -> None:
        """Print recent messages."""
        if not self._recent_messages:
            self.console.print("[dim]No recent messages[/dim]")
            return

        table = Table(title="Recent Messages")
        table.add_column("Time", style="dim", width=8)
        table.add_column("From", style="cyan", width=15)
        table.add_column("Message", width=40)
        table.add_column("Priority", width=10)

        for msg in self._recent_messages[-10:]:
            time_str = msg.get("date", datetime.now()).strftime("%H:%M")
            sender = msg.get("sender_name", "Unknown")[:15]
            text = msg.get("text", "")[:40]
            priority = self.priority_scorer.categorize_priority(msg.get("priority", 0.5))

            priority_color = {
                "critical": "red",
                "urgent": "yellow",
                "normal": "white",
                "low": "dim",
            }.get(priority, "white")

            table.add_row(
                time_str,
                sender,
                text,
                f"[{priority_color}]{priority}[/{priority_color}]",
            )

        self.console.print(table)

    def print_pending_replies(self, replies: list) -> None:
        """Print pending replies awaiting approval."""
        if not replies:
            self.console.print("[dim]No pending replies[/dim]")
            return

        table = Table(title="Pending Replies")
        table.add_column("ID", style="dim", width=4)
        table.add_column("To", style="cyan", width=15)
        table.add_column("Draft", width=40)
        table.add_column("Confidence", width=10)

        for reply in replies[:10]:
            table.add_row(
                str(reply["id"]),
                reply.get("contact_name", "Unknown")[:15],
                reply.get("draft", "")[:40],
                f"{reply.get('confidence', 0):.0%}",
            )

        self.console.print(table)

    def log_message(
        self,
        message: dict,
        chat_info: dict,
    ) -> None:
        """Log an incoming message."""
        self._messages_received += 1
        self._last_message = message

        priority = self.priority_scorer.calculate_priority(message, {})
        message["priority"] = priority
        message["sender_name"] = chat_info.get("name", "Unknown")

        self._recent_messages.append(message)
        if len(self._recent_messages) > 50:
            self._recent_messages = self._recent_messages[-50:]

        priority_cat = self.priority_scorer.categorize_priority(priority)
        priority_color = {
            "critical": "red",
            "urgent": "yellow",
            "normal": "white",
            "low": "dim",
        }.get(priority_cat, "white")

        self.console.print(
            f"[dim]{datetime.now().strftime('%H:%M:%S')}[/dim] "
            f"[cyan]{chat_info.get('name', 'Unknown')}[/cyan]: "
            f"{message.get('text', '')[:50]} "
            f"[{priority_color}][{priority_cat}][/{priority_color}]"
        )

    def log_reply(
        self,
        message: dict,
        reply: str,
        confidence: float,
        sent: bool = False,
    ) -> None:
        """Log a generated reply."""
        self._replies_generated += 1
        if sent:
            self._replies_sent += 1

        self._last_reply = reply

        status = "[green]SENT[/green]" if sent else "[yellow]DRAFT[/yellow]"

        self.console.print(
            f"  -> Reply ({confidence:.0%}): {reply[:50]} {status}"
        )

    def log_error(self, error: str) -> None:
        """Log an error."""
        self.console.print(f"[red]Error:[/red] {error}")

    def log_info(self, message: str) -> None:
        """Log an info message."""
        self.console.print(f"[blue]Info:[/blue] {message}")

    def prompt_input(self, prompt: str) -> str:
        """Prompt for user input."""
        self.console.print(f"[cyan]{prompt}[/cyan] ", end="")
        return input()

    def prompt_password(self, prompt: str) -> str:
        """Prompt for password input (hidden)."""
        import getpass
        self.console.print(f"[cyan]{prompt}[/cyan] ", end="")
        return getpass.getpass("")

    def confirm(self, prompt: str) -> bool:
        """Prompt for yes/no confirmation."""
        self.console.print(f"[cyan]{prompt} (y/n)[/cyan] ", end="")
        response = input()
        return response.lower().strip() in ("y", "yes")

    def print_help(self) -> None:
        """Print help information."""
        help_text = """
[bold]Commands:[/bold]
  [cyan]status[/cyan]          - Show current status
  [cyan]stats[/cyan]           - Overview statistics
  [cyan]stats sync[/cyan]      - Sync history
  [cyan]stats style[/cyan]     - Style visualization
  [cyan]stats replies[/cyan]   - Reply analytics
  [cyan]messages[/cyan]        - Show recent messages
  [cyan]pending[/cyan]         - Show pending replies
  [cyan]send <id>[/cyan]       - Send pending reply by ID
  [cyan]sync[/cyan]            - Sync messages from all chats
  [cyan]style[/cyan]           - Show/update style profile
  [cyan]config[/cyan]          - Show configuration
  [cyan]quit[/cyan]            - Exit the application

[bold]Contact Management:[/bold]
  [cyan]contacts[/cyan]             - List all contacts with settings
  [cyan]mute <name>[/cyan]          - Disable auto-reply for chat
  [cyan]unmute <name>[/cyan]        - Enable auto-reply for chat
  [cyan]vip <name>[/cyan]           - Mark as VIP (high priority)
  [cyan]threshold <name> <0-1>[/cyan] - Set per-chat confidence threshold

[bold]Folder Management:[/bold]
  [cyan]folders[/cyan]               - List Telegram folders
  [cyan]folders monitor <id>[/cyan]  - Monitor a folder
  [cyan]folders unmonitor <id>[/cyan] - Stop monitoring folder
  [cyan]sync folder <id>[/cyan]      - Sync specific folder only

[bold]Suggestions:[/bold]
  [cyan]suggestions[/cyan]      - List pending suggestions
  [cyan]approve <id>[/cyan]     - Approve and send
  [cyan]reject <id>[/cyan]      - Reject suggestion
  [cyan]edit <id> <text>[/cyan] - Edit and send

[bold]Learning:[/bold]
  [cyan]learn refresh[/cyan]    - Force style refresh
  [cyan]learn examples[/cyan]   - Show learning data

[bold]Autonomous:[/bold]
  [cyan]autonomous start[/cyan]  - Start autonomous mode
  [cyan]autonomous stop[/cyan]   - Stop autonomous mode
  [cyan]autonomous status[/cyan] - Current status
  [cyan]autonomous config[/cyan] - View/edit settings
  [cyan]autonomous logs[/cyan]   - Recent actions

[bold]LLM:[/bold]
  [cyan]llm[/cyan]              - Show LLM configuration
  [cyan]llm login[/cyan]        - Re-authenticate Claude OAuth
  [cyan]llm logout[/cyan]       - Clear OAuth tokens
  [cyan]llm status[/cyan]       - Check LLM availability

[bold]Settings:[/bold]
  [cyan]auto on/off[/cyan]      - Toggle auto-reply
  [cyan]listen[/cyan]           - Start message listener
"""
        self.console.print(Panel(help_text, title="Help", border_style="blue"))

    def clear(self) -> None:
        """Clear the console."""
        self.console.clear()

    def print_contacts(self, contacts: list[dict]) -> None:
        """Print contacts with settings and stats."""
        if not contacts:
            self.console.print("[dim]No contacts found[/dim]")
            return

        table = Table(title="Contacts")
        table.add_column("Name", style="cyan", width=20)
        table.add_column("Category", width=10)
        table.add_column("Auto", width=5)
        table.add_column("Threshold", width=10)
        table.add_column("Recv", width=6)
        table.add_column("Sent", width=6)
        table.add_column("Rate", width=6)

        for contact in contacts[:30]:  # Limit to 30
            category = contact.get("category", "normal")
            category_colors = {
                "vip": "green",
                "important": "cyan",
                "normal": "white",
                "low": "dim",
                "muted": "red",
            }
            color = category_colors.get(category, "white")

            auto = "[green]✓[/green]" if contact.get("auto_reply_enabled", True) else "[red]✗[/red]"
            threshold = f"{contact.get('confidence_threshold', 0.85):.0%}"
            recv = str(contact.get("messages_received", 0))
            sent = str(contact.get("messages_sent", 0))
            rate = f"{contact.get('reply_rate', 0):.0%}" if contact.get("reply_rate") else "-"

            table.add_row(
                contact.get("name", "Unknown")[:20],
                f"[{color}]{category}[/{color}]",
                auto,
                threshold,
                recv,
                sent,
                rate,
            )

        self.console.print(table)

    def print_folders(self, folders: list[dict]) -> None:
        """Print Telegram folders."""
        if not folders:
            self.console.print("[dim]No folders found[/dim]")
            return

        table = Table(title="Telegram Folders")
        table.add_column("ID", style="dim", width=6)
        table.add_column("Title", style="cyan", width=30)
        table.add_column("Monitored", width=10)

        for folder in folders:
            monitored = "[green]✓ Yes[/green]" if folder.get("is_monitored") else "[dim]No[/dim]"
            table.add_row(
                str(folder.get("folder_id", "")),
                folder.get("title", "Unknown"),
                monitored,
            )

        self.console.print(table)

    def print_suggestions(self, suggestions: list[dict]) -> None:
        """Print pending suggestions."""
        if not suggestions:
            self.console.print("[dim]No pending suggestions[/dim]")
            return

        from rich.markup import escape

        for suggestion in suggestions[:10]:
            confidence = suggestion.get("confidence", 0)
            conf_color = "green" if confidence >= 0.85 else "yellow" if confidence >= 0.7 else "red"

            original = escape(str(suggestion.get("original_message", ""))[:80])
            draft = escape(str(suggestion.get("draft_text", ""))[:100])
            contact = escape(str(suggestion.get("contact_name", "Unknown")))

            panel = Panel(
                f"[bold]Original:[/bold] {original}\n\n"
                f"[bold]Draft:[/bold] {draft}",
                title=f"[cyan]{contact}[/cyan] "
                      f"[{conf_color}]({confidence:.0%})[/{conf_color}] "
                      f"[dim]ID: {suggestion.get('id')}[/dim]",
                border_style="blue",
            )
            self.console.print(panel)

    def print_sync_history(self, history: list[dict]) -> None:
        """Print sync history."""
        if not history:
            self.console.print("[dim]No sync history[/dim]")
            return

        table = Table(title="Sync History")
        table.add_column("Date", style="dim", width=16)
        table.add_column("Type", width=8)
        table.add_column("Chats", width=8)
        table.add_column("Messages", width=10)
        table.add_column("Status", width=10)

        for entry in history[:15]:
            started = entry.get("started_at", "")[:16]
            status_color = "green" if entry.get("status") == "completed" else "yellow"

            table.add_row(
                started,
                entry.get("sync_type", ""),
                str(entry.get("chats_synced", 0)),
                str(entry.get("messages_synced", 0)),
                f"[{status_color}]{entry.get('status', '')}[/{status_color}]",
            )

        self.console.print(table)

    def print_feedback_stats(self, stats: dict) -> None:
        """Print feedback statistics."""
        table = Table(title="Feedback Statistics", show_header=False)
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="green")

        total = stats.get("total", 0)
        approved = stats.get("approved", 0)
        rejected = stats.get("rejected", 0)
        edited = stats.get("edited", 0)

        table.add_row("Total Events", str(total))
        table.add_row("Approved", f"{approved} ({approved/total*100:.0f}%)" if total else "0")
        table.add_row("Rejected", f"{rejected} ({rejected/total*100:.0f}%)" if total else "0")
        table.add_row("Edited", f"{edited} ({edited/total*100:.0f}%)" if total else "0")
        if stats.get("avg_edit_distance"):
            table.add_row("Avg Edit Distance", f"{stats.get('avg_edit_distance'):.1f}")

        self.console.print(table)

    def print_autonomous_logs(self, logs: list[dict]) -> None:
        """Print autonomous action logs."""
        if not logs:
            self.console.print("[dim]No autonomous actions logged[/dim]")
            return

        table = Table(title="Recent Autonomous Actions")
        table.add_column("Time", style="dim", width=16)
        table.add_column("Action", width=12)
        table.add_column("Contact", style="cyan", width=15)
        table.add_column("Details", width=30)
        table.add_column("Status", width=8)

        for log in logs[:20]:
            created = log.get("created_at", "")[:16]
            status = "[green]✓[/green]" if log.get("success") else "[red]✗[/red]"

            table.add_row(
                created,
                log.get("action_type", ""),
                log.get("contact_name", "-")[:15] if log.get("contact_name") else "-",
                (log.get("details", "") or "")[:30],
                status,
            )

        self.console.print(table)

    def prompt_suggestion(self, suggestion: dict) -> str:
        """Show interactive suggestion prompt.

        Returns:
            User choice: 'a' (approve), 'e' (edit), 'r' (reject), 'i' (ignore)
        """
        confidence = suggestion.get("confidence", 0)
        conf_color = "green" if confidence >= 0.85 else "yellow" if confidence >= 0.7 else "red"

        self.console.print()
        self.console.print(
            f"[bold cyan]Suggestion for {suggestion.get('contact_name', 'Unknown')}[/bold cyan] "
            f"[{conf_color}]({confidence:.0%} confidence)[/{conf_color}]"
        )
        self.console.print(f"[dim]Original:[/dim] {suggestion.get('original_message', '')[:60]}")
        self.console.print(f"[bold]Draft:[/bold] \"{suggestion.get('draft_text', '')}\"")
        self.console.print()

        response = self.console.input(
            "[cyan]\\[a]pprove | \\[e]dit | \\[r]eject | \\[i]gnore >[/cyan] "
        ).strip().lower()

        return response[0] if response else "i"

    def print_overview_stats(self, stats: dict) -> None:
        """Print overview statistics."""
        table = Table(title="Overview Statistics", show_header=False)
        table.add_column("Metric", style="cyan", width=25)
        table.add_column("Value", style="green", width=15)

        table.add_row("Total Messages", str(stats.get("total_messages", 0)))
        table.add_row("  Outgoing", str(stats.get("outgoing_messages", 0)))
        table.add_row("  Incoming", str(stats.get("incoming_messages", 0)))
        table.add_row("", "")
        table.add_row("Total Contacts", str(stats.get("total_contacts", 0)))
        table.add_row("Active Contacts", str(stats.get("active_contacts", 0)))
        table.add_row("", "")
        table.add_row("Pending Suggestions", str(stats.get("pending_suggestions", 0)))
        table.add_row("Feedback Events", str(stats.get("feedback_events", 0)))
        approval_rate = stats.get("approval_rate", 0)
        table.add_row("Approval Rate", f"{approval_rate:.0%}" if approval_rate else "-")
        table.add_row("", "")
        table.add_row("Actions (24h)", str(stats.get("autonomous_actions_24h", 0)))
        table.add_row("Auto-sends (24h)", str(stats.get("auto_sends_24h", 0)))

        self.console.print(table)

    def print_style_stats(self, stats: dict) -> None:
        """Print style statistics with visualization."""
        if stats.get("error"):
            self.console.print(f"[yellow]{stats.get('error')}[/yellow]")
            return

        # Basic stats table
        table = Table(title="Style Profile", show_header=False)
        table.add_column("Metric", style="cyan", width=20)
        table.add_column("Value", style="green", width=30)

        table.add_row("Sample Count", str(stats.get("sample_count", 0)))
        table.add_row("Avg Message Length", f"{stats.get('avg_message_length', 0)} chars")
        table.add_row("Emoji Frequency", f"{stats.get('emoji_frequency', 0):.0%}")
        table.add_row("Last Updated", stats.get("last_updated", "-")[:16] if stats.get("last_updated") else "-")

        self.console.print(table)

        # Top emojis
        top_emojis = stats.get("top_emojis", [])
        if top_emojis:
            self.console.print(f"\n[bold]Top Emojis:[/bold] {' '.join(top_emojis[:10])}")

        # Tone analysis
        tone = stats.get("tone_analysis", {})
        if tone.get("description"):
            self.console.print(f"\n[bold]Tone:[/bold] {tone.get('description')}")

        # Length distribution bar chart
        length_dist = stats.get("length_distribution", {})
        if length_dist:
            self.console.print("\n[bold]Message Length Distribution:[/bold]")
            max_count = max(length_dist.values()) if length_dist else 1
            for category in ["very_short", "short", "medium", "long", "very_long"]:
                count = length_dist.get(category, 0)
                bar_length = int((count / max_count) * 30) if max_count > 0 else 0
                bar = "[green]" + "█" * bar_length + "[/green]"
                self.console.print(f"  {category:12} {bar} {count}")

        # Common phrases
        phrases = stats.get("common_phrases", [])
        if phrases:
            self.console.print(f"\n[bold]Common Words:[/bold] {', '.join(phrases[:10])}")

    def print_activity_timeline(self, timeline: list[dict]) -> None:
        """Print activity timeline."""
        if not timeline:
            self.console.print("[dim]No activity data[/dim]")
            return

        table = Table(title="Activity Timeline")
        table.add_column("Date", style="dim", width=12)
        table.add_column("In", style="cyan", width=6)
        table.add_column("Out", style="green", width=6)
        table.add_column("Total", width=6)
        table.add_column("Contacts", width=10)

        for day in timeline:
            table.add_row(
                day.get("date", ""),
                str(day.get("incoming", 0)),
                str(day.get("outgoing", 0)),
                str(day.get("total", 0)),
                str(day.get("active_contacts", 0)),
            )

        self.console.print(table)

    def print_confidence_distribution(self, distribution: dict) -> None:
        """Print confidence distribution chart."""
        if not distribution:
            return

        self.console.print("\n[bold]Confidence Distribution:[/bold]")
        levels = ["low", "medium", "high", "very_high"]
        colors = {"low": "red", "medium": "yellow", "high": "cyan", "very_high": "green"}
        max_count = max(distribution.values()) if distribution else 1

        for level in levels:
            count = distribution.get(level, 0)
            bar_length = int((count / max_count) * 25) if max_count > 0 else 0
            color = colors.get(level, "white")
            bar = f"[{color}]" + "█" * bar_length + f"[/{color}]"
            self.console.print(f"  {level:10} {bar} {count}")
