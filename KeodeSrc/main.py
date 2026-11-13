import os
import sys
import time
import signal
import asyncio
from pathlib import Path
from utils import setup_logger, load_json, save_json, now_iso
import ipc
import lifecycle
import memory_manager
import ai_engine
import wake_loop
import life_loop
import sleep_loop
import diary_loop
import learning_loop
import selfmod

logger = setup_logger("main")

class Main:
    def __init__(self, config_path="KeodeDev/KeodeSrc/Config.json", settings_path="KeodeDev/KeodeSrc/Settings.json", promt_path="KeodeDev/KeodeSrc/PROMT.txt"):
        self.config_path = config_path
        self.settings_path = settings_path
        self.promt_path = promt_path
        self.settings = load_json(self.settings_path, {})
        self.config = load_json(self.config_path, {})
        self.memory = memory_manager.MemoryManager()
        self.ai_engine = ai_engine.AIEngine(
            config_path=self.config_path,
            promt_path=self.promt_path,
            app_instance=None,
            memory_manager=self.memory
        )
        self.is_running = False
        self.ipc_server = None
        self.tasks = []

    async def start(self):
        self.is_running = True
        logger.info("Initializing Keode Main orchestrator...")
        self.ipc_server = await ipc.create_server(self.handle_ipc_message)
        lifecycle.start_app()

        self.tasks.append(asyncio.create_task(self.health_check_loop()))
        self.tasks.append(asyncio.create_task(wake_loop.start_wake_loop(self)))
        self.tasks.append(asyncio.create_task(self.periodic_life_loop()))
        self.tasks.append(asyncio.create_task(self.periodic_diary_compression()))
        self.tasks.append(asyncio.create_task(self.periodic_learning_loop()))

        logger.info("All loops started. Main is active.")
        while self.is_running:
            await asyncio.sleep(1)

    async def health_check_loop(self):
        while self.is_running:
            try:
                await asyncio.sleep(10)
                if not lifecycle.check_app_alive():
                    logger.warning("KeodeApp is not running! Restarting app layer...")
                    lifecycle.restart_app()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Health check error: {e}")

    async def periodic_life_loop(self):
        while self.is_running:
            try:
                await asyncio.sleep(random_val := 900)
                life_loop.tick(self.config, self.settings)
                sleep_loop.check_sleep_schedule(self.config, self.settings)
                self.save_state()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Life loop error: {e}")

    async def periodic_diary_compression(self):
        while self.is_running:
            try:
                await asyncio.sleep(3600 * 4)
                await diary_loop.compress_diary(self.memory, self.config, self.settings)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Diary compression error: {e}")

    async def periodic_learning_loop(self):
        while self.is_running:
            try:
                await asyncio.sleep(3600 * 12)
                learning_loop.harvest(self.memory)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Learning loop error: {e}")

    def save_state(self):
        save_json(self.config_path, self.config)

    async def send_message_via_app(self, chat_id, text):
        logger.info(f"Main sending message to {chat_id}: {text[:50]}")
        resp = await ipc.send_command({
            "cmd": "send_message",
            "chat_id": chat_id,
            "text": text
        })
        self.memory.save_message(chat_id, 0, 0, text, is_from_me=True)
        return resp

    async def handle_incoming_message(self, data):
        chat_id = data.get("chat_id")
        msg_id = data.get("msg_id")
        sender_id = data.get("sender_id")
        text = data.get("text")
        is_from_me = data.get("is_from_me", False)
        is_group = data.get("is_group", False)

        self.memory.save_message(chat_id, msg_id, sender_id, text, is_from_me)
        if is_from_me:
            return {"status": "ignored_own"}

        owner_id = self.settings.get("owner_id")
        is_owner_user = (str(sender_id) == str(owner_id))
        if is_owner_user:
            self.config["last_seen_owner"] = now_iso()

        if sleep_loop.is_sleeping(self.config):
            logger.info("Message received during sleep. Waiting to reply.")
            return {"status": "sleeping"}

        history = self.memory.get_recent_messages(chat_id, limit=5)
        extra_ctx = "Недавняя история сообщений:\n" + "\n".join([f"{'Кеоде' if m['is_from_me'] else m['sender_id']}: {m['text']}" for m in history])
        response_payload = await self.ai_engine.generate_reply(chat_id, text, is_owner_user, is_group, extra_ctx)

        if not response_payload:
            logger.warning("Empty or unparsable LLM response, staying silent.")
            return {"status": "silent"}

        reply_text = response_payload.get("reply")
        actions = response_payload.get("actions", [])
        diary_note = response_payload.get("diary_note")
        mood = response_payload.get("mood")
        trust_delta = response_payload.get("trust_delta", {})
        intimacy_delta = response_payload.get("intimacy_delta", {})

        if mood:
            self.config["mood"] = mood
        if diary_note:
            self.memory.append_diary(diary_note)

        trust_map = self.config.setdefault("trust", {})
        intimacy_map = self.config.setdefault("intimacy", {})
        str_sender = str(sender_id)
        if str_sender in trust_delta:
            trust_map[str_sender] = max(0, min(100, trust_map.get(str_sender, 50) + trust_delta[str_sender]))
        if str_sender in intimacy_delta:
            intimacy_map[str_sender] = max(0, min(100, intimacy_map.get(str_sender, 0) + intimacy_delta[str_sender]))

        self.save_state()

        if actions:
            for act in actions:
                await self.ai_engine.dispatch_action(act, is_owner_user=is_owner_user, is_group=is_group)

        if reply_text:
            await self.send_message_via_app(chat_id, reply_text)

        return {"status": "processed"}

    async def handle_ipc_message(self, data):
        msg_type = data.get("type")
        cmd = data.get("cmd")

        if msg_type == "new_message":
            return await self.handle_incoming_message(data)

        if cmd == "status":
            return {
                "status": "ok",
                "mood": self.config.get("mood"),
                "energy": self.config.get("energy"),
                "sleeping": sleep_loop.is_sleeping(self.config),
                "app_alive": lifecycle.check_app_alive()
            }
        elif cmd == "wake_now":
            asyncio.create_task(wake_loop.run_wake_tick(self))
            return {"status": "ok", "message": "wake tick initiated"}
        elif cmd == "set_wake_interval":
            mins = data.get("minutes", 15)
            self.settings.setdefault("wake_loop", {})["min_minutes"] = mins
            self.settings["wake_loop"]["max_minutes"] = mins
            save_json(self.settings_path, self.settings)
            return {"status": "ok", "new_interval_minutes": mins}
        elif cmd == "sleep":
            res = sleep_loop.start_sleep(data.get("hours", 6.0), self.config)
            self.save_state()
            return res
        elif cmd == "wake":
            res = sleep_loop.wake_up(self.config)
            self.save_state()
            return res
        elif cmd == "get_diary":
            return self.memory.get_recent_diary(limit=5)
        elif cmd == "restart_app":
            p = lifecycle.restart_app()
            return {"status": "ok", "new_pid": p.pid if p else None}
        elif cmd == "stop":
            self.stop()
            return {"status": "stopping"}

        return {"status": "unknown_command"}

    def stop(self):
        logger.info("Graceful shutdown initiated.")
        self.is_running = False
        for t in self.tasks:
            t.cancel()
        lifecycle.stop_app()
        if self.ipc_server:
            self.ipc_server.close()
        self.save_state()
        logger.info("Main stopped cleanly.")

if __name__ == "__main__":
    main_app = Main()
    def sig_handler(sig, frame):
        main_app.stop()
        sys.exit(0)
    signal.signal(signal.SIGINT, sig_handler)
    signal.signal(signal.SIGTERM, sig_handler)
    try:
        asyncio.run(main_app.start())
    except KeyboardInterrupt:
        main_app.stop()
