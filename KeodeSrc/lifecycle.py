import os
import sys
import subprocess
import asyncio
import time
from pathlib import Path
from utils import setup_logger

logger = setup_logger("lifecycle")

_app_process = None

def start_app(app_script="KeodeSrc/app.py"):
    global _app_process
    
    if _app_process and _app_process.poll() is None:
        logger.info("App is already running (PID: {})".format(_app_process.pid))
        return _app_process
    
    script_path = Path(app_script)
    if not script_path.is_absolute():
        script_path = Path(__file__).resolve().parent.parent / script_path
    if not script_path.exists():
        logger.error(f"App script not found: {app_script}")
        return None
    
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    
    try:
        _app_process = subprocess.Popen(
            [sys.executable, str(script_path)],
            cwd=str(script_path.parent.parent),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        logger.info(f"App process started with PID: {_app_process.pid}")
        return _app_process
    except Exception as e:
        logger.error(f"Failed to start app: {e}")
        return None

def stop_app(timeout=5):
    global _app_process
    
    if not _app_process:
        return True
    
    if _app_process.poll() is not None:
        logger.info(f"App already stopped (exit code: {_app_process.returncode})")
        _app_process = None
        return True
    
    try:
        logger.info(f"Terminating app PID: {_app_process.pid}")
        _app_process.terminate()
        
        try:
            _app_process.wait(timeout=timeout)
            logger.info("App terminated gracefully")
            _app_process = None
            return True
        except subprocess.TimeoutExpired:
            logger.warning(f"App did not stop after {timeout}s, killing...")
            _app_process.kill()
            _app_process.wait()
            logger.info("App killed")
            _app_process = None
            return True
    except Exception as e:
        logger.error(f"Error stopping app: {e}")
        _app_process = None
        return False

def restart_app(app_script="KeodeSrc/app.py"):
    logger.info("Restarting app...")
    stop_app()
    time.sleep(1)
    return start_app(app_script)

def check_app_alive():
    global _app_process
    
    if _app_process is None:
        return False
    
    poll_result = _app_process.poll()
    
    if poll_result is not None:
        logger.warning(f"App process died with exit code {poll_result}")
        _app_process = None
        return False
    
    return True

def get_app_pid():
    if _app_process:
        return _app_process.pid
    return None
