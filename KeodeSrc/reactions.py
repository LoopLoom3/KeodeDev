from utils import setup_logger

logger = setup_logger("reactions")

async def react(chat_id, msg_id, emoji="👍", app_instance=None):
    if not chat_id or not msg_id:
        return {"status": "error", "error": "missing chat_id or msg_id"}
    logger.info(f"React: chat={chat_id}, msg={msg_id}, emoji={emoji}")
    if app_instance:
        return await app_instance.send_reaction(chat_id, msg_id, emoji)
    return {"status": "ok", "action": "react", "chat_id": chat_id, "msg_id": msg_id, "emoji": emoji}
