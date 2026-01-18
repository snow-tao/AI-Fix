"""UI rendering module for VibeFix with unified color scheme."""

import time
from contextlib import contextmanager

from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from rich.live import Live
from rich.markdown import Markdown
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
from rich.table import Table

from .safety import SafetyCheck, RiskLevel


# Color scheme
COLORS = {
    "reason": "yellow",        # [Reason] section
    "command": "bold cyan",    # [Suggested Command] section
    "explanation": "dim",      # [Explanation] section
    "error": "bold red",
    "warning": "bold yellow",
    "danger": "bold red on dark_red",
    "success": "bold green",
    "info": "cyan",
    "dim": "dim",
}


console = Console()


def show_failed_command(command: str) -> None:
    """Display the failed command."""
    console.print()
    console.print(Panel(
        Text(command, style="bold red"),
        title="[red]Failed Command[/red]",
        border_style="red",
    ))


def show_request(description: str) -> None:
    """Display the user's request."""
    console.print()
    console.print(Panel(
        Text(description, style="bold cyan"),
        title="[cyan]Request[/cyan]",
        border_style="cyan",
    ))


def show_suggested_command(cmd: str, safety: SafetyCheck | None = None) -> None:
    """Display the suggested command with optional safety warning."""
    console.print()

    # Show safety warning if needed
    if safety and safety.level != RiskLevel.SAFE:
        if safety.level == RiskLevel.HIGH_RISK:
            warning_text = Text()
            warning_text.append(" DANGER ", style=COLORS["danger"])
            warning_text.append(" High-risk command detected!\n", style=COLORS["error"])
            for reason in safety.reasons:
                warning_text.append(f"  {reason}\n", style=COLORS["warning"])
            console.print(Panel(warning_text, border_style="red"))
        else:
            warning_text = Text()
            warning_text.append(" NOTE ", style="bold black on yellow")
            warning_text.append(" This command may modify files\n", style=COLORS["warning"])
            for reason in safety.reasons:
                warning_text.append(f"  {reason}\n", style=COLORS["dim"])
            console.print(Panel(warning_text, border_style="yellow"))

    console.print(Panel(
        Text(cmd, style=COLORS["command"]),
        title="[green]Suggested Command[/green]",
        border_style="green",
    ))


def show_action_prompt(requires_confirmation: bool = False) -> None:
    """Display the action prompt."""
    console.print()
    if requires_confirmation:
        console.print(
            "[dim]Press:[/dim] [bold]y[/bold] = Confirm Execute  |  "
            "[bold]c[/bold] = Copy  |  [bold]r[/bold] = Regenerate  |  "
            "[bold]q[/bold] = Quit"
        )
    else:
        console.print(
            "[dim]Press:[/dim] [bold]Enter[/bold] = Execute  |  "
            "[bold]c[/bold] = Copy  |  [bold]r[/bold] = Regenerate  |  "
            "[bold]q[/bold] = Quit"
        )
    console.print()


def show_analysis_streaming(live: Live, content: str) -> None:
    """Update the live display with streaming analysis content."""
    # Parse and colorize the content
    styled_content = colorize_analysis(content)
    live.update(Panel(
        styled_content,
        title="[cyan]VibeFix[/cyan]",
        border_style="cyan",
    ))


def colorize_analysis(content: str) -> Text:
    """
    Colorize analysis content based on sections.
    - [Reason/原因] -> yellow
    - [Command/命令] -> bold cyan
    - [Explanation/解释] -> dim gray
    """
    text = Text()

    # Split into lines for processing
    lines = content.split("\n")
    current_section = None

    for line in lines:
        line_lower = line.lower()

        # Detect section headers
        if any(kw in line_lower for kw in ["reason", "原因", "diagnosis", "诊断", "cause", "问题"]):
            current_section = "reason"
            text.append(line + "\n", style=COLORS["reason"])
        elif any(kw in line_lower for kw in ["command", "命令", "fix", "修复", "solution", "解决"]):
            current_section = "command"
            text.append(line + "\n", style=COLORS["command"])
        elif any(kw in line_lower for kw in ["explanation", "解释", "note", "注意", "说明"]):
            current_section = "explanation"
            text.append(line + "\n", style=COLORS["explanation"])
        elif line.strip().startswith("```"):
            # Code block - use command style
            text.append(line + "\n", style=COLORS["command"])
        else:
            # Apply current section's style
            if current_section == "reason":
                text.append(line + "\n", style=COLORS["reason"])
            elif current_section == "command":
                text.append(line + "\n", style=COLORS["command"])
            elif current_section == "explanation":
                text.append(line + "\n", style=COLORS["explanation"])
            else:
                text.append(line + "\n")

    return text


