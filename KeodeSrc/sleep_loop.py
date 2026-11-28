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
        logger.info("Woke up from sleep")
        return False
    
    return True

def start_sleep(hours=None, config=None):
    if hours is None or hours <= 0:
        hours = random.uniform(4.0, 8.0)
    
    wake_ts = time.time() + (hours * 3600)
    wake_iso = datetime.datetime.fromtimestamp(wake_ts).isoformat()
    
    if config is not None:
        sleep_state = config.setdefault("sleep_state", {})
        sleep_state["is_sleeping"] = True
        sleep_state["wake_at"] = wake_ts
        sleep_state["next_sleep_at"] = None
    
    logger.info(f"Going to sleep for {hours:.1f} hours until {wake_iso}")
    
    return {
        "status": "ok",
        "action": "sleep",
        "hours": hours,
        "wake_at": wake_iso
    }

def wake_up(config=None):
    if config is not None:
        sleep_state = config.setdefault("sleep_state", {})
        sleep_state["is_sleeping"] = False
        sleep_state["wake_at"] = None
    
    logger.info("Woke up from sleep")
    
    return {
        "status": "ok",
        "action": "wake_up"
    }

def check_sleep_schedule(config, settings):
    if is_sleeping(config):
        return
    
    now = datetime.datetime.now()
    hour = now.hour
    
    sleep_window = settings.get("sleep_window", {})
    start_h = sleep_window.get("start_hour", 23)
    end_h = sleep_window.get("end_hour", 12)
    
    in_window = (hour >= start_h or hour < end_h)
    
    energy = config.get("energy", 85)
    
    if in_window and energy < 25:
        duration = random.uniform(
            sleep_window.get("min_duration_hours", 4),
            sleep_window.get("max_duration_hours", 8)
        )
        start_sleep(duration, config)
        logger.info(f"Auto-sleep triggered: in_window={in_window}, energy={energy}")
