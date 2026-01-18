"""CLI interface for VibeFix."""

import argparse
import os
import subprocess
import sys

import pyperclip
from rich.console import Console
from rich.prompt import Prompt

from .context import (
    capture_context,
    clear_context,
    clear_suggestion,
    save_suggestion,
    get_directory_listing,
    get_shell_type,
    get_history,
    get_os_info,
)
from .analyzer import Analyzer
from .safety import check_command_safety
from . import ui


def get_user_choice(requires_confirmation: bool = False) -> str:
    """
    Get user choice for action.
    Returns: '' (execute), 'c' (copy), 'r' (regenerate), 'q' (quit), 'y' (confirm)
    """
    ui.show_action_prompt(requires_confirmation)

    if requires_confirmation:
        choice = Prompt.ask(
            "[cyan]Action[/cyan]",
            choices=["y", "c", "r", "q"],
            default="q",
            show_choices=False,
            show_default=False,
        )
    else:
        choice = Prompt.ask(
            "[cyan]Action[/cyan]",
            choices=["", "c", "r", "q"],
            default="",
            show_choices=False,
            show_default=False,
        )
    return choice


def execute_command(cmd: str) -> int:
    """Execute the command."""
    ui.show_executing(cmd)
    result = subprocess.run(cmd, shell=True)
    return result.returncode


def copy_to_clipboard(cmd: str) -> bool:
    """Copy command to clipboard."""
    try:
        pyperclip.copy(cmd)
        ui.show_success("Copied to clipboard!")
        return True
    except Exception as e:
        ui.show_error(f"Failed to copy: {e}")
        return False


def handle_error(e: Exception) -> int:
    """Handle exceptions uniformly."""
    error_msg = str(e)
    if "401" in error_msg or "authentication" in error_msg.lower():
        ui.show_error("API authentication failed. Check your DEEPSEEK_API_KEY.")
    elif "429" in error_msg or "rate" in error_msg.lower():
        ui.show_error("Rate limited. Please wait and try again.")
    else:
        ui.show_error(f"Error: {error_msg}")
    return 1


def cmd_mode(description: str) -> int:
    """Generate a command from natural language description."""
    analyzer = None

    while True:
        try:
            if analyzer is None:
                analyzer = Analyzer()

            os_type, os_version, unix_flavor = get_os_info()
            cmd = analyzer.generate_command(
                description=description,
                cwd=os.getcwd(),
                files=get_directory_listing(),
                shell=get_shell_type(),
                history=get_history(),
                os_type=os_type,
                os_version=os_version,
                unix_flavor=unix_flavor,
            )

            if not cmd:
                ui.show_warning("No command generated.")
                return 1

            # Safety check
            safety = check_command_safety(cmd)
            ui.show_suggested_command(cmd, safety)

            # Get user choice
            choice = get_user_choice(safety.requires_confirmation)

            if choice == "" or choice == "y":
                return execute_command(cmd)
            elif choice == "c":
                copy_to_clipboard(cmd)
                return 0
            elif choice == "r":
                # Regenerate - loop continues
                ui.show_info("Regenerating...")
                continue
            else:
                return 0

        except ValueError as e:
            ui.show_error(str(e))
            return 1
        except KeyboardInterrupt:
            ui.show_dim("\nCancelled.")
            return 130
        except Exception as e:
            return handle_error(e)


def fix_mode() -> int:
    """Fix mode - analyze and fix failed command."""
    ctx = capture_context()

    if ctx is None:
        ui.show_warning("No failed command found.")
        ui.show_dim("Run a command first, then use 'fix' when it fails.")
        return 1

    # Show retry warning if this is a retry
    if ctx.is_retry:
        ui.show_retry_warning(ctx.retry_count, ctx.previous_suggestion)

    analyzer = None

    while True:
        try:
            if analyzer is None:
                analyzer = Analyzer()

            diagnosis, fix_cmd = analyzer.analyze(ctx)

            if not fix_cmd:
                ui.show_warning("No fix command suggested.")
                return 1

            # Save the suggestion for retry detection
            save_suggestion(fix_cmd)

            # Safety check
            safety = check_command_safety(fix_cmd)
            ui.show_suggested_command(fix_cmd, safety)

            # Get user choice
            choice = get_user_choice(safety.requires_confirmation)

            if choice == "" or choice == "y":
                clear_context()
                # Note: Don't clear suggestion here - if it fails, we need it for retry detection
                return execute_command(fix_cmd)
            elif choice == "c":
                copy_to_clipboard(fix_cmd)
                clear_context()
                clear_suggestion()  # Clear on copy since user will handle it
                return 0
            elif choice == "r":
                # Regenerate - loop continues
                ui.show_info("Regenerating...")
                # Mark as retry for regeneration
                ctx.is_retry = True
                ctx.previous_suggestion = fix_cmd
                ctx.retry_count += 1
                continue
            else:
                clear_suggestion()  # Clear on quit
                return 0

        except ValueError as e:
            ui.show_error(str(e))
            return 1
        except KeyboardInterrupt:
            ui.show_dim("\nCancelled.")
            return 130
        except Exception as e:
            return handle_error(e)


def main() -> int:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="VibeFix - AI-powered CLI assistant",
        prog="vibefix"
    )
    parser.add_argument(
        "--cmd", "-c",
        type=str,
        nargs="+",
        help="Generate command from natural language description"
    )

    args = parser.parse_args()

    if args.cmd:
        # Command generation mode
        description = " ".join(args.cmd)
        return cmd_mode(description)
    else:
        # Fix mode (default)
        return fix_mode()


if __name__ == "__main__":
    sys.exit(main())
