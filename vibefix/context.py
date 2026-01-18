"""Context capture and parsing for VibeFix."""

import os
import platform
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class CommandContext:
    """Captured context of a failed command."""
    command: str
    exit_code: int
    output: str
    cwd: str
    files: list[str]
    shell: str
    # New fields for enhanced context
    history: list[str] = field(default_factory=list)
    os_type: str = ""
    os_version: str = ""
    unix_flavor: str = ""  # "BSD" (macOS/FreeBSD) or "GNU" (Linux)
    # Retry context - if this is a retry after a failed suggestion
    is_retry: bool = False
    previous_suggestion: str = ""
    retry_count: int = 0


# Temp file paths for shell integration
VIBEFIX_DIR = Path("/tmp/vibefix")
CMD_FILE = VIBEFIX_DIR / "last_cmd"
OUTPUT_FILE = VIBEFIX_DIR / "last_output"
EXIT_CODE_FILE = VIBEFIX_DIR / "last_exit_code"
HISTORY_FILE = VIBEFIX_DIR / "last_history"
# New: track AI suggestions for retry detection
SUGGESTION_FILE = VIBEFIX_DIR / "last_suggestion"
RETRY_COUNT_FILE = VIBEFIX_DIR / "retry_count"


def ensure_vibefix_dir() -> None:
    """Ensure the vibefix temp directory exists."""
    VIBEFIX_DIR.mkdir(exist_ok=True)


def read_file_safe(path: Path) -> str:
    """Safely read a file, return empty string if not exists."""
    try:
        return path.read_text().strip()
    except FileNotFoundError:
        return ""


def get_directory_listing(max_files: int = 50) -> list[str]:
    """Get current directory file listing with type indicators (like ls -F)."""
    try:
        entries = []
        for name in os.listdir("."):
            path = Path(name)
            # Check symlink first (symlinks can point to dirs or executables)
            if path.is_symlink():
                entries.append(f"{name}@")
            elif path.is_dir():
                entries.append(f"{name}/")
            elif os.access(name, os.X_OK):
                entries.append(f"{name}*")
            else:
                entries.append(name)
        return sorted(entries)[:max_files]
    except Exception:
        return []


def get_shell_type() -> str:
    """Detect current shell type."""
    shell = os.environ.get("SHELL", "/bin/bash")
    if "zsh" in shell:
        return "zsh"
    elif "bash" in shell:
        return "bash"
    return "sh"


def get_os_info() -> tuple[str, str, str]:
    """
    Get OS type, version, and Unix flavor.

    Returns:
        (os_type, os_version, unix_flavor)
        unix_flavor is "BSD" for macOS/FreeBSD, "GNU" for Linux
    """
    import sys

    system = platform.system()
    unix_flavor = "GNU"  # Default to GNU (Linux)

    if system == "Darwin":
        os_type = "macOS"
        unix_flavor = "BSD"  # macOS uses BSD userland
        try:
            version = platform.mac_ver()[0]
        except Exception:
            version = platform.release()
    elif system == "FreeBSD":
        os_type = "FreeBSD"
        unix_flavor = "BSD"
        version = platform.release()
    elif system == "Linux":
        os_type = "Linux"
        unix_flavor = "GNU"  # Linux uses GNU coreutils
        try:
            # Try to get distro info
            result = subprocess.run(
                ["cat", "/etc/os-release"],
                capture_output=True, text=True, timeout=2
            )
            for line in result.stdout.split("\n"):
                if line.startswith("PRETTY_NAME="):
                    version = line.split("=", 1)[1].strip('"')
                    break
            else:
                version = platform.release()
        except Exception:
            version = platform.release()
    else:
        os_type = system
        version = platform.release()

    return os_type, version, unix_flavor


def get_history(max_entries: int = 5) -> list[str]:
    """Get recent command history from temp file or shell history."""
    # First try the temp file (set by shell integration)
    history_content = read_file_safe(HISTORY_FILE)
    if history_content:
        lines = [l.strip() for l in history_content.split("\n") if l.strip()]
        return lines[-max_entries:]

    # Fallback: try to read shell history directly
    shell = get_shell_type()
    history_path = None
    if shell == "zsh":
        history_path = Path.home() / ".zsh_history"
    elif shell == "bash":
        history_path = Path.home() / ".bash_history"

    if history_path and history_path.exists():
        try:
            # Read last N lines from history file
            lines = history_path.read_text(errors="ignore").split("\n")
            # ZSH history format: `: timestamp:0;command`
            cleaned = []
            for line in lines[-max_entries * 2:]:  # Read more to filter
                if shell == "zsh" and line.startswith(":"):
                    # Extract command from zsh history format
                    parts = line.split(";", 1)
                    if len(parts) > 1:
                        cleaned.append(parts[1].strip())
                elif line.strip():
                    cleaned.append(line.strip())
            return cleaned[-max_entries:]
        except Exception:
            pass

    return []


