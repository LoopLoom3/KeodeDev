import os
import subprocess
import shutil
import platform
from pathlib import Path
from utils import setup_logger
from security import is_command_blacklisted

logger = setup_logger("system_control")

def run_shell(cmd, timeout=30):
    if not cmd:
        return "empty command"
    
    if is_command_blacklisted(cmd):
        logger.warning(f"Dangerous command blocked: {cmd}")
        return "command blocked by security policy"
    
    try:
        result = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout
        )
        
        output = result.stdout if result.stdout else result.stderr
        logger.info(f"Shell: {cmd[:50]} -> {result.returncode}")
        
        return output.strip() if output else "ok"
        
    except subprocess.TimeoutExpired:
        logger.warning(f"Shell command timeout: {cmd}")
        return "command timeout (30s)"
    except Exception as e:
        logger.error(f"Shell error: {e}")
        return f"error: {e}"

def fs_read(path, max_chars=5000):
    p = Path(path)
    
    if not p.exists():
        return f"file not found: {path}"
    
    if not p.is_file():
        return f"not a file: {path}"
    
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read(max_chars)
            logger.info(f"Read file: {path} ({len(content)} bytes)")
            return content
    except Exception as e:
        logger.error(f"Read error: {e}")
        return f"read error: {e}"

def fs_write(path, content, max_chars=100000):
    if len(content) > max_chars:
        return f"content too large (max {max_chars} bytes)"
    
    p = Path(path)
    
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
        logger.info(f"Wrote file: {path} ({len(content)} bytes)")
        return "file written"
    except Exception as e:
        logger.error(f"Write error: {e}")
        return f"write error: {e}"

def fs_ls(path="."):
    p = Path(path)
    
    if not p.exists():
        return f"path not found: {path}"
    
    try:
        items = sorted(os.listdir(p))
        result = ", ".join(items[:100])
        logger.info(f"Listed: {path} ({len(items)} items)")
        return result
    except Exception as e:
        logger.error(f"List error: {e}")
        return f"list error: {e}"

def system_status():
    try:
        uname = platform.uname()
        
        load = os.getloadavg() if hasattr(os, "getloadavg") else (0, 0, 0)
        
        try:
            if os.path.exists("/"):
                total, used, free = shutil.disk_usage("/")
            else:
                total, used, free = shutil.disk_usage(".")
        except:
            total, used, free = 0, 0, 0
        
        return {
            "os": f"{uname.system} {uname.release}",
            "python": f"{platform.python_version()}",
            "loadavg": list(load),
            "disk_free_gb": round(free / (1024**3), 2) if free else 0,
            "disk_total_gb": round(total / (1024**3), 2) if total else 0,
            "platform": platform.platform()
        }
    except Exception as e:
        logger.error(f"System status error: {e}")
        return {"error": str(e)}
