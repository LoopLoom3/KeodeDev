from utils import setup_logger

logger = setup_logger("channel_manager")

async def post(channel_id, text, app_instance=None):
    if not channel_id or not text:
        return {"status": "error", "error": "missing parameters"}
    logger.info(f"Posting to channel {channel_id}: {text[:50]}")
    if app_instance:
        return await app_instance.send(channel_id, text)
    return {"status": "ok", "action": "channel_post", "channel_id": channel_id}

async def pin(channel_id, msg_id, app_instance=None):
    logger.info(f"Pinning msg {msg_id} in {channel_id}")
    if app_instance:
        return await app_instance.pin_message(channel_id, msg_id)
    return {"status": "ok", "action": "pin", "channel_id": channel_id, "msg_id": msg_id}

async def edit_title(channel_id, new_title, app_instance=None):
    logger.info(f"Editing channel {channel_id} title to {new_title}")
    return {"status": "ok", "action": "edit_title", "channel_id": channel_id, "title": new_title}

async def delete(channel_id, msg_id, app_instance=None):
    logger.info(f"Deleting msg {msg_id} in {channel_id}")
    return {"status": "ok", "action": "delete", "channel_id": channel_id, "msg_id": msg_id}
