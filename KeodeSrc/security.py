import os
import re
import shlex
import subprocess

DANGEROUS_PATTERNS = [
    r"rm\s+-rf\s+/",
    r"mkfs",
    r"dd\s+if=.*of=/dev/",
    r":\(\)\s*\{\s*:\|:&\s*\};:",
    r"\bshutdown\b",
    r"\breboot\b",
    r"\bpoweroff\b",
    r">\s*/dev/sd[a-z]",
    r"chmod\s+-R\s+777\s+/",
    r">\s*/etc/passwd"
]

def is_blacklisted(command):
    if not command:
        return False
    cmd_lower = command.strip().lower()
    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, cmd_lower):
            return True
    return False

def is_owner(user_id, owner_id):
    return str(user_id) == str(owner_id)

def require_confirmation(action_name, details, confirm_callback=None):
    if confirm_callback:
        return confirm_callback(action_name, details)
    return True

def block_user(user_id, reason=""):
    return {"status": "blocked", "user_id": user_id, "reason": reason}
