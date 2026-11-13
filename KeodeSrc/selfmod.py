import os
import shutil
import subprocess
from pathlib import Path
from utils import setup_logger, now_iso

logger = setup_logger("selfmod")

def backup_app_code(source_path="KeodeDev/KeodeSrc/app.py", backup_dir="KeodeDev/KeodeSrc/backups"):
    p = Path(source_path)
    if not p.exists():
        return None
    b_dir = Path(backup_dir)
    b_dir.mkdir(parents=True, exist_ok=True)
    ts = now_iso().replace(":", "-")
    target = b_dir / f"app_{ts}.py.bak"
    shutil.copy2(p, target)
    logger.info(f"App backup created: {target}")
    return str(target)

def apply_patch(patch_text, target_path="KeodeDev/KeodeSrc/app.py"):
    backup = backup_app_code(target_path)
    try:
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(patch_text)
        res = subprocess.run(["python", "-m", "py_compile", target_path], capture_output=True, text=True)
        if res.returncode != 0:
            logger.error(f"Patch syntax check failed: {res.stderr}. Rolling back.")
            rollback(backup, target_path)
            return False, f"ошибка синтаксиса: {res.stderr}"
        logger.info(f"Patch applied successfully to {target_path}")
        return True, "патч успешно применен"
    except Exception as e:
        logger.error(f"Failed to apply patch: {e}. Rolling back.")
        if backup:
            rollback(backup, target_path)
        return False, str(e)

def rollback(backup_path, target_path="KeodeDev/KeodeSrc/app.py"):
    if not backup_path or not Path(backup_path).exists():
        return False, "файл бэкапа не найден"
    try:
        shutil.copy2(backup_path, target_path)
        logger.info(f"Rolled back {target_path} from {backup_path}")
        return True, "откат выполнен"
    except Exception as e:
        logger.error(f"Rollback failed: {e}")
        return False, str(e)

def propose_patch(patch_str, patches_dir="KeodeDev/KeodeSrc/patches"):
    p_dir = Path(patches_dir)
    p_dir.mkdir(parents=True, exist_ok=True)
    ts = now_iso().replace(":", "-")
    patch_file = p_dir / f"patch_{ts}.diff"
    with open(patch_file, "w", encoding="utf-8") as f:
        f.write(patch_str)
    logger.info(f"Patch proposal saved: {patch_file}")
    return f"патч сохранен: {patch_file.name}"
