import os
import re
import json
import time
import asyncio
from pathlib import Path

import llm_client
import character
import web_search
import browser_control
import system_control
import security
import selfmod
import reactions
import status
import channel_manager
import sleep_loop

from utils import log, load_json, save_json, now_ts, now_iso, ROOT, mask_api_key, SRC as _SRC_DIR

PROMT_PATH = _SRC_DIR / "PROMT.txt"

TOOL_DISPATCH = {}


def _register_tools():
    TOOL_DISPATCH.clear()
    TOOL_DISPATCH.update({
        "blockuser": security.block_user,
        "web_search": web_search.search,
        "fetch_page": web_search.fetch_page,
        "run_shell": system_control.run_shell,
        "fs_read": system_control.fs_read,
        "fs_write": system_control.fs_write,
        "fs_ls": system_control.fs_ls,
        "system_status": system_control.system_status,
        "browser_open": browser_control.open_url,
        "browser_click": browser_control.click,
        "browser_type": browser_control.type_text,
        "browser_screenshot": browser_control.screenshot,
        "browser_scroll": browser_control.scroll,
        "selfmod_propose": selfmod.propose_patch,
        "selfmod_apply": selfmod.apply_patch,
        "channel_post": channel_manager.post,
        "channel_pin": channel_manager.pin,
        "channel_edit_title": channel_manager.edit_title,
        "channel_delete": channel_manager.delete,
        "react_to_message": reactions.react,
        "ignore_user": security.ignore_user,
    })


_register_tools()


