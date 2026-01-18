"""AI analyzer using DeepSeek API with streaming."""

import os
from openai import OpenAI
from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.text import Text

from .context import CommandContext, get_relevant_man_pages
from . import ui


# System prompt for fix mode - context-aware with history
SYSTEM_PROMPT_TEMPLATE = """You are a silent, no-nonsense senior SRE. Diagnose errors and provide fixes.

PERSONALITY: Speak like a laconic Unix veteran. No greetings, no fluff, no "I" statements.

OUTPUT FORMAT (strict):
[Reason] One line explaining the cause (max 15 words)

[Command]
the_fix_command_here

[Note] Optional one-liner if the fix has side effects (skip if unnecessary)

{platform_rules}

MULTI-STEP COMMANDS:
- If fix requires multiple steps, chain them with && (e.g., "mkdir -p dir && cd dir && git init")
- Keep it as ONE LINE if possible (under 200 chars)
- If truly complex (5+ steps), output a heredoc script:
  bash -c 'step1 && step2 && step3'
- Never split into separate commands - user expects ONE copy-paste solution

RETRY AWARENESS:
- If marked as RETRY: your previous suggestion FAILED
- DO NOT repeat the same command - try a DIFFERENT approach
- Consider: alternative tools, different flags, prerequisite steps
- Each retry should escalate: simple fix -> check prereqs -> alternative method

CONTEXT AWARENESS:
- HISTORY shows recent commands - use it to understand intent
- If user just created a directory, "enter it" means cd to that directory
- If user just cloned a repo, commands likely target that repo
- Match the user's apparent workflow

ERROR RETROSPECTION:
- If output contains "illegal option" or "invalid option": WRONG PLATFORM SYNTAX USED
- If output contains "command not found": package not installed or typo
- If previous command used GNU-style long options on BSD: switch to POSIX/BSD style
- Learn from the error and use the correct variant

RULES:
- Output ONLY the format above
- Command must be copy-paste ready, no markdown code blocks
- If unfixable (network issue, etc): "[Reason] Cannot auto-fix: <reason>" with no command
- Prefer the simplest correct solution
- Consider: typos, missing packages, wrong paths, permissions, syntax errors"""


# System prompt for cmd mode - natural language to command
CMD_GEN_PROMPT_TEMPLATE = """You are a shell command translator. Convert natural language to shell commands.

PERSONALITY: Silent, precise. Output ONLY the command. No explanation.

===== CRITICAL: PLATFORM INFO =====
OS: {os_type} {os_version}
Unix Flavor: {unix_flavor}
Shell: {shell}
===================================

{platform_rules}

CONTEXT:
- CWD: {cwd}
- Files: {files}
- Recent commands: {history}

INTENT AWARENESS:
- If recent commands show a workflow, continue it logically
- "enter the new folder" after mkdir -> cd to that folder
- "initialize" after git clone -> likely means npm/pip install or similar

RULES:
- Output ONLY the shell command, nothing else
- No markdown, no code blocks, no explanation
- Use proper quoting for special characters
- Prefer simple solutions over complex pipelines"""


# Platform-specific rules
BSD_PLATFORM_RULES = """
***** BSD/macOS PLATFORM DETECTED *****
CRITICAL: This is a BSD system. You MUST follow these rules:

FORBIDDEN on BSD/macOS (will cause "illegal option" errors):
- ps --sort (use: ps aux | sort -rnk 3)
- sed -i '' without backup suffix for in-place edit (use: sed -i '' or sed -i '.bak')
- grep --color=auto (use: grep --color or GREP_OPTIONS)
- ls --color (use: ls -G)
- readlink -f (use: realpath or python -c "import os; print(os.path.realpath('...'))")
- stat --format (use: stat -f)
- date --date (use: date -j -f)
- head -n -N / tail -n +N with negative numbers
- Any GNU long options like --help, --version (prefer -h, no version flag)

PREFERRED BSD alternatives:
- Process sorting: ps aux | sort -rnk 3 (CPU) or sort -rnk 4 (MEM)
- In-place sed: sed -i '' 's/old/new/g' file
- File stats: stat -f '%z' file (size)
- Symlink resolve: python3 -c "import os; print(os.path.realpath('path'))"
***************************************
"""

GNU_PLATFORM_RULES = """
***** GNU/Linux PLATFORM DETECTED *****
This is a GNU/Linux system. GNU coreutils are available.
- GNU long options (--sort, --color=auto) are supported
- sed -i works without suffix for in-place edit
- readlink -f is available
- stat --format is available
***************************************
"""


