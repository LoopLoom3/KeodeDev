import os
import sys
import json
import asyncio
from pathlib import Path
from utils import setup_logger, load_json
import llm_client
import json_protocol
import web_search
import browser_control
import system_control
import selfmod
import security
import reactions
import status
import group_manager
import sleep_loop
import character

logger = setup_logger("ai_engine")

class AIEngine:
    def __init__(self, config_path="KeodeDev/KeodeSrc/Config.json", promt_path="KeodeDev/KeodeSrc/PROMT.txt", app_instance=None, memory_manager=None):
        self.config_path = config_path
        self.promt_path = promt_path
        self.app = app_instance
        self.memory = memory_manager
        self.config = {}
        self.tools_def = {}
        self.system_prompt = ""
        self.last_config_mtime = 0
        self.reload_config()
        self.init_dispatch_table()

    def reload_config(self):
        p_cfg = Path(self.config_path)
        if p_cfg.exists():
            mtime = p_cfg.stat().st_mtime
            if mtime > self.last_config_mtime:
                self.config = load_json(self.config_path, {})
                self.last_config_mtime = mtime
                logger.info("Config.json reloaded.")

        p_promt = Path(self.promt_path)
        if p_promt.exists():
            promt_data = load_json(self.promt_path, {})
            self.system_prompt = promt_data.get("system_prompt", "")
            self.tools_def = promt_data.get("tools", {})
            logger.info(f"Loaded {len(self.tools_def)} tools from PROMT.txt")

    def init_dispatch_table(self):
        self.TOOL_DISPATCH = {
            "blockuser": lambda a: security.block_user(a.get("user_id"), a.get("reason", "")),
            "web_search": lambda a: web_search.search(a.get("query")),
            "fetch_page": lambda a: web_search.fetch_page(a.get("url")),
            "browser_open": lambda a: browser_control.open_url(a.get("url")),
            "browser_click": lambda a: browser_control.click(a.get("selector")),
            "browser_type": lambda a: browser_control.type_text(a.get("selector"), a.get("text", "")),
            "send_message": lambda a: self._send_message(a.get("chat_id"), a.get("text")),
            "react": lambda a: reactions.react(a.get("chat_id"), a.get("msg_id"), a.get("emoji", "👍"), self.app),
            "read_chat": lambda a: group_manager.read_history(a.get("chat_id"), a.get("limit", 50), self.app),
            "join_group": lambda a: group_manager.join(a.get("link"), self.app),
            "go_offline": lambda a: status.set_offline(a.get("duration_s", 600), self.app),
            "start_sleep": lambda a: sleep_loop.start_sleep(a.get("hours", 6.0), self.config),
            "diary_write": lambda a: self.memory.append_diary(a.get("text")) if self.memory else None,
            "run_shell": lambda a: system_control.run_shell(a.get("cmd")),
            "fs_read": lambda a: system_control.fs_read(a.get("path")),
            "fs_write": lambda a: system_control.fs_write(a.get("path"), a.get("content")),
            "fs_ls": lambda a: system_control.fs_ls(a.get("path", ".")),
            "system_status": lambda a: system_control.system_status(),
            "selfmod_propose": lambda a: selfmod.propose_patch(a.get("patch"))
        }

    async def _send_message(self, chat_id, text):
        if self.app:
            return await self.app.send(chat_id, text)
        return {"status": "ok", "mock_sent": True, "chat_id": chat_id, "text": text}

    def check_hot_reload(self):
        p_cfg = Path(self.config_path)
        if p_cfg.exists() and p_cfg.stat().st_mtime > self.last_config_mtime:
            self.reload_config()

    async def generate_autonomous_thought(self, prompt_text):
        self.check_hot_reload()
        llm_cfg = self.config.get("llm", {})
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": prompt_text}
        ]
        raw_resp = await llm_client.chat_json(
            messages=messages,
            base_url=llm_cfg.get("base_url"),
            api_key=llm_cfg.get("api_key"),
            model=llm_cfg.get("model"),
            fallback_models=llm_cfg.get("fallback_models"),
            temperature=llm_cfg.get("temperature", 0.95),
            max_tokens=llm_cfg.get("max_tokens", 4096),
            request_timeout=llm_cfg.get("request_timeout", 60),
            extra_headers=llm_cfg.get("extra_headers"),
            proxy=llm_cfg.get("proxy")
        )
        return self.parse_response(raw_resp)

    async def generate_reply(self, chat_id, user_text, is_owner_user=False, is_group=False, extra_context=""):
        self.check_hot_reload()
        mood = self.config.get("mood", "neutral")
        energy = self.config.get("energy", 80)
        trust_map = self.config.get("trust", {})
        intimacy_map = self.config.get("intimacy", {})
        user_trust = trust_map.get(str(chat_id), 50)
        user_intimacy = intimacy_map.get(str(chat_id), 0)

        full_system = character.build_prompt(
            base_system_prompt=self.system_prompt,
            mood=mood,
            energy=energy,
            trust=user_trust,
            intimacy=user_intimacy,
            extra_context=extra_context
        )

        messages = [
            {"role": "system", "content": full_system},
            {"role": "user", "content": user_text}
        ]

        llm_cfg = self.config.get("llm", {})
        raw_resp = await llm_client.chat_json(
            messages=messages,
            base_url=llm_cfg.get("base_url"),
            api_key=llm_cfg.get("api_key"),
            model=llm_cfg.get("model"),
            fallback_models=llm_cfg.get("fallback_models"),
            temperature=llm_cfg.get("temperature", 0.95),
            max_tokens=llm_cfg.get("max_tokens", 4096),
            request_timeout=llm_cfg.get("request_timeout", 60),
            extra_headers=llm_cfg.get("extra_headers"),
            proxy=llm_cfg.get("proxy")
        )
        parsed = self.parse_response(raw_resp)
        return parsed

    def parse_response(self, raw_resp):
        if not raw_resp:
            return None
        return json_protocol.parse_response(raw_resp)

    async def dispatch_action(self, action, is_owner_user=False, is_group=False):
        valid, msg = json_protocol.validate_action(action, self.tools_def, is_owner_user, is_group)
        if not valid:
            logger.warning(f"Action validation failed: {msg}")
            return {"status": "error", "error": msg}

        tool_name = action.get("tool")
        handler = self.TOOL_DISPATCH.get(tool_name)
        if not handler:
            logger.warning(f"No handler in TOOL_DISPATCH for tool: {tool_name}")
            return {"status": "error", "error": "tool not implemented"}

        try:
            res = handler(action.get("args", {}))
            if asyncio.iscoroutine(res):
                res = await res
            return {"status": "ok", "result": res}
        except Exception as e:
            logger.error(f"Error executing action {tool_name}: {e}")
            return {"status": "error", "error": str(e)}
