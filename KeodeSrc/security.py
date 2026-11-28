import os
import re
import json
import asyncio
import subprocess
from pathlib import Path
from utils import load_json, log, mask_api_key, SRC, ROOT

BLACKLIST_FILE = ROOT / "Memory" / "blacklist.json"
IGNORE_FILE = ROOT / "Memory" / "ignore_until.json"
CONFIRM_QUEUE = asyncio.Queue()

DEFAULT_BLACKLIST = []


def _load(path, default):
    data = load_json(path, None)
    return default if data is None else data


def get_blacklist(settings=None):
    from_cfg = ((settings or {}).get("blacklist") or [])
    from_file = _load(BLACKLIST_FILE, DEFAULT_BLACKLIST)
    merged = set(int(x) for x in from_cfg if str(x).lstrip("-").isdigit())
    merged.update(int(x) for x in from_file if str(x).lstrip("-").isdigit())
    return merged


def is_blacklisted(user_id, settings=None):
    if user_id is None:
        return False
    return int(user_id) in get_blacklist(settings)


def add_blacklist(user_id):
    cur = _load(BLACKLIST_FILE, DEFAULT_BLACKLIST)
    if int(user_id) not in cur:
        cur.append(int(user_id))
        from utils import save_json
        save_json(BLACKLIST_FILE, cur)
    log("INFO", f"blacklist add {user_id}", "SEC")
    return True


def remove_blacklist(user_id):
    cur = _load(BLACKLIST_FILE, DEFAULT_BLACKLIST)
    if int(user_id) in cur:
        cur.remove(int(user_id))
        from utils import save_json
        save_json(BLACKLIST_FILE, cur)
    return True


def ignore_until_map():
    return _load(IGNORE_FILE, {})


def ignore_user(user_id, minutes=30, reason=""):
    from utils import now_ts, save_json
    until = now_ts() + int(minutes) * 60
    data = ignore_until_map()
    data[str(user_id)] = {"until": until, "reason": reason}
    save_json(IGNORE_FILE, data)
    log("INFO", f"ignore user {user_id} for {minutes}min reason={reason}", "SEC")
    return {"ignored": user_id, "until": until}


def is_ignored(user_id):
    from utils import now_ts
    data = ignore_until_map()
    entry = data.get(str(user_id))
    if not entry:
        return False
    if now_ts() >= entry.get("until", 0):
        data.pop(str(user_id), None)
        from utils import save_json
        save_json(IGNORE_FILE, data)
        return False
    return True


DANGEROUS = [
    r"rm\s+(-[a-z]*r[a-z]*f|-[a-z]*f[a-z]*r)\s+/(\s|$)",
    r"\bmkfs(\.\w+)?\b",
    r"\bdd\b[^|;]*of=/dev/(sd|nvme|hd|vd)",
    r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:",
    r"\bshutdown\b",
    r"\bhalt\b",
    r"\bpoweroff\b",
    r"\breboot\b",
    r">\s*/dev/(sd|nvme|hd|vd)",
    r"chmod\s+-R\s+777\s+/(\s|$)",
    r">\s*/etc/(passwd|shadow|sudoers)",
    r"\buserdel\b",
    r"iptables\s+-F",
    r"ufw\s+disable",
    r"\bkill\s+-9\s+1\b",
    r"\bgit\s+push\s+--force\b",
    r"\bfork\s+炸弹",
    r"/etc/sudoers",
    r"curl[^|]*\|\s*(ba)?sh",
    r"wget[^|]*\|\s*(ba)?sh",
]

DANGEROUS_RE = [re.compile(p, re.IGNORECASE) for p in DANGEROUS]

COMMAND_BLACKLIST_PHRASES = [
    "rm -rf /", "mkfs", "dd of=/dev/", ":(){ :|:& };:", "shutdown",
    "reboot", "poweroff", "> /dev/sda", "chmod -R 777 /", "> /etc/passwd",
]


def is_command_blacklisted(cmd, settings=None):
    if not cmd:
        return True
    text = str(cmd)
    cfg_list = ((settings or {}).get("flags") or {})
    for phrase in COMMAND_BLACKLIST_PHRASES:
        if phrase in text.lower():
            return True
    for rx in DANGEROUS_RE:
        if rx.search(text):
            return True
    return False


CONFIRM_TIMEOUT = 120


async def require_confirmation(action, details, settings=None):
    log("WARN", f"confirmation required: {action} | {details}", "SEC")
    print(f"\n[KEODE] подтверди действие: {action}\n        детали: {details}\n        введи да/yes в консоли Main, иначе таймаут {CONFIRM_TIMEOUT}s")
    try:
        answer = await asyncio.wait_for(CONFIRM_QUEUE.get(), timeout=CONFIRM_TIMEOUT)
    except asyncio.TimeoutError:
        log("WARN", f"confirmation timeout: {action}", "SEC")
        return False
    ok = str(answer).strip().lower() in ("да", "yes", "y", "confirm")
    log("INFO", f"confirmation {action} -> {ok}", "SEC")
    return ok


def resolve_confirmation(answer):
    try:
        CONFIRM_QUEUE.put_nowait(answer)
        return True
    except Exception:
        return False


def mask_key(key):
    return mask_api_key(key)


async def block_user(user_id, reason="", settings=None):
    from utils import save_json
    from ipc import request as ipc_request, MAIN_SOCK
    log("INFO", f"block request user={user_id} reason={reason}", "SEC")
    add_blacklist(user_id)
    resp = await ipc_request(MAIN_SOCK, {"type": "block_user", "user_id": int(user_id), "reason": reason}, timeout=5)
    return resp or {"blocked": True, "user_id": user_id, "note": "app offline, blacklist updated"}
