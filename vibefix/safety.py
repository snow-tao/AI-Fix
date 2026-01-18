"""Safety checker for dangerous commands."""

import re
from dataclasses import dataclass
from enum import Enum


class RiskLevel(Enum):
    """Risk level classification for commands."""
    SAFE = "safe"
    WARNING = "warning"
    HIGH_RISK = "high_risk"


@dataclass
class SafetyCheck:
    """Result of a safety check."""
    level: RiskLevel
    reasons: list[str]
    requires_confirmation: bool


# High-risk patterns that require explicit confirmation
HIGH_RISK_PATTERNS: list[tuple[str, str]] = [
    (r"\brm\s+(-[a-zA-Z]*r[a-zA-Z]*\s+|.*-[a-zA-Z]*f[a-zA-Z]*)", "Recursive/force file deletion"),
    (r"\brm\s+-[a-zA-Z]*\s+[/*]", "Deleting from root or all files"),
    (r"\brm\s+\*", "Wildcard deletion"),
    (r">\s*/dev/sd[a-z]", "Writing to disk device"),
    (r":\s*>\s*\S+", "Truncating file to zero"),
    (r">\s*/etc/", "Overwriting system config"),
    (r"\bchmod\s+777\b", "Setting world-writable permissions"),
    (r"\bchmod\s+-R\s+777\b", "Recursive world-writable permissions"),
    (r"\bchown\s+-R\s+", "Recursive ownership change"),
    (r"\bmkfs\.", "Formatting filesystem"),
    (r"\bdd\s+", "Low-level disk operation"),
    (r">\s*/dev/null\s+2>&1\s*&", "Backgrounding with output suppression"),
    (r"\bsudo\s+rm\b", "Privileged deletion"),
    (r"\|\s*sh\b", "Piping to shell"),
    (r"\|\s*bash\b", "Piping to bash"),
    (r"curl\s+.*\|\s*(sh|bash)", "Downloading and executing script"),
    (r"wget\s+.*\|\s*(sh|bash)", "Downloading and executing script"),
    (r"\bkill\s+-9\s+-1\b", "Killing all user processes"),
    (r"\bshutdown\b", "System shutdown"),
    (r"\breboot\b", "System reboot"),
    (r"\binit\s+0\b", "System halt"),
]

# Warning patterns - not high-risk but worth noting
WARNING_PATTERNS: list[tuple[str, str]] = [
    (r"\brm\s+", "File deletion"),
    (r"\bmv\s+", "File move/rename"),
    (r">\s+\S+", "File overwrite"),
    (r">>\s+\S+", "File append"),
    (r"\bchmod\s+", "Permission change"),
    (r"\bchown\s+", "Ownership change"),
    (r"\bsudo\s+", "Privileged execution"),
    (r"\bsystemctl\s+(stop|restart|disable)", "Service control"),
    (r"\blaunchctl\s+(unload|stop)", "macOS service control"),
    (r"\bgit\s+push\s+.*--force", "Force push"),
    (r"\bgit\s+reset\s+--hard", "Hard reset"),
    (r"\bdocker\s+(rm|rmi|prune)", "Docker resource removal"),
    (r"\bkubectl\s+delete\b", "Kubernetes resource deletion"),
]


def check_command_safety(command: str) -> SafetyCheck:
    """
    Check a command for potential safety issues.

    Returns a SafetyCheck with:
    - level: SAFE, WARNING, or HIGH_RISK
    - reasons: List of detected risk factors
    - requires_confirmation: True if user must explicitly confirm
    """
    reasons: list[str] = []
    max_level = RiskLevel.SAFE

    # Check high-risk patterns first
    for pattern, reason in HIGH_RISK_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            reasons.append(f"[HIGH] {reason}")
            max_level = RiskLevel.HIGH_RISK

    # If already high-risk, skip warning checks (we know it's dangerous)
    if max_level != RiskLevel.HIGH_RISK:
        for pattern, reason in WARNING_PATTERNS:
            if re.search(pattern, command, re.IGNORECASE):
                # Don't duplicate if already in high-risk
                if not any(reason in r for r in reasons):
                    reasons.append(f"[WARN] {reason}")
                    if max_level == RiskLevel.SAFE:
                        max_level = RiskLevel.WARNING

    return SafetyCheck(
        level=max_level,
        reasons=reasons,
        requires_confirmation=(max_level == RiskLevel.HIGH_RISK),
    )
