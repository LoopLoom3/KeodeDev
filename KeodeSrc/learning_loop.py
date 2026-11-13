from utils import setup_logger

logger = setup_logger("learning_loop")

def harvest(memory_manager):
    recent_msgs = memory_manager.get_recent_messages(limit=30)
    if len(recent_msgs) < 2:
        return 0
    saved_count = 0
    for i in range(len(recent_msgs) - 1):
        m1 = recent_msgs[i]
        m2 = recent_msgs[i + 1]
        if not m1["is_from_me"] and m2["is_from_me"]:
            ctx = m1["text"]
            rep = m2["text"]
            if ctx and rep and len(rep) <= 160:
                memory_manager.add_learned_pair(ctx, rep, rating=1)
                saved_count += 1
    logger.info(f"Harvested {saved_count} conversational pairs")
    return saved_count

def update_fewshot(memory_manager, context, reply, rating=1):
    memory_manager.add_learned_pair(context, reply, rating)
