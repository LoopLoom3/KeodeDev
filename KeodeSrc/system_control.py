import os
import subprocess
import shutil
import platform
from pathlib import Path
from utils import setup_logger
from security import is_blacklisted

logger = setup_logger("system_control")

def run_shell(cmd):
    if not cmd:
        return "пустая команда"
    if is_blacklisted(cmd):
        logger.warning(f"Blocked dangerous command: {cmd}")
        return "команда заблокирована политикой безопасности"
    try:
        res = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
        output = res.stdout if res.stdout else res.stderr
        logger.info(f"SHELL: {cmd} -> ret={res.returncode}")
        return output.strip() if output else "ok"
    except subprocess.TimeoutExpired:
        return "таймаут выполнения команды (30 сек)"
    except Exception as e:
        logger.error(f"Shell execution error: {e}")
        return f"ошибка: {e}"

def fs_read(path, max_chars=4000):
    p = Path(path)
    if not p.exists():
        return f"файл не найден: {path}"
    if not p.is_file():
        return f"не является файлом: {path}"
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            return f.read(max_chars)
    except Exception as e:
        return f"ошибка чтения: {e}"

def fs_write(path, content):
    p = Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
        return "файл записан"
    except Exception as e:
        return f"ошибка записи: {e}"

def fs_ls(path="."):
    p = Path(path)
    if not p.exists():
        return f"путь не найден: {path}"
    try:
        items = os.listdir(p)
        return ", ".join(items[:50])
    except Exception as e:
        return f"ошибка ls: {e}"

def system_status():
    uname = platform.uname()
    load = os.getloadavg() if hasattr(os, "getloadavg") else (0, 0, 0)
    total, used, free = shutil.disk_usage("/") if os.path.exists("/") else shutil.disk_usage(".")
    return {
        "os": f"{uname.system} {uname.release}",
        "loadavg": load,
        "disk_free_gb": round(free / (1024**3), 2)
    }
