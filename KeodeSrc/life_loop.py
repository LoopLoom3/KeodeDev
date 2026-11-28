import random
import time
from utils import setup_logger

logger = setup_logger("life_loop")

def should_go_online(config):
    if config.get("sleep_state", {}).get("is_sleeping", False):
        return False
    
    energy = config.get("energy", 85)
    
    if energy < 20:
        return random.random() < 0.2
    elif energy < 50:
        return random.random() < 0.5
    else:
        return random.random() < 0.75

def decide_initiative(config, settings):
    if config.get("sleep_state", {}).get("is_sleeping", False):
        return False, None
    
    counters = config.get("counters", {})
    limits = settings.get("limits", {})
    
    if counters.get("initiative_today", 0) >= limits.get("max_messages_per_day", 10):
        return False, None
    
    idle_ticks = config.get("wake_state", {}).get("consecutive_idle_ticks", 0)
    owner_id = settings.get("owner_id")
    
    if idle_ticks >= 3 and random.random() < 0.6:
        return True, {"target": owner_id, "reason": "boredom"}
    
    if random.random() < 0.1:
        return True, {"target": owner_id, "reason": "random_thought"}
    
    return False, None

def tick(config, settings):
    counters = config.setdefault("counters", {})
    energy = config.get("energy", 85)
    
    delta = random.choice([-2, -1, 0, 1, 2])
    new_energy = max(10, min(100, energy + delta))
    config["energy"] = new_energy
    
    mood = config.get("mood", "neutral")
    if energy < 30 and mood not in ("sad", "tired", "bored"):
        if random.random() < 0.3:
            config["mood"] = "tired"
    
    logger.info(f"Life tick: energy {energy}->{new_energy}, mood={mood}")
