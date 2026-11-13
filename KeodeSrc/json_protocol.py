import os
import re
import json

PLACEHOLDER_REGEX = re.compile(r"\{([a-zA-Z0-9_]+)(?::([^}]+))?\}")

def parse_response(raw_text):
    if not raw_text or not isinstance(raw_text, str):
        return None
    cleaned = raw_text.strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned[7:]
    elif cleaned.startswith("```"):
        cleaned = cleaned[3:]
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]
    cleaned = cleaned.strip()
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return normalize_payload(data)
    except Exception:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            try:
                data = json.loads(match.group(0))
                if isinstance(data, dict):
                    return normalize_payload(data)
            except Exception:
                pass
    return None

def normalize_payload(data):
    reply = data.get("reply")
    if reply is not None:
        reply = str(reply)
    actions = data.get("actions", [])
    if not isinstance(actions, list):
        actions = []
    split = data.get("split", [])
    if not isinstance(split, list):
        split = []
    typing_ms = data.get("typing_ms", 1500)
    mood = data.get("mood", "neutral")
    energy_delta = data.get("energy_delta", 0)
    trust_delta = data.get("trust_delta", {})
    intimacy_delta = data.get("intimacy_delta", {})
    diary_note = data.get("diary_note")
    
    if reply:
        clean_reply, extracted_actions = expand_placeholders(reply)
        reply = clean_reply if clean_reply else None
        actions.extend(extracted_actions)
        
    return {
        "reply": reply,
        "actions": actions,
        "split": split,
        "typing_ms": typing_ms,
        "mood": mood,
        "energy_delta": energy_delta,
        "trust_delta": trust_delta if isinstance(trust_delta, dict) else {},
        "intimacy_delta": intimacy_delta if isinstance(intimacy_delta, dict) else {},
        "diary_note": diary_note
    }

def expand_placeholders(text):
    actions = []
    def replacer(match):
        tag = match.group(1)
        args_str = match.group(2) or ""
        parts = [p.strip() for p in args_str.split("|")]
        
        if tag == "block":
            uid = int(parts[0]) if parts and parts[0].isdigit() else 0
            reason = parts[1] if len(parts) > 1 else ""
            actions.append({"tool": "blockuser", "args": {"user_id": uid, "reason": reason}})
            return ""
        elif tag == "web":
            actions.append({"tool": "web_search", "args": {"query": args_str}})
            return ""
        elif tag == "open":
            actions.append({"tool": "browser_open", "args": {"url": args_str}})
            return ""
        elif tag == "click":
            actions.append({"tool": "browser_click", "args": {"selector": args_str}})
            return ""
        elif tag == "type":
            selector = parts[0] if parts else ""
            txt = parts[1] if len(parts) > 1 else ""
            actions.append({"tool": "browser_type", "args": {"selector": selector, "text": txt}})
            return ""
        elif tag == "send":
            cid = int(parts[0]) if parts and parts[0].lstrip("-").isdigit() else 0
            txt = parts[1] if len(parts) > 1 else ""
            actions.append({"tool": "send_message", "args": {"chat_id": cid, "text": txt}})
            return ""
        elif tag == "react":
            cid = int(parts[0]) if parts and parts[0].lstrip("-").isdigit() else 0
            mid = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
            emoji = parts[2] if len(parts) > 2 else "👍"
            actions.append({"tool": "react", "args": {"chat_id": cid, "msg_id": mid, "emoji": emoji}})
            return ""
        elif tag == "read":
            cid = int(parts[0]) if parts and parts[0].lstrip("-").isdigit() else 0
            lim = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 50
            actions.append({"tool": "read_chat", "args": {"chat_id": cid, "limit": lim}})
            return ""
        elif tag == "join":
            actions.append({"tool": "join_group", "args": {"link": args_str}})
            return ""
        elif tag == "off":
            dur = int(args_str) if args_str.isdigit() else 600
            actions.append({"tool": "go_offline", "args": {"duration_s": dur}})
            return ""
        elif tag == "sleep":
            hrs = float(args_str) if args_str.replace(".", "", 1).isdigit() else 6.0
            actions.append({"tool": "start_sleep", "args": {"hours": hrs}})
            return ""
        elif tag == "diary":
            actions.append({"tool": "diary_write", "args": {"text": args_str}})
            return ""
        elif tag == "shell":
            actions.append({"tool": "run_shell", "args": {"cmd": args_str}})
            return ""
        elif tag == "fs_read":
            actions.append({"tool": "fs_read", "args": {"path": args_str}})
            return ""
        elif tag == "fs_write":
            path = parts[0] if parts else ""
            cnt = parts[1] if len(parts) > 1 else ""
            actions.append({"tool": "fs_write", "args": {"path": path, "content": cnt}})
            return ""
        elif tag == "fs_ls":
            actions.append({"tool": "fs_ls", "args": {"path": args_str}})
            return ""
        elif tag == "status":
            actions.append({"tool": "system_status", "args": {}})
            return ""
        elif tag == "selfmod":
            actions.append({"tool": "selfmod_propose", "args": {"patch": args_str}})
            return ""
        return match.group(0)

    cleaned_text = PLACEHOLDER_REGEX.sub(replacer, text).strip()
    return cleaned_text, actions

def validate_action(action, tools_def, is_owner_user=False, is_group=False):
    if not isinstance(action, dict):
        return False, "invalid action format"
    tool_name = action.get("tool")
    if not tool_name or tool_name not in tools_def:
        return False, f"unknown tool: {tool_name}"
    definition = tools_def[tool_name]
    if definition.get("owner_only", False):
        if not is_owner_user or is_group:
            return False, f"permission denied for tool: {tool_name}"
    args = action.get("args", {})
    if not isinstance(args, dict):
        return False, "args must be a dictionary"
    for req in definition.get("required", []):
        if req not in args:
            return False, f"missing required argument '{req}' for tool '{tool_name}'"
    return True, "ok"
