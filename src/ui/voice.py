"""Voice input mode for PigeonAI using mlx-whisper."""

import asyncio
import io
import os
import tempfile
import wave
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional

from rich.console import Console

from src.ui.components import BoxDrawer, KeyCode, read_key

# Try to import audio dependencies
try:
    import pyaudio

    PYAUDIO_AVAILABLE = True
except ImportError:
    PYAUDIO_AVAILABLE = False

# Try to import mlx-whisper
try:
    import mlx_whisper

    MLX_WHISPER_AVAILABLE = True
except ImportError:
    MLX_WHISPER_AVAILABLE = False


class VoiceMode(Enum):
    """Voice input modes."""

    PUSH_TO_TALK = "push_to_talk"
    CONTINUOUS = "continuous"


@dataclass
class VoiceConfig:
    """Voice configuration."""

    mode: VoiceMode = VoiceMode.PUSH_TO_TALK
    sample_rate: int = 16000
    channels: int = 1
    chunk_size: int = 1024
    silence_threshold: float = 0.01
    silence_duration: float = 1.5  # seconds of silence to stop recording
    model: str = "mlx-community/whisper-small-mlx"


class VoiceRecorder:
    """Record audio from microphone."""

    def __init__(self, config: VoiceConfig):
        """Initialize recorder.

        Args:
            config: Voice configuration
        """
        self.config = config
        self._audio: Optional["pyaudio.PyAudio"] = None
        self._stream = None
        self._recording = False
        self._frames: list[bytes] = []

    def _init_audio(self) -> bool:
        """Initialize PyAudio.

        Returns:
            True if successful
        """
        if not PYAUDIO_AVAILABLE:
            return False

        try:
            self._audio = pyaudio.PyAudio()
            return True
        except Exception:
            return False

    def start_recording(self) -> bool:
        """Start recording audio.

        Returns:
            True if recording started
        """
        if not self._init_audio():
            return False

        try:
            self._stream = self._audio.open(
                format=pyaudio.paInt16,
                channels=self.config.channels,
                rate=self.config.sample_rate,
                input=True,
                frames_per_buffer=self.config.chunk_size,
            )
            self._recording = True
            self._frames = []
            return True
        except Exception:
            return False

    def read_chunk(self) -> bytes:
        """Read a chunk of audio data.

        Returns:
            Audio data bytes
        """
        if self._stream and self._recording:
            try:
                data = self._stream.read(self.config.chunk_size, exception_on_overflow=False)
                self._frames.append(data)
                return data
            except Exception:
                pass
        return b""

    def stop_recording(self) -> bytes:
        """Stop recording and return audio data.

        Returns:
            Complete audio data as WAV bytes
        """
        self._recording = False

        if self._stream:
            try:
                self._stream.stop_stream()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

        if self._audio:
            try:
                self._audio.terminate()
            except Exception:
                pass
            self._audio = None

        # Convert to WAV
        if not self._frames:
            return b""

        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wf:
            wf.setnchannels(self.config.channels)
            wf.setsampwidth(2)  # 16-bit
            wf.setframerate(self.config.sample_rate)
            wf.writeframes(b"".join(self._frames))

        return buffer.getvalue()

    @property
    def is_recording(self) -> bool:
        """Check if currently recording."""
        return self._recording


class VoiceTranscriber:
    """Transcribe audio using mlx-whisper."""

    def __init__(self, model: str = "mlx-community/whisper-small-mlx"):
        """Initialize transcriber.

        Args:
            model: Whisper model to use
        """
        self.model = model
        self._model_loaded = False

    def is_available(self) -> bool:
        """Check if transcription is available."""
        return MLX_WHISPER_AVAILABLE

    def transcribe(self, audio_data: bytes) -> str:
        """Transcribe audio to text.

        Args:
            audio_data: WAV audio data

        Returns:
            Transcribed text
        """
        if not MLX_WHISPER_AVAILABLE:
            return ""

        # Save to temp file (mlx-whisper needs file path)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(audio_data)
            temp_path = f.name

        try:
            # Transcribe
            result = mlx_whisper.transcribe(
                temp_path,
                path_or_hf_repo=self.model,
            )
            return result.get("text", "").strip()
        except Exception as e:
            return f"[Transcription error: {e}]"
        finally:
            # Clean up temp file
            try:
                os.unlink(temp_path)
            except Exception:
                pass


class VoiceCommand(Enum):
    """Recognized voice commands."""

    APPROVE = "approve"
    REJECT = "reject"
    SKIP = "skip"
    EDIT = "edit"
    MENU = "menu"
    CUSTOM = "custom"  # Custom text input


@dataclass
class VoiceResult:
    """Result of voice input."""

    command: VoiceCommand
    text: str = ""  # For custom input