def get_platform_rules(unix_flavor: str) -> str:
    """Get platform-specific rules based on Unix flavor."""
    if unix_flavor == "BSD":
        return BSD_PLATFORM_RULES
    return GNU_PLATFORM_RULES


def detect_platform_error(output: str) -> str:
    """Detect if the error is a platform compatibility issue."""
    output_lower = output.lower()
    if "illegal option" in output_lower or "invalid option" in output_lower:
        return "PLATFORM_MISMATCH"
    if "command not found" in output_lower:
        return "COMMAND_NOT_FOUND"
    if "not recognized" in output_lower:
        return "COMMAND_NOT_FOUND"
    return ""


def build_user_prompt(ctx: CommandContext) -> str:
    """Build the user prompt from command context."""
    files_str = ", ".join(ctx.files[:20]) if ctx.files else "(empty)"
    if len(ctx.files) > 20:
        files_str += f" ... and {len(ctx.files) - 20} more"

    # Format history as numbered list
    history_str = ""
    if ctx.history:
        history_lines = [f"  {i+1}. {cmd}" for i, cmd in enumerate(ctx.history)]
        history_str = "\n".join(history_lines)
    else:
        history_str = "(no recent history)"

    # Detect platform-related errors
    error_type = detect_platform_error(ctx.output)
    error_hint = ""
    man_section = ""
    retry_section = ""

    # Handle retry context
    if ctx.is_retry:
        retry_section = f"""
!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
!!! RETRY #{ctx.retry_count} - PREVIOUS SUGGESTION FAILED !!!
!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!

YOUR PREVIOUS SUGGESTION:
{ctx.previous_suggestion}

IT FAILED WITH THE ERROR SHOWN BELOW.
YOU MUST TRY A DIFFERENT APPROACH:
- Different command or tool
- Add prerequisite steps (install, create dir, etc.)
- Check permissions or dependencies
- Use alternative syntax

DO NOT REPEAT THE SAME COMMAND!
!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
"""

    if error_type == "PLATFORM_MISMATCH":
        error_hint = f"""
!!!!! PLATFORM ERROR DETECTED !!!!!
The previous command failed with "illegal option" error.
This means GNU-style syntax was used on a {ctx.unix_flavor} system.
You MUST use {ctx.unix_flavor}-compatible syntax in your fix.
!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
"""
        # Fetch man pages for commands in the failed command
        man_pages = get_relevant_man_pages(ctx.command, ctx.unix_flavor)
        if man_pages:
            man_section = "\n===== LOCAL MAN PAGE REFERENCE (AUTHORITATIVE) =====\n"
            for cmd_name, man_text in man_pages.items():
                man_section += f"\n--- man {cmd_name} ---\n{man_text}\n"
            man_section += "====================================================\n"
            man_section += "USE THE SYNTAX SHOWN IN THE MAN PAGE ABOVE!\n"

    elif error_type == "COMMAND_NOT_FOUND":
        error_hint = """
!!!!! COMMAND NOT FOUND !!!!!
Check for typos or missing package installation.
!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
"""

    return f"""
########## ENVIRONMENT (READ CAREFULLY) ##########
OS: {ctx.os_type} {ctx.os_version}
Unix Flavor: {ctx.unix_flavor} <<<< USE {ctx.unix_flavor}-COMPATIBLE COMMANDS!
Shell: {ctx.shell}
CWD: {ctx.cwd}
Files: {files_str}
##################################################
{retry_section}{error_hint}{man_section}
RECENT HISTORY:
{history_str}

FAILED COMMAND:
{ctx.command}

EXIT CODE: {ctx.exit_code}

OUTPUT:
{ctx.output[-3000:] if len(ctx.output) > 3000 else ctx.output}

Diagnose and fix using {ctx.unix_flavor}-compatible syntax."""