def capture_context() -> CommandContext | None:
    """Capture the context of the last failed command."""
    ensure_vibefix_dir()

    command = read_file_safe(CMD_FILE)
    output = read_file_safe(OUTPUT_FILE)
    exit_code_str = read_file_safe(EXIT_CODE_FILE)

    if not command:
        return None

    try:
        exit_code = int(exit_code_str) if exit_code_str else 1
    except ValueError:
        exit_code = 1

    os_type, os_version, unix_flavor = get_os_info()

    # Check if this is a retry (failed command matches previous suggestion)
    previous_suggestion = read_file_safe(SUGGESTION_FILE)
    is_retry = False
    retry_count = 0

    if previous_suggestion:
        # Normalize commands for comparison (strip whitespace, handle minor differences)
        norm_cmd = command.strip().lower()
        norm_suggestion = previous_suggestion.strip().lower()
        # Check if the failed command is the previous suggestion (or contains it)
        if norm_cmd == norm_suggestion or norm_suggestion in norm_cmd:
            is_retry = True
            # Increment retry count
            try:
                retry_count = int(read_file_safe(RETRY_COUNT_FILE) or "0") + 1
            except ValueError:
                retry_count = 1

    return CommandContext(
        command=command,
        exit_code=exit_code,
        output=output,
        cwd=os.getcwd(),
        files=get_directory_listing(),
        shell=get_shell_type(),
        history=get_history(),
        os_type=os_type,
        os_version=os_version,
        unix_flavor=unix_flavor,
        is_retry=is_retry,
        previous_suggestion=previous_suggestion if is_retry else "",
        retry_count=retry_count,
    )


def save_suggestion(suggestion: str) -> None:
    """Save the AI suggestion for retry detection."""
    ensure_vibefix_dir()
    SUGGESTION_FILE.write_text(suggestion)
    # Reset retry count when saving new suggestion
    RETRY_COUNT_FILE.write_text("0")


def increment_retry_count() -> int:
    """Increment and return the retry count."""
    ensure_vibefix_dir()
    try:
        count = int(read_file_safe(RETRY_COUNT_FILE) or "0") + 1
    except ValueError:
        count = 1
    RETRY_COUNT_FILE.write_text(str(count))
    return count


def clear_context() -> None:
    """Clear the captured context after use."""
    for f in [CMD_FILE, OUTPUT_FILE, EXIT_CODE_FILE, HISTORY_FILE]:
        try:
            f.unlink()
        except FileNotFoundError:
            pass


def clear_suggestion() -> None:
    """Clear the saved suggestion (call after successful execution)."""
    for f in [SUGGESTION_FILE, RETRY_COUNT_FILE]:
        try:
            f.unlink()
        except FileNotFoundError:
            pass


# Commands that commonly have BSD/GNU differences
BSD_GNU_DIFF_COMMANDS = {
    "ps", "sed", "grep", "awk", "find", "xargs", "stat", "date",
    "readlink", "head", "tail", "sort", "cut", "tr", "ls", "cp",
    "mv", "rm", "chmod", "chown", "df", "du", "tar", "make",
}


def extract_command_name(command_line: str) -> str | None:
    """Extract the main command name from a command line."""
    if not command_line:
        return None

    # Remove leading env vars, sudo, etc.
    parts = command_line.strip().split()
    for i, part in enumerate(parts):
        # Skip env var assignments (FOO=bar)
        if "=" in part and not part.startswith("-"):
            continue
        # Skip sudo, time, nice, etc.
        if part in ("sudo", "time", "nice", "nohup", "env", "command"):
            continue
        # This should be the actual command
        # Handle paths like /usr/bin/ps
        cmd = part.split("/")[-1]
        return cmd

    return None


def get_man_summary(command: str, max_lines: int = 30) -> str:
    """
    Get a summary of a command's man page.

    Returns the first N lines of the man page, focusing on SYNOPSIS and OPTIONS.
    Runs silently in background, returns empty string on failure.
    """
    if not command:
        return ""

    try:
        # Use col -b to strip formatting, head to limit output
        result = subprocess.run(
            f"man {command} 2>/dev/null | col -b | head -n {max_lines}",
            shell=True,
            capture_output=True,
            text=True,
            timeout=3,  # Don't hang if man is slow
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except Exception:
        pass

    return ""


def get_relevant_man_pages(command_line: str, unix_flavor: str) -> dict[str, str]:
    """
    Extract commands from a command line and fetch their man summaries.

    Only fetches for commands that are known to have BSD/GNU differences.
    Returns a dict of {command: man_summary}.
    """
    if not command_line:
        return {}

    result = {}

    # Split by pipes and common separators
    import re
    segments = re.split(r'[|;&]', command_line)

    for segment in segments:
        cmd_name = extract_command_name(segment.strip())
        if cmd_name and cmd_name in BSD_GNU_DIFF_COMMANDS:
            # Only fetch if we haven't already
            if cmd_name not in result:
                man_text = get_man_summary(cmd_name)
                if man_text:
                    result[cmd_name] = man_text

    return result
