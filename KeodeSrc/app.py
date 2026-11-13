import os
import sys
import asyncio
from pathlib import Path
from telethon import TelegramClient, events
from dotenv import load_dotenv

from utils import setup_logger, load_json
import ipc
import humanizer
import json_protocol

logger = setup_logger("app")

class KeodeApp:
    def __init__(self, env_path="KeodeDev/.env", settings_path="KeodeDev/KeodeSrc/Settings.json"):
        load_dotenv(env_path)
        self.api_id = os.getenv("TG_API_ID")
        self.api_hash = os.getenv("TG_API_HASH")
        self.phone = os.getenv("TG_PHONE")
        self.session_name = os.getenv("TG_SESSION_NAME", "keode_session")
        self.settings = load_json(settings_path, {})
        self.owner_id = self.settings.get("owner_id")
        self.client = None
        self.humanizer = humanizer.Humanizer()
        self.ipc_server = None
        self.is_running = False

    async def init_client(self):
        if not self.api_id or not self.api_hash:
            logger.warning("Telegram credentials not fully provided. Running in offline/mock mode.")
            return False
        self.client = TelegramClient(self.session_name, int(self.api_id), self.api_hash)
        await self.client.start(phone=self.phone)
        self.register_handlers()
        logger.info("TelegramClient started successfully.")
        return True

    def register_handlers(self):
        @self.client.on(events.NewMessage)
        async def on_new_message(event):
            try:
                chat = await event.get_chat()
                sender = await event.get_sender()
                chat_id = event.chat_id
                sender_id = sender.id if sender else 0
                text = event.raw_text or ""
                is_from_me = bool(event.out)

                payload = {
                    "type": "new_message",
                    "chat_id": chat_id,
                    "msg_id": event.id,
                    "sender_id": sender_id,
                    "text": text,
                    "is_from_me": is_from_me,
                    "is_group": event.is_group or event.is_channel
                }
                await ipc.send_command(payload)
            except Exception as e:
                logger.error(f"Error handling new message: {e}")

    async def send(self, chat_id, text):
        if not self.client:
            logger.info(f"[MOCK SEND] -> {chat_id}: {text}")
            return {"status": "ok", "mock": True}
        try:
            parts = self.humanizer.split_message(text)
            for part_text, delay in parts:
                if delay > 0:
                    await asyncio.sleep(delay / 1000.0)
                await self.client.send_message(chat_id, part_text)
            return {"status": "ok"}
        except Exception as e:
            logger.error(f"Send failed: {e}")
            return {"status": "error", "error": str(e)}

    async def send_typing(self, chat_id, duration_ms=1500):
        if not self.client:
            return
        try:
            async with self.client.action(chat_id, "typing"):
                await asyncio.sleep(duration_ms / 1000.0)
        except Exception as e:
            logger.warning(f"Typing action failed: {e}")

    async def update_online_status(self, online=True):
        pass

    async def send_reaction(self, chat_id, msg_id, emoji="👍"):
        if not self.client:
            return {"status": "ok", "mock": True}
        try:
            from telethon.tl.functions.messages import SendReactionRequest
            from telethon.tl.types import ReactionEmoji
            await self.client(SendReactionRequest(peer=chat_id, msg_id=msg_id, reaction=[ReactionEmoji(emoticon=emoji)]))
            return {"status": "ok"}
        except Exception as e:
            logger.warning(f"Reaction failed: {e}")
            return {"status": "error", "error": str(e)}

    async def read_history(self, chat_id, limit=50):
        if not self.client:
            return []
        try:
            messages = []
            async for m in self.client.iter_messages(chat_id, limit=limit):
                messages.append({"id": m.id, "sender_id": m.sender_id, "text": m.raw_text})
            return messages
        except Exception as e:
            logger.error(f"Read history error: {e}")
            return []

    async def join_chat(self, link):
        if not self.client:
            return {"status": "ok", "mock": True}
        try:
            from telethon.tl.functions.channels import JoinChannelRequest
            await self.client(JoinChannelRequest(channel=link))
            return {"status": "ok"}
        except Exception as e:
            return {"status": "error", "error": str(e)}

    async def leave_chat(self, chat_id):
        if not self.client:
            return {"status": "ok", "mock": True}
        try:
            from telethon.tl.functions.channels import LeaveChannelRequest
            await self.client(LeaveChannelRequest(channel=chat_id))
            return {"status": "ok"}
        except Exception as e:
            return {"status": "error", "error": str(e)}

    async def get_dialogs(self):
        if not self.client:
            return []
        try:
            dialogs = []
            async for d in self.client.iter_dialogs():
                dialogs.append({"id": d.id, "title": d.title, "is_group": d.is_group})
            return dialogs
        except Exception as e:
            return []

    async def pin_message(self, channel_id, msg_id):
        if not self.client:
            return {"status": "ok", "mock": True}
        try:
            await self.client.pin_message(channel_id, msg_id)
            return {"status": "ok"}
        except Exception as e:
            return {"status": "error", "error": str(e)}

    async def handle_ipc_message(self, data):
        cmd = data.get("cmd")
        if cmd == "send_message":
            return await self.send(data.get("chat_id"), data.get("text"))
        elif cmd == "react":
            return await self.send_reaction(data.get("chat_id"), data.get("msg_id"), data.get("emoji", "👍"))
        elif cmd == "read_history":
            return await self.read_history(data.get("chat_id"), data.get("limit", 50))
        elif cmd == "join_group":
            return await self.join_chat(data.get("link"))
        elif cmd == "status":
            return {"status": "ok", "alive": True}
        return {"status": "error", "error": f"unknown ipc cmd: {cmd}"}

    async def run(self):
        self.is_running = True
        await self.init_client()
        logger.info("KeodeApp is running.")
        if self.client:
            await self.client.run_until_disconnected()
        else:
            while self.is_running:
                await asyncio.sleep(1)

if __name__ == "__main__":
    app = KeodeApp()
    try:
        asyncio.run(app.run())
    except KeyboardInterrupt:
        logger.info("App interrupted by user.")
