from utils import setup_logger

logger = setup_logger("learning_loop")

def harvest(memory_manager):
    if not memory_manager:
        return 0
    
    recent_msgs = memory_manager.get_recent_messages(limit=50)
    
    if len(recent_msgs) < 2:
        return 0
    
    saved_count = 0
    
    for i in range(len(recent_msgs) - 1):
        m1 = recent_msgs[i]
        m2 = recent_msgs[i + 1]
        
        if not m1.get("is_from_me") and m2.get("is_from_me"):
            ctx = m1.get("text", "").strip()
            rep = m2.get("text", "").strip()
            
            if ctx and rep and len(rep) <= 160 and len(ctx) >= 5:
                try:
                    memory_manager.add_learned_pair(ctx, rep, score=0.7)
                    saved_count += 1
                except:
                    pass
    
    if saved_count > 0:
        logger.info(f"Harvested {saved_count} conversational pairs")
    
    return saved_count

def update_fewshot(memory_manager, context, reply, score=0.8):
    if not memory_manager:
        return False
    
    try:
        memory_manager.add_learned_pair(context, reply, score=score)
        return True
    except Exception as e:
        logger.error(f"Update fewshot error: {e}")
        return False

def score_pair(context, reply, criteria_met=1):
    score = 0.5 + (criteria_met * 0.1)
    return min(1.0, score)
