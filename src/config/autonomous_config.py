"""Configuration for autonomous mode."""

from dataclasses import dataclass, field
from typing import Optional
import json
from pathlib import Path


@dataclass
class AutonomousConfig:
    """Configuration for autonomous reply mode."""

    # Core settings
    enabled: bool = False
    suggest_only: bool = False  # If True, never auto-send

    # Confidence thresholds
    min_confidence_for_auto: float = 0.92  # Auto-send if above this
    ask_below_confidence: float = 0.92  # Ask for approval below this

    # Rate limits
    max_auto_per_hour: int = 5  # Maximum auto-sends per hour
    min_delay_between_sends: float = 30.0  # Minimum seconds between sends

    # Active hours (24-hour format)
    active_hours_start: int = 9  # 9 AM
    active_hours_end: int = 22  # 10 PM

    # Contact restrictions
    never_auto_contacts: list[str] = field(default_factory=list)  # Telegram IDs to never auto-reply
    vip_contacts: list[str] = field(default_factory=list)  # Telegram IDs for VIP treatment

    # Notification settings
    notification_mode: str = "terminal_prompt"  # "terminal_prompt", "silent", "desktop"

    # Safety features
    detect_sensitive_content: bool = True
    require_approval_for_groups: bool = True
    require_approval_for_new_contacts: bool = True  # Contacts with <5 messages

    # Logging
    log_all_actions: bool = True

    def is_within_active_hours(self) -> bool:
        """Check if current time is within active hours."""
        from datetime import datetime
        current_hour = datetime.now().hour
        if self.active_hours_start <= self.active_hours_end:
            return self.active_hours_start <= current_hour < self.active_hours_end
        else:
            # Handles overnight range like 22-6
            return current_hour >= self.active_hours_start or current_hour < self.active_hours_end

    def should_auto_send(self, confidence: float, contact_telegram_id: str) -> tuple[bool, str]:
        """Determine if a message should be auto-sent.

        Args:
            confidence: Confidence score of the suggestion
            contact_telegram_id: Telegram ID of the contact

        Returns:
            Tuple of (should_send, reason)
        """
        if not self.enabled:
            return False, "Autonomous mode disabled"

        if self.suggest_only:
            return False, "Suggest-only mode"

        if confidence < self.min_confidence_for_auto:
            return False, f"Confidence {confidence:.0%} below threshold {self.min_confidence_for_auto:.0%}"

        if contact_telegram_id in self.never_auto_contacts:
            return False, "Contact in never-auto list"

        if not self.is_within_active_hours():
            return False, f"Outside active hours ({self.active_hours_start}:00-{self.active_hours_end}:00)"

        return True, "Passed all checks"

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "enabled": self.enabled,
            "suggest_only": self.suggest_only,
            "min_confidence_for_auto": self.min_confidence_for_auto,
            "ask_below_confidence": self.ask_below_confidence,
            "max_auto_per_hour": self.max_auto_per_hour,
            "min_delay_between_sends": self.min_delay_between_sends,
            "active_hours_start": self.active_hours_start,
            "active_hours_end": self.active_hours_end,
            "never_auto_contacts": self.never_auto_contacts,
            "vip_contacts": self.vip_contacts,
            "notification_mode": self.notification_mode,
            "detect_sensitive_content": self.detect_sensitive_content,
            "require_approval_for_groups": self.require_approval_for_groups,
            "require_approval_for_new_contacts": self.require_approval_for_new_contacts,
            "log_all_actions": self.log_all_actions,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AutonomousConfig":
        """Create from dictionary."""
        return cls(
            enabled=data.get("enabled", False),
            suggest_only=data.get("suggest_only", False),
            min_confidence_for_auto=data.get("min_confidence_for_auto", 0.92),
            ask_below_confidence=data.get("ask_below_confidence", 0.92),
            max_auto_per_hour=data.get("max_auto_per_hour", 5),
            min_delay_between_sends=data.get("min_delay_between_sends", 30.0),
            active_hours_start=data.get("active_hours_start", 9),
            active_hours_end=data.get("active_hours_end", 22),
            never_auto_contacts=data.get("never_auto_contacts", []),
            vip_contacts=data.get("vip_contacts", []),
            notification_mode=data.get("notification_mode", "terminal_prompt"),
            detect_sensitive_content=data.get("detect_sensitive_content", True),
            require_approval_for_groups=data.get("require_approval_for_groups", True),
            require_approval_for_new_contacts=data.get("require_approval_for_new_contacts", True),
            log_all_actions=data.get("log_all_actions", True),
        )

    def save(self, path: Path) -> None:
        """Save config to file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)

    @classmethod
    def load(cls, path: Path) -> "AutonomousConfig":
        """Load config from file."""
        if not path.exists():
            return cls()

        try:
            with open(path) as f:
                data = json.load(f)
            return cls.from_dict(data)
        except (json.JSONDecodeError, IOError):
            return cls()
