from utils import setup_logger

logger = setup_logger("group_manager")

async def join(link, app_instance=None):
    if not link:
        return {"status": "error", "error": "missing link"}
    logger.info(f"Joining group: {link}")
    if app_instance:
        return await app_instance.join_chat(link)
    return {"status": "ok", "action": "join_group", "link": link}

async def leave(chat_id, app_instance=None):
    logger.info(f"Leaving group: {chat_id}")
    if app_instance:
        return await app_instance.leave_chat(chat_id)
    return {"status": "ok", "action": "leave_group", "chat_id": chat_id}

async def list_groups(app_instance=None):
    if app_instance:
        return await app_instance.get_dialogs()
    return []

async def read_history(chat_id, limit=50, app_instance=None):
    logger.info(f"Reading history for {chat_id}, limit={limit}")
    if app_instance:
        return await app_instance.read_history(chat_id, limit)
    return []
