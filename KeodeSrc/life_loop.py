import random
import time
from utils import setup_logger

logger = setup_logger("life_loop")

def should_go_online(config):
    if config.get("sleep_state", {}).get("is_sleeping", False):
        return False
    energy = config.get("energy", 80)
    if energy < 20:
        return random.random() < 0.2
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
    if idle_ticks >= 3:
        return True, {"target": owner_id, "reason": "boredom"}
    if random.random() < 0.15:
        return True, {"target": owner_id, "reason": "random_thought"}
    return False, None

def tick(config, settings):
    counters = config.setdefault("counters", {})
    energy = config.get("energy", 80)
    delta = random.choice([-1, 0, 1])
    config["energy"] = max(10, min(100, energy + delta))