class VoiceCommandParser:
    """Parse voice input into commands."""

    # Command variations
    APPROVE_WORDS = {"approve", "send", "yes", "ok", "okay", "accept", "confirm"}
    REJECT_WORDS = {"reject", "no", "decline", "deny", "refuse"}
    SKIP_WORDS = {"skip", "next", "pass", "ignore"}
    EDIT_WORDS = {"edit", "change", "modify", "revise"}
    MENU_WORDS = {"menu", "back", "exit", "quit", "cancel", "stop"}

    def parse(self, text: str) -> VoiceResult:
        """Parse transcribed text into a command.

        Args:
            text: Transcribed text

        Returns:
            VoiceResult with command and optional text
        """
        text_lower = text.lower().strip()
        words = set(text_lower.split())

        # Check for single-word commands
        if len(words) == 1:
            word = list(words)[0]

            if word in self.APPROVE_WORDS:
                return VoiceResult(VoiceCommand.APPROVE)
            if word in self.REJECT_WORDS:
                return VoiceResult(VoiceCommand.REJECT)
            if word in self.SKIP_WORDS:
                return VoiceResult(VoiceCommand.SKIP)
            if word in self.EDIT_WORDS:
                return VoiceResult(VoiceCommand.EDIT)
            if word in self.MENU_WORDS:
                return VoiceResult(VoiceCommand.MENU)

        # Check if first word is a command
        first_word = text_lower.split()[0] if text_lower else ""

        if first_word in self.APPROVE_WORDS:
            return VoiceResult(VoiceCommand.APPROVE)
        if first_word in self.REJECT_WORDS:
            return VoiceResult(VoiceCommand.REJECT)
        if first_word in self.SKIP_WORDS:
            return VoiceResult(VoiceCommand.SKIP)
        if first_word in self.MENU_WORDS:
            return VoiceResult(VoiceCommand.MENU)

        # Default to custom text input
        return VoiceResult(VoiceCommand.CUSTOM, text)


class VoiceModeUI:
    """Voice mode user interface."""

    def __init__(
        self,
        console: Console,
        config: Optional[VoiceConfig] = None,
        on_suggestion_action: Optional[Callable] = None,
    ):
        """Initialize voice mode UI.

        Args:
            console: Rich console
            config: Voice configuration
            on_suggestion_action: Callback for suggestion actions
        """
        self.console = console
        self.config = config or VoiceConfig()
        self.on_suggestion_action = on_suggestion_action

        self.recorder = VoiceRecorder(self.config)
        self.transcriber = VoiceTranscriber(self.config.model)
        self.parser = VoiceCommandParser()

        self._running = False
        self._space_held = False

    def _check_dependencies(self) -> tuple[bool, str]:
        """Check if all dependencies are available.

        Returns:
            (available, error_message)
        """
        if not PYAUDIO_AVAILABLE:
            return False, "PyAudio not installed. Run: pip install pyaudio"
        if not MLX_WHISPER_AVAILABLE:
            return False, "mlx-whisper not installed. Run: pip install mlx-whisper"
        return True, ""

    def render_status(self, recording: bool = False, transcribing: bool = False) -> None:
        """Render voice mode status.

        Args:
            recording: Currently recording
            transcribing: Currently transcribing
        """
        mode_str = (
            "Push-to-Talk" if self.config.mode == VoiceMode.PUSH_TO_TALK else "Continuous"
        )

        if recording:
            status = "[red]Recording...[/red]"
            mic_icon = "[red]🔴[/red]"
        elif transcribing:
            status = "[yellow]Transcribing...[/yellow]"
            mic_icon = "[yellow]⏳[/yellow]"
        else:
            status = "[dim]Ready[/dim]"
            mic_icon = "🎤"

        if self.config.mode == VoiceMode.PUSH_TO_TALK:
            instruction = "Hold [cyan][Space][/cyan] to speak"
        else:
            instruction = "Speak anytime (continuous mode)"

        lines = [
            f"  [bold]Mode:[/bold] {mode_str}",
            f"  {mic_icon} {instruction}",
            "",
            "  [bold]Commands:[/bold]",
            "    [cyan]\"approve\"[/cyan] - send current suggestion",
            "    [cyan]\"reject\"[/cyan]  - reject suggestion",
            "    [cyan]\"skip\"[/cyan]    - next suggestion",
            "    [cyan]\"menu\"[/cyan]    - return to main menu",
            "",
            "  Or dictate a custom reply...",
            "",
            f"  Status: {status}",
            "",
            "  [cyan][Tab][/cyan] Toggle mode   [cyan][Esc][/cyan] Exit voice",
        ]

        self.console.clear()
        BoxDrawer.draw_box(
            self.console,
            lines,
            width=50,
            title="Voice Mode",
            border_style="cyan" if not recording else "red",
        )

    async def _record_push_to_talk(self) -> bytes:
        """Record audio in push-to-talk mode (hold Space).

        Returns:
            Audio data
        """
        self.render_status(recording=True)

        if not self.recorder.start_recording():
            self.console.print("[red]Failed to start recording[/red]")
            return b""

        # Record while Space is held
        while True:
            self.recorder.read_chunk()

            # Check for key release (non-blocking would be ideal, but we'll poll)
            # In practice, we need to use a timeout-based approach
            await asyncio.sleep(0.05)

            # Check if we should stop (this is simplified - real impl needs better key handling)
            if not self._space_held:
                break

        return self.recorder.stop_recording()

    async def _transcribe_audio(self, audio_data: bytes) -> VoiceResult:
        """Transcribe audio and parse command.

        Args:
            audio_data: Audio data to transcribe

        Returns:
            VoiceResult
        """
        if not audio_data:
            return VoiceResult(VoiceCommand.CUSTOM, "")

        self.render_status(transcribing=True)

        # Transcribe (this is CPU-bound, so run in executor)
        loop = asyncio.get_event_loop()
        text = await loop.run_in_executor(None, self.transcriber.transcribe, audio_data)

        if not text:
            return VoiceResult(VoiceCommand.CUSTOM, "")

        # Show transcription
        self.console.print(f"\n  [dim]Heard:[/dim] \"{text}\"")

        # Parse command
        return self.parser.parse(text)

    async def run(self) -> Optional[VoiceResult]:
        """Run voice mode interface.

        Returns:
            VoiceResult if action taken, None if exited
        """
        # Check dependencies
        available, error = self._check_dependencies()
        if not available:
            self.console.print(f"\n[red]{error}[/red]")
            self.console.print("\n[dim]Press any key to continue...[/dim]")
            read_key()
            return None

        self._running = True

        while self._running:
            self.render_status()

            # Wait for input
            key = read_key()

            if key == KeyCode.ESCAPE:
                self._running = False
                return None

            elif key == KeyCode.TAB:
                # Toggle mode
                if self.config.mode == VoiceMode.PUSH_TO_TALK:
                    self.config.mode = VoiceMode.CONTINUOUS
                else:
                    self.config.mode = VoiceMode.PUSH_TO_TALK

            elif key == KeyCode.SPACE and self.config.mode == VoiceMode.PUSH_TO_TALK:
                # Start push-to-talk recording
                self._space_held = True

                # Start recording in background
                self.render_status(recording=True)

                if not self.recorder.start_recording():
                    self.console.print("[red]Failed to start recording[/red]")
                    continue

                # Record until Space released
                # We need to poll for key release
                start_time = asyncio.get_event_loop().time()
                max_duration = 30  # Max 30 seconds

                while True:
                    self.recorder.read_chunk()

                    # Small delay
                    await asyncio.sleep(0.05)

                    # Check for space release (simplified - check if any key pressed)
                    # In a real implementation, this would need proper key up detection
                    import select

                    import sys

                    # Check if there's input available
                    if select.select([sys.stdin], [], [], 0)[0]:
                        next_key = read_key()
                        if next_key != KeyCode.SPACE:
                            self._space_held = False
                            break

                    # Check timeout
                    if asyncio.get_event_loop().time() - start_time > max_duration:
                        break

                self._space_held = False
                audio_data = self.recorder.stop_recording()

                # Transcribe
                result = await self._transcribe_audio(audio_data)

                if result.command != VoiceCommand.CUSTOM or result.text:
                    # Got a valid command or custom text
                    self.console.print(f"\n  [green]Command: {result.command.value}[/green]")
                    if result.text:
                        self.console.print(f"  [dim]Text: {result.text}[/dim]")

                    await asyncio.sleep(1)  # Brief pause to show result
                    return result

        return None


