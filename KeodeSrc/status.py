import asyncio
from utils import setup_logger

logger = setup_logger("status")

async def set_typing(chat_id, duration_ms=1500, app_instance=None):
    logger.info(f"Typing in chat={chat_id} for {duration_ms}ms")
    if app_instance:
        await app_instance.send_typing(chat_id, duration_ms)
    else:
        await asyncio.sleep(min(duration_ms / 1000.0, 5.0))
    return {"status": "ok", "action": "set_typing", "chat_id": chat_id}

async def set_online(app_instance=None):
    logger.info("Setting status: ONLINE")
    if app_instance:
        await app_instance.update_online_status(True)
    return {"status": "ok", "online": True}

async def set_offline(duration_s=600, app_instance=None):
    logger.info(f"Setting status: OFFLINE for {duration_s}s")
    if app_instance:
        await app_instance.update_online_status(False)
    return {"status": "ok", "online": False, "duration_s": duration_s}
