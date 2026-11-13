import time
import random
import datetime
from utils import setup_logger, now_iso

logger = setup_logger("sleep_loop")

def is_sleeping(config):
    sleep_state = config.get("sleep_state", {})
    if not sleep_state.get("is_sleeping", False):
        return False
    wake_at = sleep_state.get("wake_at")
    if wake_at and time.time() >= wake_at:
        sleep_state["is_sleeping"] = False
        sleep_state["wake_at"] = None
        return False
    return True

def start_sleep(hours=6.0, config=None):
    if hours <= 0:
        hours = random.uniform(4.0, 8.0)
    wake_ts = time.time() + (hours * 3600)
    wake_iso = datetime.datetime.fromtimestamp(wake_ts).isoformat()
    if config is not None:
        config.setdefault("sleep_state", {})
        config["sleep_state"]["is_sleeping"] = True
        config["sleep_state"]["wake_at"] = wake_ts
        config["sleep_state"]["next_sleep_at"] = None
    logger.info(f"Going to sleep for {hours} hours until {wake_iso}")
    return {"status": "ok", "action": "sleep", "hours": hours, "wake_at": wake_iso}

def wake_up(config=None):
    if config is not None:
        config.setdefault("sleep_state", {})
        config["sleep_state"]["is_sleeping"] = False
        config["sleep_state"]["wake_at"] = None
    logger.info("Woke up from sleep")
    return {"status": "ok", "action": "wake_up"}

def check_sleep_schedule(config, settings):
    if is_sleeping(config):
        return
    now = datetime.datetime.now()
    hour = now.hour
    w = settings.get("sleep_window", {"start_hour": 23, "end_hour": 12})
    start_h = w.get("start_hour", 23)
    end_h = w.get("end_hour", 12)
    in_window = (hour >= start_h or hour < end_h)
    energy = config.get("energy", 80)
    if in_window and energy < 30:
        duration = random.uniform(w.get("min_duration_hours", 4), w.get("max_duration_hours", 8))
        start_sleep(duration, config)