class AIEngine:
    def __init__(self, main, settings, config_path):
        self.main = main
        self.memory = main.memory
        self.settings = settings
        self.config_path = config_path
        self.config = main.config
        self.promt = character.load_promt(PROMT_PATH)
        self.system_extra = self.promt.get("system", "")
        self.tools_def = self.promt.get("tools", {})
        self.openai_tools = character.tools_to_openai(self.tools_def)
        self.last_promt_mtime = 0
        try:
            self.last_promt_mtime = PROMT_PATH.stat().st_mtime
        except Exception:
            pass
        self.turn_locks = {}
        log("INFO", f"AIEngine ready, {len(self.tools_def)} tools from PROMT.txt", "LLM")

    def hot_reload(self):
        try:
            mtime = PROMT_PATH.stat().st_mtime
        except Exception:
            return False
        if mtime > self.last_promt_mtime:
            self.promt = character.load_promt(PROMT_PATH)
            self.system_extra = self.promt.get("system", "")
            self.tools_def = self.promt.get("tools", {})
            self.openai_tools = character.tools_to_openai(self.tools_def)
            self.last_promt_mtime = mtime
            _register_tools()
            log("INFO", f"PROMT.txt hot-reloaded ({len(self.tools_def)} tools)", "LLM")
            return True
        return False

    # ---------- response parsing ----------

    def parse_payload(self, raw):
        if raw is None:
            return None
        content = raw.get("content") if isinstance(raw, dict) else raw
        tool_calls = raw.get("tool_calls") if isinstance(raw, dict) else None
        data = None
        if isinstance(content, str):
            data = self._extract_json(content)
        elif isinstance(content, dict):
            data = content
        if data is None and tool_calls:
            data = {"reply": None, "actions": [], "tool_calls": tool_calls}
        if data is None:
            return None
        reply = data.get("reply")
        if reply is not None:
            reply = str(reply).strip() or None
        actions = []
        for a in (data.get("actions") or []):
            if isinstance(a, dict) and a.get("tool"):
                actions.append({"tool": str(a["tool"]), "args": a.get("args") or {}})
        for tc in (data.get("tool_calls") or []):
            try:
                fn = tc["function"]
                args = fn.get("arguments")
                if isinstance(args, str):
                    args = json.loads(args or "{}")
                actions.append({"tool": fn.get("name"), "args": args or {}})
            except Exception:
                continue
        actions = self._expand_inline_placeholders(reply, actions)
        split = []
        for s in (data.get("split") or []):
            if isinstance(s, (list, tuple)) and s:
                try:
                    split.append((str(s[0]), float(s[1]) if len(s) > 1 else 2.0))
                except Exception:
                    continue
        return {
            "reply": reply,
            "split": split,
            "actions": actions,
            "mood": data.get("mood"),
            "energy_delta": int(data.get("energy_delta") or 0),
            "trust_delta": int(data.get("trust_delta") or 0),
            "intimacy_delta": int(data.get("intimacy_delta") or 0),
            "diary_note": data.get("diary_note"),
            "typing_ms": int(data.get("typing_ms") or 0),
        }

    def _extract_json(self, text):
        from utils import parse_json_loose
        return parse_json_loose(text)

    INLINE = re.compile(r"\{(blockuser|web_search|fetch_page|run_shell|fs_read|fs_write|fs_ls|system_status|"
                        r"browser_open|browser_click|browser_type|browser_screenshot|browser_scroll|"
                        r"selfmod_propose|selfmod_apply|channel_post|channel_pin|channel_edit_title|channel_delete|"
                        r"memory_search|memory_store_fact|diary_read|mood_set|trust_adjust|intimacy_adjust|"
                        r"sleep_until|wake_up|react_to_message|ignore_user)(?::([^}]*))?\}")

    def _expand_inline_placeholders(self, reply, actions):
        if not reply:
            return actions
        out = list(actions)

        def repl(m):
            name = m.group(1)
            raw_args = (m.group(2) or "").strip()
            parts = [p for p in raw_args.split("|")] if raw_args else []
            args = self._map_args(name, parts, raw_args)
            if args is not None:
                out.append({"tool": name, "args": args})
                return ""
            return m.group(0)

        cleaned = self.INLINE.sub(repl, reply)
        if cleaned != reply:
            if isinstance(self, AIEngine):
                pass
            self._last_inline_cleanup = cleaned.strip()
        return out

    def _map_args(self, name, parts, raw):
        def num(v, cast=int):
            try:
                return cast(v)
            except Exception:
                return None

        if name == "blockuser":
            uid = num(parts[0]) if parts else None
            return {"user_id": uid, "reason": parts[1] if len(parts) > 1 else ""} if uid else None
        if name == "web_search":
            return {"query": raw} if raw else None
        if name in ("fetch_page", "browser_open", "sleep_until") and name != "sleep_until":
            return {"url": raw} if raw else None
        if name == "browser_click":
            return {"selector": raw} if raw else None
        if name == "browser_type":
            return {"selector": parts[0], "text": "|".join(parts[1:])} if len(parts) >= 2 else None
        if name == "run_shell":
            return {"cmd": raw} if raw else None
        if name == "fs_read":
            return {"path": raw} if raw else None
        if name == "fs_write":
            return {"path": parts[0], "content": "|".join(parts[1:])} if len(parts) >= 2 else None
        if name == "fs_ls":
            return {"path": raw or "."}
        if name in ("system_status", "wake_up"):
            return {}
        if name == "selfmod_propose":
            return {"patch": raw} if raw else None
        if name == "selfmod_apply":
            return {"patch_path": raw} if raw else None
        if name == "channel_post":
            return {"channel_id": num(parts[0]), "text": "|".join(parts[1:])} if len(parts) >= 2 else None
        if name == "channel_pin":
            return {"channel_id": num(parts[0]), "msg_id": num(parts[1])} if len(parts) >= 2 else None
        if name == "channel_edit_title":
            return {"channel_id": num(parts[0]), "title": "|".join(parts[1:])} if len(parts) >= 2 else None
        if name == "channel_delete":
            return {"channel_id": num(parts[0]), "msg_id": num(parts[1])} if len(parts) >= 2 else None
        if name == "memory_search":
            return {"query": raw} if raw else None
        if name == "memory_store_fact":
            return {"user_id": num(parts[0]), "fact": "|".join(parts[1:])} if len(parts) >= 2 else None
        if name == "diary_read":
            return {"date": raw or None}
        if name == "mood_set":
            return {"mood": parts[0], "reason": parts[1] if len(parts) > 1 else ""} if parts else None
        if name in ("trust_adjust", "intimacy_adjust"):
            if len(parts) >= 2:
                uid, d = num(parts[0]), num(parts[1])
                if uid and d is not None:
                    return {"user_id": uid, "delta": d, "reason": parts[2] if len(parts) > 2 else ""}
            return None
        if name == "sleep_until":
            h = num(raw, float)
            return {"hours": h} if h else {"until": raw}
        if name == "react_to_message":
            if len(parts) >= 2:
                return {"chat_id": num(parts[0]), "msg_id": num(parts[1]), "emoji": parts[2] if len(parts) > 2 else "👍"}
            return None
        if name == "ignore_user":
            uid = num(parts[0]) if parts else None
            if not uid:
                return None
            return {"user_id": uid, "minutes": num(parts[1]) or 30, "reason": parts[2] if len(parts) > 2 else ""}
        return None

    # ---------- context building ----------

    async def build_messages(self, *, chat_id, user_id, username, text, is_owner, is_group,
                             mode="reply", extra_hint=""):
        cfg = self.main.config
        mem = self.memory
        history = mem.get_recent(chat_id, limit=24)
        recalled = mem.search_messages(text or "", chat_id=None, limit=8) if text else []
        facts = mem.get_facts(user_id, limit=8)
        fewshot = mem.get_fewshot(text or "", k=5)
        working = mem.get_working_memory()
        sleeping = sleep_loop.is_sleeping(cfg, self.settings)
        trust = (cfg.get("trust") or {}).get(str(user_id), 50 if is_owner else 35)
        intimacy = (cfg.get("intimacy") or {}).get(str(user_id), 20 if is_owner else 5)

        recalled_block = ""
        if recalled:
            lines = ["ПОМНИШЬ ИЗ ПРОШЛОГО (релевантные фрагменты переписки):"]
            for r in recalled:
                who = "я" if r.get("is_from_me") else (r.get("username") or "человек")
                lines.append(f"- [{who}] {str(r.get('text', ''))[:160]}")
            recalled_block = "\n".join(lines)

        sys_prompt = character.build_prompt(
            cfg, self.settings, self.tools_def,
            mood=cfg.get("mood"), trust=trust, intimacy=intimacy,
            is_owner=is_owner, is_group=is_group, sleeping=sleeping,
            working_memory=working, fewshot=fewshot,
            facts=[f["fact"] for f in facts],
            history=history + ([{"username": username, "text": text, "is_from_me": False}] if text else []),
            chat_id=chat_id,
        )
        if self.system_extra:
            sys_prompt += "\n\n" + self.system_extra
        if extra_hint:
            sys_prompt += "\n\n" + extra_hint
        if recalled_block:
            sys_prompt += "\n\n" + recalled_block

        messages = [{"role": "system", "content": sys_prompt}]
        turn = []
        for m in history[-12:]:
            who = "Кеоде" if m.get("is_from_me") else (m.get("username") or f"user {m.get('user_id')}")
            turn.append(f"{who}: {m.get('text', '')}")
        if text:
            turn.append(f"{username or 'человек'}: {text}")
        if turn:
            messages.append({"role": "user", "content": "\n".join(turn[-14:])})
        return messages

    # ---------- main entry ----------

    async def respond(self, *, chat_id, user_id, username, text, is_owner, is_group):
        lock = self.turn_locks.setdefault(chat_id, asyncio.Lock())
        async with lock:
            return await self._respond_inner(chat_id=chat_id, user_id=user_id, username=username,
                                             text=text, is_owner=is_owner, is_group=is_group)

    async def _respond_inner(self, *, chat_id, user_id, username, text, is_owner, is_group):
        self.hot_reload()
        cfg = self.main.config

        if security.is_ignored(user_id):
            log("INFO", f"ignored user {user_id} (active ignore)", "MSG")
            return {"reply": None, "split": [], "actions": [], "ignored": True}

        if security.is_blacklisted(user_id, self.settings):
            return {"reply": None, "split": [], "actions": [], "blacklisted": True}

        messages = await self.build_messages(
            chat_id=chat_id, user_id=user_id, username=username, text=text,
            is_owner=is_owner, is_group=is_group)

        result = await self._call_llm(messages)
        if result is None:
            return None

        messages = await self.build_messages(
            chat_id=chat_id, user_id=user_id, username=username, text=text,
            is_owner=is_owner, is_group=is_group)

        result = await self._call_llm(messages)
        if result is None:
            return None

        executed = await self.dispatch_actions(
            result["actions"], is_owner=is_owner, is_group=is_group,
            chat_id=chat_id, msg_context={"user_id": user_id, "username": username})

        result["action_results"] = executed.get("results", [])
        return result

    async def _call_llm(self, messages):
        try:
            raw = await llm_client.chat_completion(messages, json_mode=True)
        except Exception as exc:
            log("ERROR", f"llm crash: {exc}", "LLM")
            return None
        payload = self.parse_payload(raw)
        if payload is None and raw and raw.get("content"):
            payload = {"reply": str(raw["content"])[:400], "split": [], "actions": [], "mood": None,
                       "energy_delta": 0, "trust_delta": 0, "intimacy_delta": 0, "diary_note": None, "typing_ms": 0}
        return payload

    async def autonomous_turn(self, prompt_text):
        self.hot_reload()
        messages = [
            {"role": "system", "content": "Ты Кеоде, автономный цикл жизни. Реши, что сделать: "
                                          "написать, погуглить, почитать чат, записать в дневник, лечь спать, "
                                          "или ничего. Верни JSON той же схемы: reply/split/actions/mood/"
                                          "energy_delta/trust_delta/intimacy_delta/diary_note. reply=null если молчишь.\n"
                                          + self.system_extra},
            {"role": "user", "content": prompt_text},
        ]
        raw = await llm_client.chat_completion(messages, json_mode=True)
        return self.parse_payload(raw)

    async def dispatch_actions(self, actions, *, is_owner, is_group, chat_id=None, msg_context=None):
        out = {"results": [], "inline_reply_clean": None}
        for a in (actions or [])[:4]:
            name = a["tool"]
            args = dict(a.get("args") or {})
            spec = self.tools_def.get(name)
            if spec is None:
                log("WARN", f"unknown tool in actions: {name}", "ACTION")
                out["results"].append({"tool": name, "status": "unknown_tool"})
                continue
            if spec.get("owner_only") and not (is_owner and not is_group):
                log("WARN", f"tool {name} requires owner in private chat", "SEC")
                out["results"].append({"tool": name, "status": "permission_denied"})
                continue
            handler = TOOL_DISPATCH.get(name)
            if handler is None:
                log("WARN", f"tool {name} has no python handler", "ACTION")
                out["results"].append({"tool": name, "status": "tool not implemented"})
                continue
            args = self._bind_defaults(name, args, chat_id=chat_id, msg_context=msg_context or {})
            try:
                res = handler(**args)
                if asyncio.iscoroutine(res):
                    res = await asyncio.wait_for(res, timeout=40)
                out["results"].append({"tool": name, "status": "ok", "result": _shrink(res)})
                log("ACTION", f"{name} ok", "ACTION")
            except asyncio.TimeoutError:
                out["results"].append({"tool": name, "status": "timeout"})
                log("WARN", f"tool {name} timeout", "ACTION")
            except TypeError as exc:
                out["results"].append({"tool": name, "status": f"bad args: {exc}"})
                log("WARN", f"tool {name} bad args: {exc}", "ACTION")
            except Exception as exc:
                out["results"].append({"tool": name, "status": f"error: {exc}"})
                log("ERROR", f"tool {name} failed: {exc}", "ACTION")
        return out

    def _bind_defaults(self, name, args, chat_id=None, msg_context=None):
        if name in ("blockuser",) and "user_id" not in args:
            args["user_id"] = msg_context.get("user_id") or chat_id
        if name == "web_search":
            args.setdefault("limit", 5)
        if name == "fetch_page":
            pass
        if name in ("trust_adjust", "intimacy_adjust") and "user_id" not in args:
            args["user_id"] = msg_context.get("user_id")
        if name == "ignore_user" and "user_id" not in args:
            args["user_id"] = msg_context.get("user_id")
        if name == "react_to_message" and "chat_id" not in args:
            args["chat_id"] = chat_id
        if name in ("fs_ls",):
            args.setdefault("path", ".")
        if name == "sleep_until" and "hours" not in args and "until" not in args:
            args["hours"] = 7
        return args


def _shrink(value, n=800):
    try:
        s = json.dumps(value, ensure_ascii=False)
    except Exception:
        s = str(value)
    return s[:n] + ("..." if len(s) > n else "")