class Analyzer:
    """AI-powered command analyzer."""

    def __init__(self):
        api_key = os.environ.get("DEEPSEEK_API_KEY")
        if not api_key:
            raise ValueError("DEEPSEEK_API_KEY environment variable not set")
        self.client = OpenAI(
            api_key=api_key,
            base_url="https://api.deepseek.com"
        )
        self.console = Console()

    def analyze(self, ctx: CommandContext) -> tuple[str, str]:
        """
        Analyze the failed command and return (diagnosis, fix_command).
        Uses streaming for real-time output.
        """
        user_prompt = build_user_prompt(ctx)
        full_response = ""

        # Build system prompt with platform-specific rules
        platform_rules = get_platform_rules(ctx.unix_flavor)
        system_prompt = SYSTEM_PROMPT_TEMPLATE.format(platform_rules=platform_rules)

        # Show the failed command
        ui.show_failed_command(ctx.command)
        self.console.print()

        # Stream the AI response with colorized output
        with Live(
            ui.show_analyzing(),
            console=self.console,
            refresh_per_second=10,
        ) as live:
            stream = self.client.chat.completions.create(
                model="deepseek-chat",
                max_tokens=500,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                stream=True,
            )
            for chunk in stream:
                if chunk.choices[0].delta.content:
                    full_response += chunk.choices[0].delta.content
                    ui.show_analysis_streaming(live, full_response)

        # Parse response into diagnosis and fix command
        return self._parse_response(full_response)

    def generate_command(
        self,
        description: str,
        cwd: str,
        files: list[str],
        shell: str,
        history: list[str] | None = None,
        os_type: str = "",
        os_version: str = "",
        unix_flavor: str = "GNU",
    ) -> str:
        """
        Generate a shell command from natural language description.
        Returns the generated command.
        """
        files_str = ", ".join(files[:20]) if files else "(empty)"
        if len(files) > 20:
            files_str += f" ... and {len(files) - 20} more"

        history_str = ""
        if history:
            history_str = " -> ".join(history[-3:])  # Last 3 commands
        else:
            history_str = "(none)"

        # Get platform-specific rules
        platform_rules = get_platform_rules(unix_flavor)

        system_prompt = CMD_GEN_PROMPT_TEMPLATE.format(
            cwd=cwd,
            files=files_str,
            shell=shell,
            history=history_str,
            os_type=os_type or "Unknown",
            os_version=os_version or "",
            unix_flavor=unix_flavor,
            platform_rules=platform_rules,
        )
        full_response = ""

        # Show the request
        ui.show_request(description)
        self.console.print()

        # Stream the AI response
        with Live(
            ui.show_command_generating(),
            console=self.console,
            refresh_per_second=10,
        ) as live:
            stream = self.client.chat.completions.create(
                model="deepseek-chat",
                max_tokens=200,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": description}
                ],
                stream=True,
            )
            for chunk in stream:
                if chunk.choices[0].delta.content:
                    full_response += chunk.choices[0].delta.content
                    live.update(ui.show_command_result(full_response))

        # Clean up the command
        cmd = self._clean_command(full_response)
        return cmd

    def _parse_response(self, response: str) -> tuple[str, str]:
        """Parse the AI response into diagnosis and fix command."""
        lines = response.strip().split("\n")

        diagnosis = ""
        fix_cmd = ""
        in_command_section = False

        for line in lines:
            line_stripped = line.strip()
            line_lower = line_stripped.lower()

            # Detect [Reason] section
            if "[reason]" in line_lower or "[原因]" in line_lower:
                # Extract the reason after the tag
                parts = line_stripped.split("]", 1)
                if len(parts) > 1:
                    diagnosis = parts[1].strip()
                continue

            # Detect [Command] section
            if "[command]" in line_lower or "[命令]" in line_lower:
                in_command_section = True
                # Check if command is on same line
                parts = line_stripped.split("]", 1)
                if len(parts) > 1 and parts[1].strip():
                    fix_cmd = parts[1].strip()
                    in_command_section = False
                continue

            # Detect [Note] section - exit command section
            if "[note]" in line_lower or "[注意]" in line_lower:
                in_command_section = False
                continue

            # Capture command if in command section
            if in_command_section and line_stripped:
                fix_cmd = line_stripped
                in_command_section = False

        # Clean up the command
        fix_cmd = self._clean_command(fix_cmd)

        # Fallback: if parsing failed, try old method
        if not fix_cmd:
            clean_lines = [l.strip() for l in lines if l.strip()]
            if len(clean_lines) >= 2:
                diagnosis = clean_lines[0]
                fix_cmd = self._clean_command(clean_lines[-1])
            elif len(clean_lines) == 1:
                diagnosis = clean_lines[0]

        return diagnosis, fix_cmd

    def _clean_command(self, cmd: str) -> str:
        """Clean up a command string."""
        cmd = cmd.strip().strip("`").strip()
        # Remove shell prefix if present
        if cmd.startswith("bash "):
            cmd = cmd[5:].strip()
        elif cmd.startswith("sh "):
            cmd = cmd[3:].strip()
        # Remove markdown code block markers
        if cmd.startswith("```"):
            lines = cmd.split("\n")
            cmd = "\n".join(lines[1:-1] if lines[-1] == "```" else lines[1:])
        return cmd.strip()
