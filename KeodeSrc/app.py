import os
import sys
import asyncio
import json
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

from telethon import TelegramClient, events
from telethon.errors import SessionPasswordNeededError
from telethon.tl.functions.channels import JoinChannelRequest, LeaveChannelRequest
from telethon.tl.functions.messages import SendReactionRequest, GetDialogsRequest
from telethon.tl.types import ReactionEmoji, InputPeerEmpty

from utils import setup_logger, load_json
import ipc
import humanizer

logger = setup_logger("app")

class KeodeApp:
    def __init__(self, env_path=".env", settings_path="KeodeSrc/Settings.json"):
        env_file = Path(env_path)
        if not env_file.is_absolute():
            env_file = Path(__file__).resolve().parent.parent / env_file
        load_dotenv(env_file)
        
        self.api_id = os.getenv("TG_API_ID")
        self.api_hash = os.getenv("TG_API_HASH")
        self.phone = os.getenv("TG_PHONE")
        self.session_name = os.getenv("TG_SESSION_NAME", "keode_session")
        
        if not all([self.api_id, self.api_hash, self.phone]):
            logger.warning("Missing Telegram credentials. Running in mock mode.")
        
        self.settings = load_json(settings_path, {})
        self.owner_id = self.settings.get("owner_id", 8621981362)
        
        self.client = None
        self.humanizer = humanizer.Humanizer()
        self.is_running = False
        self.message_queue = asyncio.Queue()
        self.action_handlers_registered = False
        self.dialogs_cache = {}
        self.typing_cooldown = {}

    async def init_client(self):
        try:
            if not self.api_id or not self.api_hash:
                logger.warning("Cannot initialize TelegramClient without credentials")
                return False
            
            self.client = TelegramClient(self.session_name, int(self.api_id), self.api_hash)
            
            if not await self.client.is_user_authorized():
                logger.info("Not authorized. Starting login flow...")
                await self.client.start(phone=self.phone)
                logger.info("Login successful")
            else:
                await self.client.connect()
                logger.info("Connected with existing session")
            
            if not self.action_handlers_registered:
                self.register_event_handlers()
                self.action_handlers_registered = True
            
            logger.info("TelegramClient initialized successfully")
            return True
            
        except SessionPasswordNeededError:
            logger.error("2FA password required. Set TG_PASSWORD in .env")
            return False
        except Exception as e:
            logger.error(f"Client init failed: {e}", exc_info=True)
            return False

    def register_event_handlers(self):
        @self.client.on(events.NewMessage)
        async def on_new_message(event):
            try:
                if event.is_private or event.is_group:
                    chat_id = event.chat_id
                    msg_id = event.id
                    sender_id = event.sender_id
                    text = event.raw_text or ""
                    is_from_me = bool(event.out)
                    
                    sender = await event.get_sender()
                    username = getattr(sender, 'username', None) or f"user_{sender_id}"
                    
                    is_group = event.is_group
                    
                    payload = {
                        "type": "new_message",
                        "chat_id": chat_id,
                        "msg_id": msg_id,
                        "sender_id": sender_id,
                        "username": username,
                        "text": text,
                        "is_from_me": is_from_me,
                        "is_group": is_group,
                        "timestamp": datetime.now().isoformat()
                    }
                    
                    await self.message_queue.put(payload)
                    
            except Exception as e:
                logger.error(f"Error handling new message: {e}")

        @self.client.on(events.MessageEdited)
        async def on_message_edited(event):
            try:
                chat_id = event.chat_id
                msg_id = event.id
                sender_id = event.sender_id
                text = event.raw_text or ""
                
                payload = {
                    "type": "message_edited",
                    "chat_id": chat_id,
                    "msg_id": msg_id,
                    "sender_id": sender_id,
                    "text": text,
                    "timestamp": datetime.now().isoformat()
                }
                
                await self.message_queue.put(payload)
                
            except Exception as e:
                logger.error(f"Error handling edited message: {e}")

        logger.info("Event handlers registered")

    async def process_message_queue(self):
        while self.is_running:
            try:
                payload = await asyncio.wait_for(self.message_queue.get(), timeout=1.0)
                
                try:
                    resp = await ipc.send_command(payload)
                    if resp:
                        logger.info(f"Message processed: {resp.get('status')}")
                except Exception as e:
                    logger.warning(f"Failed to send message to Main: {e}")
                    
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Queue processing error: {e}")

    async def send_message(self, chat_id, text):
        if not self.client:
            logger.info(f"[MOCK SEND] {chat_id}: {text}")
            return {"status": "ok", "mock": True}
        
        try:
            parts = self.humanizer.split_message(text)
            sent_msg_ids = []
            
            for part_text, delay in parts:
                if delay > 0:
                    await asyncio.sleep(delay / 1000.0)
                
                try:
                    msg = await self.client.send_message(chat_id, part_text)
                    sent_msg_ids.append(msg.id)
                    logger.info(f"Sent message to {chat_id}: {part_text[:50]}")
                except Exception as e:
                    logger.error(f"Failed to send part: {e}")
            
            return {"status": "ok", "msg_ids": sent_msg_ids}
            
        except Exception as e:
            logger.error(f"Send message failed: {e}", exc_info=True)
            return {"status": "error", "error": str(e)}

    async def send_typing(self, chat_id, duration_ms=1500):
        if not self.client:
            return
        try:
            async with self.client.action(chat_id, "typing"):
                await asyncio.sleep(duration_ms / 1000.0)
        except Exception as e:
            logger.warning(f"Typing action failed: {e}")

    async def send_reaction(self, chat_id, msg_id, emoji="👍"):
        if not self.client:
            return {"status": "ok", "mock": True}
        try:
            await self.client(SendReactionRequest(
                peer=chat_id,
                msg_id=msg_id,
                reaction=[ReactionEmoji(emoticon=emoji)]
            ))
            logger.info(f"Reaction {emoji} sent to {chat_id}/{msg_id}")
            return {"status": "ok"}
        except Exception as e:
            logger.warning(f"Reaction failed: {e}")
            return {"status": "error", "error": str(e)}

    async def read_history(self, chat_id, limit=50):
        if not self.client:
            return []
        try:
            messages = []
            async for msg in self.client.iter_messages(chat_id, limit=limit):
                messages.append({
                    "id": msg.id,
                    "sender_id": msg.sender_id,
                    "text": msg.raw_text or "",
                    "date": msg.date.isoformat() if msg.date else None
                })
            logger.info(f"Read {len(messages)} messages from {chat_id}")
            return messages
        except Exception as e:
            logger.error(f"Read history error: {e}")
            return []

    async def join_group(self, link):
        if not self.client:
            return {"status": "ok", "mock": True}
        try:
            await self.client(JoinChannelRequest(channel=link))
            logger.info(f"Joined group/channel: {link}")
            return {"status": "ok"}
        except Exception as e:
            logger.error(f"Join failed: {e}")
            return {"status": "error", "error": str(e)}

    async def leave_group(self, chat_id):
        if not self.client:
            return {"status": "ok", "mock": True}
        try:
            await self.client(LeaveChannelRequest(channel=chat_id))
            logger.info(f"Left group/channel: {chat_id}")
            return {"status": "ok"}
        except Exception as e:
            logger.error(f"Leave failed: {e}")
            return {"status": "error", "error": str(e)}

    async def get_dialogs(self, limit=100):
        if not self.client:
            return []
        try:
            dialogs = []
            async for dialog in self.client.iter_dialogs(limit=limit):
                dialogs.append({
                    "id": dialog.id,
                    "title": dialog.title or "",
                    "is_group": dialog.is_group,
                    "is_channel": dialog.is_channel,
                    "unread_count": dialog.unread_count
                })
            self.dialogs_cache = {d["id"]: d for d in dialogs}
            logger.info(f"Fetched {len(dialogs)} dialogs")
            return dialogs
        except Exception as e:
            logger.error(f"Get dialogs error: {e}")
            return []

    async def pin_message(self, channel_id, msg_id):
        if not self.client:
            return {"status": "ok", "mock": True}
        try:
            await self.client.pin_message(channel_id, msg_id)
            logger.info(f"Pinned message {msg_id} in {channel_id}")
            return {"status": "ok"}
        except Exception as e:
            logger.error(f"Pin message failed: {e}")
            return {"status": "error", "error": str(e)}

    async def unpin_message(self, channel_id, msg_id):
        if not self.client:
            return {"status": "ok", "mock": True}
        try:
            await self.client.unpin_message(channel_id, msg_id)
            logger.info(f"Unpinned message {msg_id} in {channel_id}")
            return {"status": "ok"}
        except Exception as e:
            logger.error(f"Unpin message failed: {e}")
            return {"status": "error", "error": str(e)}

    async def set_online(self, online=True):
        if not self.client:
            return
        try:
            if online:
                await self.client.send_read_acknowledge(1)
            logger.info(f"Online status set to {online}")
        except Exception as e:
            logger.warning(f"Set online status failed: {e}")

    async def handle_ipc_command(self, data):
        cmd = data.get("cmd")
        
        if cmd == "send_message":
            return await self.send_message(data.get("chat_id"), data.get("text"))
        
        elif cmd == "react":
            return await self.send_reaction(
                data.get("chat_id"),
                data.get("msg_id"),
                data.get("emoji", "👍")
            )
        
        elif cmd == "read_history":
            return {
                "status": "ok",
                "messages": await self.read_history(
                    data.get("chat_id"),
                    data.get("limit", 50)
                )
            }
        
        elif cmd == "join_group":
            return await self.join_group(data.get("link"))
        
        elif cmd == "leave_group":
            return await self.leave_group(data.get("chat_id"))
        
        elif cmd == "get_dialogs":
            dialogs = await self.get_dialogs(data.get("limit", 100))
            return {"status": "ok", "dialogs": dialogs}
        
        elif cmd == "pin_message":
            return await self.pin_message(data.get("channel_id"), data.get("msg_id"))
        
        elif cmd == "set_online":
            await self.set_online(data.get("online", True))
            return {"status": "ok"}
        
        elif cmd == "set_typing":
            await self.send_typing(data.get("chat_id"), data.get("duration_ms", 1500))
            return {"status": "ok"}
        
        elif cmd == "status":
            is_connected = self.client and await self.client.is_connected()
            return {
                "status": "ok",
                "alive": self.is_running,
                "connected": is_connected,
                "timestamp": datetime.now().isoformat()
            }
        
        elif cmd == "ping":
            return {"status": "pong"}
        
        return {"status": "error", "error": f"unknown command: {cmd}"}

    async def ipc_listener_task(self):
        while self.is_running:
            try:
                await asyncio.sleep(0.5)
            except asyncio.CancelledError:
                break

    async def run(self):
        self.is_running = True
        logger.info("KeodeApp starting...")
        
        try:
            client_ok = await self.init_client()
            
            if not client_ok and self.client is None:
                logger.warning("Running in mock mode without Telegram client")
            
            queue_task = asyncio.create_task(self.process_message_queue())
            ipc_task = asyncio.create_task(self.ipc_listener_task())
            ipc.cleanup(ipc.APP_SOCK)
            app_state = {"conns": set(), "stop": False}
            ipc_server = await ipc.serve(
                ipc.APP_SOCK,
                lambda msg: self.handle_ipc_command(msg),
                app_state,
            )
            
            logger.info("KeodeApp is running and ready for commands")
            
            if self.client:
                await self.client.run_until_disconnected()
            else:
                while self.is_running:
                    await asyncio.sleep(1)
                    
        except asyncio.CancelledError:
            logger.info("KeodeApp cancelled")
        except Exception as e:
            logger.error(f"KeodeApp error: {e}", exc_info=True)
        finally:
            self.is_running = False
            app_state = locals().get("app_state")
            if app_state:
                app_state["stop"] = True
            ipc_server = locals().get("ipc_server")
            if ipc_server:
                ipc_server.close()
                await ipc_server.wait_closed()
                ipc.cleanup(ipc.APP_SOCK)
            if self.client:
                await self.client.disconnect()
            logger.info("KeodeApp stopped")

if __name__ == "__main__":
    app = KeodeApp()
    try:
        asyncio.run(app.run())
    except KeyboardInterrupt:
        logger.info("App interrupted by user")
    except Exception as e:
        logger.error(f"App crashed: {e}", exc_info=True)
        sys.exit(1)
