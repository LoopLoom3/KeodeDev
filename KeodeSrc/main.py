import os
import sys
import json
import time
import signal
import asyncio
import threading
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = lambda *args, **kwargs: False

sys.path.insert(0, str(Path(__file__).resolve().parent))

import utils
from utils import (
    log, log_lifecycle, load_json, save_json, now_ts, now_iso, date_str,
    ROOT, SRC, mask_api_key, scrub, register_secret,
)

import ipc
import llm_client
import character
import security
import lifecycle
import selfmod
import memory_manager as mem_mod
import ai_engine as ai_mod
import humanizer as hum_mod
import life_loop
import sleep_loop
import diary_loop
import learning_loop


class Main:
    def __init__(self):
        load_dotenv(ROOT / ".env")
        self.settings_path = SRC / "Settings.json"
        self.config_path = SRC / "Config.json"
        self.promt_path = SRC / "PROMT.txt"

        self.settings = load_json(self.settings_path, {})
        if not self.settings:
            print("FATAL: Settings.json invalid or missing")
            sys.exit(2)

        self.config = self._load_config()
        register_secret((self.config.get("llm") or {}).get("api_key"))
        llm_client.configure(self.config.get("llm") or {})

        self.memory = mem_mod.MemoryManager(settings=self.settings, config=self.config)
        self.humanizer = hum_mod.Humanizer(settings=self.settings)
        self.ai = ai_mod.AIEngine(main=self, settings=self.settings, config_path=str(self.config_path))

        self.running = True
        self.app = None
        self.app_conns = set()
        self.console_conns = set()
        self.state = {
            "app_pings": 0,
            "app_missed": 0,
            "started_at": now_ts(),
            "last_config_mtime": self._config_mtime(),
            "last_health": 0,
            "restarts": 0,
            "events": 0,
        }
        self.queue = asyncio.Queue()
        self._pending_confirms = {}
        self._sleep_state_saved = 0
        log_lifecycle("main init", f"pid={os.getpid()} owner={self.settings.get('owner_id')}")

    def _config_mtime(self):
        try:
            return self.config_path.stat().st_mtime
        except Exception:
            return 0

    def _load_config(self):
        cfg = load_json(self.config_path, None)
        if not isinstance(cfg, dict) or "llm" not in cfg:
            bak = Path(str(self.config_path) + ".bak")
            if bak.exists():
                cfg = load_json(bak, None)
                log("WARN", "Config.json invalid, loaded Config.json.bak", "LIFECYCLE")
            if not isinstance(cfg, dict) or "llm" not in cfg:
                log("ERROR", "Config.json invalid and backup broken", "LIFECYCLE")
                cfg = {"llm": {"base_url": "", "api_key": "", "model": ""}}
        cfg.setdefault("mood", "neutral")
        cfg.setdefault("energy", 85)
        cfg.setdefault("trust", {})
        cfg.setdefault("intimacy", {})
        cfg.setdefault("sleep_state", {"next_sleep_at": None, "is_sleeping": False, "wake_at": None})
        cfg.setdefault("counters", {"initiative_today": 0, "messages_today": 0, "date": date_str()})
        cfg.setdefault("active_chats", [])
        cfg.setdefault("selfmod_pending", None)
        llm = cfg.setdefault("llm", {})
        if not llm.get("api_key"):
            llm["api_key"] = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
        return cfg

    def save_config(self, force=False):
        if not force and now_ts() - self._sleep_state_saved < 5:
            return
        self._sleep_state_saved = now_ts()
        try:
            save_json(self.config_path, self.config)
        except Exception as exc:
            log("ERROR", f"config save failed: {exc}", "LIFECYCLE")

    # ---------- app supervision ----------

    async def start_app(self, reason="boot"):
        lifecycle.start_app(reason=reason)
        self.app = lifecycle.process()
        self.state["restarts"] += 1
        log_lifecycle("app started", f"pid={getattr(self.app, 'pid', None)} reason={reason}")

    async def stop_app(self, graceful=True, timeout=8):
        log_lifecycle("app stop", f"graceful={graceful}")
        if graceful and self.app:
            await self.push_to_app({"type": "shutdown", "graceful": True})
            await asyncio.sleep(0.6)
        lifecycle.stop_app(timeout=timeout)
        self.app = None

    async def push_to_app(self, msg):
        for w in list(ipc_app_writers := getattr(self, "_app_writers", set())):
            try:
                await ipc.write_msg(w, msg)
            except Exception:
                self._app_writers.discard(w)
        sent = await ipc.send(ipc.APP_SOCK, msg)
        return sent

    async def health_loop(self):
        while self.running:
            await asyncio.sleep(10)
            if lifecycle.needs_restart():
                log_lifecycle("app process gone", "restarting")
                await self.start_app(reason="crash")
                continue
            pid = lifecycle.pid()
            if pid is None:
                await self.start_app(reason="not started")
                continue
            pong = await ipc.request(ipc.APP_SOCK, {"type": "ping", "id": f"h{now_ts()}"}, timeout=6)
            if pong and pong.get("type") == "pong":
                self.state["app_missed"] = 0
                self.state["app_pings"] += 1
            else:
                self.state["app_missed"] += 1
                log_lifecycle("app health check failed", f"missed={self.state['app_missed']}")
                if self.state["app_missed"] >= 3:
                    self.state["app_missed"] = 0
                    log_lifecycle("restarting app", "3 pings lost")
                    await self.stop_app(graceful=False)
                    await self.start_app(reason="unhealthy")

    # ---------- config hot reload ----------

    async def config_watch_loop(self):
        while self.running:
            await asyncio.sleep(5)
            mtime = self._config_mtime()
            if mtime > self.state["last_config_mtime"]:
                self.state["last_config_mtime"] = mtime
                new = load_json(self.config_path, None)
                if isinstance(new, dict) and "llm" in new:
                    old_model = (self.config.get("llm") or {}).get("model")
                    keep = {k: self.config.get(k) for k in
                            ("mood", "energy", "trust", "intimacy", "sleep_state", "counters",
                             "last_seen_owner", "active_chats", "selfmod_pending", "initiated")}
                    merged = dict(new)
                    for k, v in keep.items():
                        if v is not None:
                            merged.setdefault(k, v)
                    self.config = merged
                    llm_client.configure(self.config.get("llm") or {})
                    self.ai.config = self.config
                    self.humanizer.reload(self.settings)
                    log_lifecycle("Config.json hot-reloaded",
                                  f"model={old_model}->{(self.config.get('llm') or {}).get('model')} "
                                  f"key={mask_api_key((self.config.get('llm') or {}).get('api_key'))}")
                else:
                    log("ERROR", "Config.json invalid on reload, keeping previous", "LIFECYCLE")
                    try:
                        bak = Path(str(self.config_path) + ".bak")
                        if not bak.exists():
                            save_json(bak, self.config)
                    except Exception:
                        pass

    async def settings_watch_loop(self):
        while self.running:
            await asyncio.sleep(15)
            try:
                st = load_json(self.settings_path, None)
            except Exception:
                continue
            if isinstance(st, dict) and st != self.settings:
                self.settings = st
                self.ai.settings = st
                self.memory.settings = st
                self.humanizer.reload(st)
                log_lifecycle("Settings.json hot-reloaded", "restart app recommended")

    # ---------- event handling ----------

    async def event_loop(self):
        while self.running:
            try:
                item = await asyncio.wait_for(self.queue.get(), timeout=1)
            except asyncio.TimeoutError:
                continue
            except Exception:
                break
            try:
                await self.handle_event(item)
            except Exception as exc:
                log("ERROR", f"event handler crash: {exc}", "ERROR")
                log("ERROR", scrub(__import__("traceback").format_exc()[:600]), "ERROR")

    async def handle_event(self, msg):
        mtype = msg.get("type")
        if mtype == "event":
            sub = msg.get("subtype")
            if sub == "new_message":
                self.state["events"] += 1
                await self.on_message(msg)
            elif sub == "edited":
                await self.on_message(msg, edited=True)
            elif sub == "read_history_result":
                log("INFO", f"history result chat={msg.get('chat_id')} n={len(msg.get('messages') or [])}", "MSG")
            elif sub == "initiative_reply":
                log("REPLY", f"initiative delivered to {msg.get('chat_id')}", "REPLY")
        elif mtype == "log":
            log(msg.get("level", "INFO"), f"[app] {msg.get('msg')}", msg.get("tag", "INFO"))
        elif mtype == "error":
            log("ERROR", f"[app] {scrub(str(msg.get('msg')))[:400]}", "ERROR")
        elif mtype in ("pong",):
            pass
        elif mtype == "app_ready":
            log_lifecycle("app reports ready", f"pid={msg.get('pid')}")
        else:
            await self.handle_console(msg)

    async def on_message(self, data, edited=False):
        chat_id = data.get("chat_id")
        user_id = data.get("user_id")
        username = data.get("username") or ""
        text = data.get("text") or ""
        is_group = bool(data.get("is_group"))
        msg_id = data.get("msg_id")
        is_from_me = bool(data.get("is_from_me"))
        owner_id = self.settings.get("owner_id")
        is_owner = str(user_id) == str(owner_id)

        stored = {
            "chat_id": chat_id, "user_id": user_id, "username": username, "text": text,
            "is_group": is_group, "is_from_me": is_from_me, "msg_id": msg_id,
            "ts": int(time.time()),
        }
        self.memory.store_message(stored)
        if is_from_me:
            return

        log("MSG", f'[chat={chat_id} user={username or user_id}] "{text[:120]}"', "MSG")

        if chat_id not in (self.config.get("active_chats") or []):
            ac = self.config.setdefault("active_chats", [])
            ac.append(chat_id)
            self.config["active_chats"] = ac[-40:]

        if is_owner:
            self.config["last_seen_owner"] = now_iso()
            self.save_config()

        if security.is_blacklisted(user_id, self.settings):
            log("INFO", f"blacklisted user {user_id} message dropped", "SEC")
            return

        if is_group and not is_owner:
            await self.group_gate(data)

        sleeping = sleep_loop.is_sleeping(self.config, self.settings)
        if sleeping:
            if random01() < 0.5:
                await sleep_until(self, data)
            else:
                log("SLEEP", f"queue reply from {user_id} until wake", "SLEEP")
                self.config.setdefault("deferred", []).append({
                    "chat_id": chat_id, "user_id": user_id, "username": username,
                    "text": text, "msg_id": msg_id, "is_group": is_group, "ts": now_ts(),
                })
                self.config["deferred"] = self.config["deferred"][-40:]
                self.save_config()
                return

        await self.process_turn(data, sleeping=False)

    async def group_gate(self, data):
        ctx = {"chat_id": data.get("chat_id"), "group_lockdown": True,
               "hint": "Это группа. Сначала прочитай контекст и подумай стоит ли отвечать. Не поддерживай всё подряд."}
        data["_group_ctx"] = ctx
        return ctx

    async def process_turn(self, data, *, sleeping=False, autonomous=False, hint=""):
        chat_id = data.get("chat_id")
        user_id = data.get("user_id")
        username = data.get("username") or ""
        text = data.get("text") or ""
        is_group = bool(data.get("is_group"))
        owner_id = self.settings.get("owner_id")
        is_owner = str(user_id) == str(owner_id)

        if not autonomous:
            allowed = self.humanizer.should_answer(
                mood=self.config.get("mood", "neutral"),
                trust=(self.config.get("trust") or {}).get(str(user_id), 50 if is_owner else 35),
                intimacy=(self.config.get("intimacy") or {}).get(str(user_id), 20 if is_owner else 5),
                is_owner=is_owner, is_group=is_group, energy=self.config.get("energy", 85))
            if is_group and not allowed:
                emoji = self.humanizer.style_reaction(self.config.get("mood"))
                if emoji and data.get("msg_id"):
                    await ipc.send(ipc.APP_SOCK, {"type": "react", "chat_id": chat_id,
                                                  "msg_id": data.get("msg_id"), "emoji": emoji})
                log("REPLY", f"group silent to {user_id}", "REPLY")
                self.memory.adjust_trust(user_id, -1, "ignored in group", config=self.config)
                self.save_config()
                return
            if not allowed and random01() < 0.55:
                log("REPLY", f"silent (character choice) to {user_id}", "REPLY")
                return

        try:
            result = await self.ai.respond(
                chat_id=chat_id, user_id=user_id, username=username, text=text,
                is_owner=is_owner, is_group=is_group) if not autonomous else \
                await self.ai.autonomous_turn(data.get("prompt", ""))
        except Exception as exc:
            log("ERROR", f"AI respond crashed: {exc}", "ERROR")
            return

        if not result:
            log("WARN", "no parsable LLM answer", "LLM")
            return

        mood = result.get("mood")
        if mood and mood in character.MOODS:
            old = self.config.get("mood")
            self.config["mood"] = mood
            if old != mood:
                self.memory.log_mood(mood, f"turn {username or user_id}")
        energy = int(self.config.get("energy", 85)) + int(result.get("energy_delta") or 0)
        self.config["energy"] = max(3, min(100, energy))

        td = int(result.get("trust_delta") or 0)
        idl = int(result.get("intimacy_delta") or 0)
        if td and user_id:
            self.memory.adjust_trust(user_id, td, "conversation", config=self.config)
        if idl and user_id:
            self.memory.adjust_intimacy(user_id, idl, "conversation", config=self.config)

        if result.get("diary_note"):
            diary_loop.write_entry(self.memory, result["diary_note"],
                                   mood=self.config.get("mood"),
                                   chat_id=chat_id, username=username)

        await self.apply_side_effects(result, data)

        reply = result.get("reply")
        if not reply:
            return

        delay = self.humanizer.calc_reply_delay(
            mood=self.config.get("mood"), is_owner=is_owner,
            energy=self.config.get("energy"), sleeping=sleeping)
        if delay:
            await asyncio.sleep(min(delay, 90))

        parts = self.humanizer.humanize_pipeline(
            reply, mood=self.config.get("mood", "neutral"),
            trust=(self.config.get("trust") or {}).get(str(user_id), 40),
            intimacy=(self.config.get("intimacy") or {}).get(str(user_id), 10),
            is_owner=is_owner)

        for extra_text, extra_delay in (result.get("split") or [])[:3]:
            parts.append((str(extra_text)[: self.humanizer.max_chars], float(extra_delay)))

        if not parts:
            return

        typing_ms = int(result.get("typing_ms") or self.humanizer.calc_typing_time(parts[0][0]))
        await ipc.send(ipc.APP_SOCK, {"type": "set_typing", "chat_id": chat_id, "duration_ms": typing_ms})

        for i, (chunk, gap) in enumerate(parts):
            if not chunk:
                continue
            await ipc.send(ipc.APP_SOCK, {"type": "reply", "chat_id": chat_id,
                                          "text": chunk, "reply_to": data.get("msg_id") if i == 0 else None})
            self.memory.store_message({"chat_id": chat_id, "user_id": owner_id, "username": "Кеоде",
                                       "text": chunk, "is_group": bool(is_group), "is_from_me": True,
                                       "ts": now_ts()})
            log("REPLY", f'[chat={chat_id}] "{chunk[:120]}"', "REPLY")
            if gap:
                await asyncio.sleep(float(gap))

        counters = self.config.setdefault("counters", {})
        counters["date"] = date_str()
        counters["messages_today"] = int(counters.get("messages_today") or 0) + len(parts)
        self.config.setdefault("last_reply_ts", {})[str(chat_id)] = now_ts()
        self.save_config()

    async def apply_side_effects(self, result, data):
        for res in (result.get("action_results") or []):
            if res.get("status") != "ok":
                continue
            tool = res.get("tool")
            if tool in ("web_search", "fetch_page"):
                data.setdefault("_tool_results", []).append(res)
            if tool == "selfmod_propose":
                pending = (res.get("result") or "")
                if pending:
                    self.config["selfmod_pending"] = pending
                    self.save_config()
                    log_lifecycle("selfmod patch pending", str(pending)[:200])

    # ---------- console ----------

    async def handle_console(self, msg):
        cmd = msg.get("cmd") or msg.get("type") or ""
        args = msg.get("args") or {}
        rid = msg.get("id")

        def out(payload):
            return dict(payload, id=rid, type="console_result") if rid else payload

        if cmd == "status":
            return out({
                "status": "ok",
                "main": {"pid": os.getpid(), "uptime": utils.uptime_str(),
                          "events": self.state["events"], "restarts": self.state["restarts"]},
                "app": {"pid": lifecycle.pid(), "alive": lifecycle.is_alive(),
                         "missed_pings": self.state["app_missed"]},
                "keode": {"mood": self.config.get("mood"), "energy": self.config.get("energy"),
                           "sleeping": sleep_loop.is_sleeping(self.config, self.settings),
                           "next_sleep_at": self.config.get("sleep_state", {}).get("next_sleep_at"),
                           "wake_at": self.config.get("sleep_state", {}).get("wake_at")},
                "llm": {"model": (self.config.get("llm") or {}).get("model"),
                         "base_url": (self.config.get("llm") or {}).get("base_url"),
                         "api_key": mask_api_key((self.config.get("llm") or {}).get("api_key")),
                         "fallbacks": (self.config.get("llm") or {}).get("fallback_models")},
                "memory": self.memory.stats(),
                "counters": self.config.get("counters"),
                "pending_patch": self.config.get("selfmod_pending"),
            })
        if cmd == "model":
            name = args.get("model")
            if not name:
                return out({"status": "ok", "model": (self.config.get("llm") or {}).get("model"),
                            "base_url": (self.config.get("llm") or {}).get("base_url")})
            llm = self.config.setdefault("llm", {})
            llm["model"] = name
            llm_client.configure(llm)
            self.save_config(force=True)
            return out({"status": "ok", "model": name})
        if cmd == "channels":
            chats = self.config.get("active_chats") or []
            details = []
            for c in chats:
                last = self.memory.last_message(c)
                details.append({"chat_id": c, "last": (last or {}).get("ts"),
                                "text": ((last or {}).get("text") or "")[:80]})
            return out({"status": "ok", "chats": details})
        if cmd == "profile":
            uid = args.get("user_id")
            if not uid:
                return out({"status": "error", "msg": "user_id required"})
            return out({"status": "ok", "profile": self.memory.profile(uid, config=self.config)})
        if cmd in ("trust", "intimacy"):
            uid = args.get("user_id")
            delta = args.get("delta")
            if uid is None:
                return out({"status": "error", "msg": "user_id required"})
            store = self.config.get(cmd) or {}
            if delta is None:
                return out({"status": "ok", cmd: store.get(str(uid))})
            fn = self.memory.adjust_trust if cmd == "trust" else self.memory.adjust_intimacy
            new = fn(uid, int(delta), args.get("reason", "console"), config=self.config)
            self.save_config(force=True)
            return out({"status": "ok", cmd: new})
        if cmd == "sleep":
            sub = args.get("sub") or "status"
            if sub == "now":
                res = sleep_loop.force_sleep(self.config, self.settings, self)
                return out(res)
            if sub == "wake":
                res = sleep_loop.wake_up(self.config, self, self.settings)
                return out(res)
            ss = self.config.get("sleep_state") or {}
            return out({"status": "ok", "sleep_state": ss,
                        "is_sleeping": sleep_loop.is_sleeping(self.config, self.settings)})
        if cmd == "diary":
            sub = args.get("sub") or "last"
            if sub == "read":
                return out({"status": "ok", "entries": self.memory.read_diary(args.get("date")),
                            "file": self.memory.diary_file_text(args.get("date") or date_str())})
            if sub == "compress":
                n = await diary_loop.compress_diary(self)
                return out({"status": "ok", "compressed_entries": n})
            return out({"status": "ok", "entries": self.memory.read_diary(limit=12)})
        if cmd == "selfmod":
            sub = args.get("sub") or "status"
            if sub == "propose":
                path = selfmod.propose_patch(args.get("patch") or "", reason=args.get("reason", ""))
                self.config["selfmod_pending"] = path
                self.save_config(force=True)
                return out({"status": "ok", "patch": path})
            if sub == "apply":
                target = args.get("patch") or self.config.get("selfmod_pending")
                if not target:
                    return out({"status": "error", "msg": "no pending patch"})
                if not await security.require_confirmation("selfmod apply", target, self.settings):
                    return out({"status": "refused", "msg": "не подтверждено"})
                res = await selfmod.apply_patch(self, target)
                return out(res)
            if sub == "rollback":
                res = selfmod.rollback(self, args.get("backup"))
                return out(res)
            return out({"status": "ok", "pending": self.config.get("selfmod_pending"),
                        "patches": selfmod.list_patches(), "backups": selfmod.list_backups()})
        if cmd == "logs":
            sub = args.get("sub") or "tail"
            if sub == "tail":
                f = args.get("file")
                files = utils.newest_logs(1, channel=args.get("channel"))
                f = f or (files[0] if files else None)
                return out({"status": "ok", "file": f, "lines": utils.tail_lines(f, args.get("n", 40)) if f else []})
            lines = utils.tail_lines(max(utils.newest_logs(1) or ["none"]), 40)
            level = args.get("level")
            if level:
                lines = [ln for ln in lines if f"[{level.upper()}]" in ln]
            return out({"status": "ok", "lines": lines})
        if cmd == "restart":
            target = args.get("target") or "app"
            if target == "app":
                await self.stop_app()
                await self.start_app(reason="console")
                return out({"status": "ok", "pid": lifecycle.pid()})
            if target == "main":
                log_lifecycle("main restart requested", "exiting for systemd")
                asyncio.get_event_loop().call_later(0.6, lambda: os._exit(75))
                return out({"status": "restarting"})
            return out({"status": "error", "msg": "use restart app|main"})
        if cmd == "confirm":
            ok = security.resolve_confirmation(args.get("answer", "no"))
            return out({"status": "ok" if ok else "error", "delivered": ok})
        if cmd == "stop":
            log_lifecycle("stop requested from console", "")
            await self.shutdown()
            return out({"status": "stopping"})
        if cmd == "event_ack":
            return out({"status": "ok"})
        return out({"status": "error", "msg": f"unknown console command: {cmd}"})

    # ---------- ipc servers ----------

    async def main_ipc_handler(self, msg):
        mtype = msg.get("type")
        if mtype in ("event", "log", "error", "app_ready"):
            await self.queue.put(msg)
            return {"type": "ack", "id": msg.get("id")}
        if mtype == "console_cmd":
            return await self.handle_console(msg)
        if mtype == "block_user":
            lifecycle.request_app_action({"type": "block_user", "user_id": msg.get("user_id")})
            return {"type": "ok", "queued": True}
        await self.queue.put(msg)
        return {"type": "ack", "id": msg.get("id")}

    async def start(self):
        log_lifecycle("main starting", f"root={ROOT}")
        cleanup = getattr(ipc, "cleanup", None)
        if cleanup:
            cleanup(ipc.MAIN_SOCK)

        server = await ipc.serve(ipc.MAIN_SOCK, self.main_ipc_handler, self.state)
        log_lifecycle("ipc main listening", str(ipc.MAIN_SOCK))

        await self.start_app(reason="boot")
        await sleep_loop.schedule_next_sleep(self.config, self.settings, save=True)

        tasks = [
            asyncio.create_task(self.event_loop(), name="events"),
            asyncio.create_task(self.health_loop(), name="health"),
            asyncio.create_task(self.config_watch_loop(), name="cfgwatch"),
            asyncio.create_task(self.settings_watch_loop(), name="stwatch"),
            asyncio.create_task(life_loop.run(self), name="life"),
            asyncio.create_task(sleep_loop.run(self), name="sleep"),
            asyncio.create_task(diary_loop.run(self), name="diary"),
            asyncio.create_task(learning_loop.run(self), name="learn"),
            asyncio.create_task(self.memory_compression_loop(), name="compress"),
            asyncio.create_task(self.deferred_loop(), name="deferred"),
        ]

        log_lifecycle("main online", "all loops running")
        while self.running:
            await asyncio.sleep(0.5)

        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self.shutdown()
        try:
            server.close()
            await server.wait_closed()
        except Exception:
            pass
        if getattr(ipc, "USE_UNIX", False):
            try:
                os.unlink(ipc.MAIN_SOCK)
            except Exception:
                pass

    async def deferred_loop(self):
        while self.running:
            await asyncio.sleep(60)
            if sleep_loop.is_sleeping(self.config, self.settings):
                continue
            deferred = self.config.get("deferred") or []
            if not deferred:
                continue
            ready = [d for d in deferred if now_ts() - int(d.get("ts", 0)) > 1500]
            if not ready:
                continue
            item = ready[0]
            self.config["deferred"] = [d for d in deferred if d is not item]
            self.save_config()
            log("SLEEP", f"delivering deferred msg from {item.get('user_id')}", "SLEEP")
            await self.process_turn(item, autonomous=False,
                                    hint="собеседник написал пока ты спала, отвечай как будто только проснулась")

    async def memory_compression_loop(self):
        while self.running:
            await asyncio.sleep(3600)
            now = time.localtime()
            if now.tm_hour == 3 and not self.config.get("_compressed_today") == date_str():
                self.memory.compress_old_messages(days=7)
                self.config["_compressed_today"] = date_str()
                self.save_config()

    async def shutdown(self):
        if not self.running:
            return
        self.running = False
        log_lifecycle("main shutdown", "saving state")
        await self.stop_app(graceful=True)
        self.save_config(force=True)
        self.memory.close()
        try:
            await llm_client.close()
        except Exception:
            pass
        log_lifecycle("main stopped", "")


def random01():
    import random
    return random.random()


async def sleep_until(main_inst, data):
    import random
    delay = random.uniform(1200, 3600)
    log("SLEEP", f"delayed reply in {delay/60:.0f} min", "SLEEP")
    main_inst.config.setdefault("deferred", []).append(
        dict(data, ts=now_ts() - int(delay) + 1500))
    main_inst.config["deferred"] = main_inst.config["deferred"][-40:]
    main_inst.save_config()


def main():
    app = Main()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    def on_signal():
        log_lifecycle("signal received", "graceful stop")
        loop.call_soon_threadsafe(lambda: setattr(app, "running", False))

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, on_signal)
        except NotImplementedError:
            signal.signal(sig, lambda *a: on_signal())

    try:
        loop.run_until_complete(app.start())
    except KeyboardInterrupt:
        loop.run_until_complete(app.shutdown())
    finally:
        try:
            loop.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