class VoiceSettings:
    """Voice settings configuration UI."""

    def __init__(self, console: Console, current_config: VoiceConfig):
        """Initialize settings UI.

        Args:
            console: Rich console
            current_config: Current voice configuration
        """
        self.console = console
        self.config = current_config

    def render(self) -> None:
        """Render settings menu."""
        mode_str = (
            "Push-to-Talk" if self.config.mode == VoiceMode.PUSH_TO_TALK else "Continuous"
        )

        lines = [
            "",
            f"  [cyan][1][/cyan] Mode: {mode_str}",
            f"  [cyan][2][/cyan] Model: {self.config.model}",
            f"  [cyan][3][/cyan] Silence threshold: {self.config.silence_threshold}",
            "",
            "  [cyan][b][/cyan] Back",
            "",
        ]

        self.console.clear()
        BoxDrawer.draw_box(
            self.console,
            lines,
            width=50,
            title="Voice Settings",
            border_style="blue",
        )

    def run(self) -> VoiceConfig:
        """Run settings interface.

        Returns:
            Updated configuration
        """
        while True:
            self.render()

            key = read_key()

            if key in ("b", "B", KeyCode.ESCAPE):
                return self.config

            elif key == "1":
                # Toggle mode
                if self.config.mode == VoiceMode.PUSH_TO_TALK:
                    self.config.mode = VoiceMode.CONTINUOUS
                else:
                    self.config.mode = VoiceMode.PUSH_TO_TALK

            elif key == "2":
                # Model selection
                self.console.print("\n  Available models:")
                self.console.print("  1. whisper-small-mlx (faster)")
                self.console.print("  2. whisper-medium-mlx (more accurate)")
                self.console.print("\n  [dim]Press 1 or 2...[/dim]")

                choice = read_key()
                if choice == "1":
                    self.config.model = "mlx-community/whisper-small-mlx"
                elif choice == "2":
                    self.config.model = "mlx-community/whisper-medium-mlx"

        return self.config
