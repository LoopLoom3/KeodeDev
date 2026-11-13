import os
import sys
import subprocess
import asyncio
from utils import setup_logger

logger = setup_logger("lifecycle")
_app_process = None

def start_app(app_script="KeodeDev/KeodeSrc/app.py"):
    global _app_process
    if _app_process and _app_process.poll() is None:
        logger.info("App is already running.")
        return _app_process
    env = os.environ.copy()
    _app_process = subprocess.Popen([sys.executable, app_script], env=env)
    logger.info(f"App process started with PID: {_app_process.pid}")
    return _app_process

def stop_app():
    global _app_process
    if _app_process and _app_process.poll() is None:
        logger.info(f"Terminating App PID: {_app_process.pid}")
        _app_process.terminate()
        try:
            _app_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _app_process.kill()
        logger.info("App process stopped.")
    _app_process = None

def restart_app(app_script="KeodeDev/KeodeSrc/app.py"):
    stop_app()
    return start_app(app_script)

def check_app_alive():
    global _app_process
    if _app_process is None:
        return False
    return _app_process.poll() is None
