#!/bin/bash
# VibeFix Shell Integration
# Add this to your ~/.zshrc or ~/.bashrc:
#   source /path/to/vibefix.sh

# ============================================================
# CONFIGURATION
# ============================================================
VIBEFIX_DIR="/tmp/vibefix"
VIBEFIX_CMD_FILE="$VIBEFIX_DIR/last_cmd"
VIBEFIX_OUTPUT_FILE="$VIBEFIX_DIR/last_output"
VIBEFIX_EXIT_CODE_FILE="$VIBEFIX_DIR/last_exit_code"
VIBEFIX_HISTORY_FILE="$VIBEFIX_DIR/last_history"

# Ensure directory exists
mkdir -p "$VIBEFIX_DIR"

# ============================================================
# CORE FUNCTIONS
# ============================================================

# Capture recent history for context-aware suggestions
__vibefix_save_history() {
    if [[ -n "$ZSH_VERSION" ]]; then
        # ZSH: use fc to get recent commands
        fc -ln -5 2>/dev/null | sed 's/^[[:space:]]*//' > "$VIBEFIX_HISTORY_FILE"
    elif [[ -n "$BASH_VERSION" ]]; then
        # BASH: use history command
        history 5 | sed 's/^[[:space:]]*[0-9]*[[:space:]]*//' > "$VIBEFIX_HISTORY_FILE"
    fi
}

# Save the command before execution
__vibefix_preexec() {
    # $1 is the command being executed
    export __VIBEFIX_CURRENT_CMD="$1"
}

# Save exit code and output after execution
__vibefix_precmd() {
    local last_exit_code=$?

    # Skip if no command was recorded
    [[ -z "$__VIBEFIX_CURRENT_CMD" ]] && return

    # Only save if the command failed
    if [[ $last_exit_code -ne 0 ]]; then
        echo "$__VIBEFIX_CURRENT_CMD" > "$VIBEFIX_CMD_FILE"
        echo "$last_exit_code" > "$VIBEFIX_EXIT_CODE_FILE"
        # Save history for context
        __vibefix_save_history
    fi

    unset __VIBEFIX_CURRENT_CMD
}

# VibeFix installation path
VIBEFIX_HOME="${VIBEFIX_HOME:-/Users/shangjin/Custom-tools/AI-Fix}"
VIBEFIX_BIN="$VIBEFIX_HOME/venv/bin/vibefix"

# The main fix command
fix() {
    if [[ ! -x "$VIBEFIX_BIN" ]]; then
        echo "Error: vibefix not found at $VIBEFIX_BIN"
        echo "Run: cd $VIBEFIX_HOME && source venv/bin/activate && pip install -e ."
        return 1
    fi

    # Save current history before calling vibefix
    __vibefix_save_history

    "$VIBEFIX_BIN" "$@"
}

# Smart command wrapper that captures output
# Usage: try <command>
# This captures both stdout and stderr for better AI analysis
try() {
    local cmd="$*"
    local output
    local exit_code

    mkdir -p "$VIBEFIX_DIR"

    # Save the command
    echo "$cmd" > "$VIBEFIX_CMD_FILE"

    # Execute and capture output (both stdout and stderr)
    output=$(eval "$cmd" 2>&1)
    exit_code=$?

    # Display output to user
    echo "$output"

    # Save for vibefix if failed
    if [[ $exit_code -ne 0 ]]; then
        echo "$output" > "$VIBEFIX_OUTPUT_FILE"
        echo "$exit_code" > "$VIBEFIX_EXIT_CODE_FILE"
        __vibefix_save_history
    fi

    return $exit_code
}

# ============================================================
# SHELL-SPECIFIC INTEGRATION
# ============================================================

if [[ -n "$ZSH_VERSION" ]]; then
    # ZSH: Use hook functions
    autoload -Uz add-zsh-hook
    add-zsh-hook preexec __vibefix_preexec
    add-zsh-hook precmd __vibefix_precmd

elif [[ -n "$BASH_VERSION" ]]; then
    # BASH: Use DEBUG trap and PROMPT_COMMAND
    __vibefix_bash_preexec() {
        # Avoid capturing the PROMPT_COMMAND itself
        [[ "$BASH_COMMAND" == "$PROMPT_COMMAND" ]] && return
        __VIBEFIX_CURRENT_CMD="$BASH_COMMAND"
    }

    trap '__vibefix_bash_preexec' DEBUG

    # Append to PROMPT_COMMAND
    PROMPT_COMMAND="__vibefix_precmd${PROMPT_COMMAND:+;$PROMPT_COMMAND}"
fi

# ============================================================
# NATURAL LANGUAGE TO COMMAND
# ============================================================

# Usage: cmd '搜索log结尾文件中包含abc的行'
cmd() {
    if [[ -z "$1" ]]; then
        echo "Usage: cmd '<description>'"
        echo "Example: cmd '搜索log结尾文件中包含abc的行'"
        return 1
    fi

    # Save current history for context
    __vibefix_save_history

    "$VIBEFIX_BIN" --cmd "$@"
}

# ============================================================
# CONVENIENCE ALIASES
# ============================================================

# Alias for quick access
alias f='fix'
alias vf='vibefix'
alias c='cmd'

echo "VibeFix loaded. Commands: fix | cmd '<description>' | try <command>"
echo "  fix  - Diagnose and fix the last failed command"
echo "  cmd  - Convert natural language to shell command"
echo "  try  - Run a command and capture output for fix"