def show_command_generating() -> Panel:
    """Return a panel for the generating state."""
    return Panel(
        Markdown("*Generating...*"),
        title="[green]Command[/green]",
        border_style="green",
    )


def show_command_result(cmd: str) -> Panel:
    """Return a panel with the generated command."""
    return Panel(
        Text(cmd.strip(), style=COLORS["command"]),
        title="[green]Command[/green]",
        border_style="green",
    )


def show_analyzing() -> Panel:
    """Return a panel for the analyzing state."""
    return Panel(
        Markdown("*Analyzing...*"),
        title="[cyan]VibeFix[/cyan]",
        border_style="cyan",
    )


def show_executing(cmd: str) -> None:
    """Show that a command is being executed."""
    console.print()
    console.print(f"[dim]$ {cmd}[/dim]")
    console.print()


def show_success(message: str) -> None:
    """Display a success message."""
    console.print(f"[{COLORS['success']}]{message}[/{COLORS['success']}]")


def show_error(message: str) -> None:
    """Display an error message."""
    console.print(f"[{COLORS['error']}]{message}[/{COLORS['error']}]")


def show_warning(message: str) -> None:
    """Display a warning message."""
    console.print(f"[{COLORS['warning']}]{message}[/{COLORS['warning']}]")


def show_info(message: str) -> None:
    """Display an info message."""
    console.print(f"[{COLORS['info']}]{message}[/{COLORS['info']}]")


def show_dim(message: str) -> None:
    """Display a dimmed message."""
    console.print(f"[{COLORS['dim']}]{message}[/{COLORS['dim']}]")


def show_retry_warning(retry_count: int, previous_suggestion: str) -> None:
    """Display a warning that this is a retry attempt."""
    console.print()
    warning_text = Text()
    warning_text.append(f" RETRY #{retry_count} ", style="bold white on red")
    warning_text.append(" Previous suggestion failed\n", style=COLORS["warning"])
    warning_text.append(f"  Previous: ", style=COLORS["dim"])
    warning_text.append(f"{previous_suggestion[:60]}{'...' if len(previous_suggestion) > 60 else ''}\n",
                       style=COLORS["dim"])
    warning_text.append("  Trying a different approach...", style=COLORS["info"])
    console.print(Panel(warning_text, border_style="red"))


# Thinking progress stages
THINKING_STAGES = [
    ("analyze", "Analyzing error output..."),
    ("scan", "Scanning directory context..."),
    ("history", "Checking command history..."),
    ("platform", "Detecting platform specifics..."),
    ("generate", "Generating fix..."),
]


class ThinkingProgress:
    """A progress display showing AI thinking stages."""

    def __init__(self):
        self.current_stage = 0
        self.progress = Progress(
            SpinnerColumn(),
            TextColumn("[bold cyan]{task.description}"),
            BarColumn(bar_width=20),
            TextColumn("[dim]{task.fields[status]}"),
            console=console,
            transient=True,
        )
        self.task_id = None

    def start(self) -> None:
        """Start the progress display."""
        self.progress.start()
        self.task_id = self.progress.add_task(
            THINKING_STAGES[0][1],
            total=len(THINKING_STAGES),
            status="[1/5]"
        )

    def advance(self) -> None:
        """Advance to the next stage."""
        self.current_stage += 1
        if self.current_stage < len(THINKING_STAGES):
            stage_name, description = THINKING_STAGES[self.current_stage]
            self.progress.update(
                self.task_id,
                description=description,
                completed=self.current_stage,
                status=f"[{self.current_stage + 1}/{len(THINKING_STAGES)}]"
            )

    def complete(self) -> None:
        """Mark progress as complete."""
        self.progress.update(
            self.task_id,
            description="Analysis complete!",
            completed=len(THINKING_STAGES),
            status="[done]"
        )
        time.sleep(0.2)  # Brief pause to show completion
        self.progress.stop()

    def stop(self) -> None:
        """Stop the progress display."""
        self.progress.stop()


@contextmanager
def thinking_progress():
    """Context manager for showing thinking progress."""
    progress = ThinkingProgress()
    progress.start()
    try:
        yield progress
    finally:
        progress.stop()


def show_thinking_step(step: str) -> None:
    """Show a single thinking step."""
    console.print(f"  [dim]>[/dim] [cyan]{step}[/cyan]")
