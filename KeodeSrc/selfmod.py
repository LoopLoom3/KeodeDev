import os
import shutil
import subprocess
from pathlib import Path
from utils import setup_logger, now_iso

logger = setup_logger("selfmod")

def backup_app_code(source_path="KeodeSrc/app.py", backup_dir="KeodeSrc/backups"):
    p = Path(source_path)
    
    if not p.exists():
        logger.warning(f"Cannot backup: file not found: {source_path}")
        return None
    
    b_dir = Path(backup_dir)
    b_dir.mkdir(parents=True, exist_ok=True)
    
    ts = now_iso().replace(":", "-").replace(".", "-")
    stem = p.stem
    suffix = p.suffix
    target = b_dir / f"{stem}_{ts}{suffix}.bak"
    
    try:
        shutil.copy2(p, target)
        logger.info(f"Backup created: {target}")
        return str(target)
    except Exception as e:
        logger.error(f"Backup failed: {e}")
        return None

def apply_patch(patch_text, target_path="KeodeSrc/app.py", backup_dir="KeodeSrc/backups"):
    p = Path(target_path)
    backup_path = backup_app_code(target_path, backup_dir)
    
    if not backup_path:
        logger.error("Cannot apply patch without successful backup")
        return False, "backup_failed"
    
    try:
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(patch_text)
        
        result = subprocess.run(
            ["python", "-m", "py_compile", target_path],
            capture_output=True,
            text=True
        )
        
        if result.returncode != 0:
            logger.error(f"Syntax check failed: {result.stderr}")
            rollback(backup_path, target_path)
            return False, f"syntax_error: {result.stderr}"
        
        logger.info(f"Patch applied to {target_path}")
        return True, "patch_applied"
        
    except Exception as e:
        logger.error(f"Patch apply failed: {e}")
        if backup_path:
            rollback(backup_path, target_path)
        return False, str(e)

def rollback(backup_path, target_path="KeodeSrc/app.py"):
    if not backup_path:
        return False, "no_backup"
    
    b = Path(backup_path)
    if not b.exists():
        logger.error(f"Backup file not found: {backup_path}")
        return False, "backup_not_found"
    
    try:
        shutil.copy2(backup_path, target_path)
        logger.info(f"Rolled back {target_path} from {backup_path}")
        return True, "rollback_done"
    except Exception as e:
        logger.error(f"Rollback failed: {e}")
        return False, str(e)

def propose_patch(patch_str, patches_dir="KeodeSrc/patches"):
    if not patch_str:
        return "empty patch"
    
    p_dir = Path(patches_dir)
    p_dir.mkdir(parents=True, exist_ok=True)
    
    ts = now_iso().replace(":", "-").replace(".", "-")
    patch_file = p_dir / f"patch_{ts}.diff"
    
    try:
        with open(patch_file, "w", encoding="utf-8") as f:
            f.write(patch_str)
        
        logger.info(f"Patch saved: {patch_file}")
        return str(patch_file.name)
    except Exception as e:
        logger.error(f"Save patch failed: {e}")
        return str(e)

def get_pending_patches(patches_dir="KeodeSrc/patches"):
    p_dir = Path(patches_dir)
    
    if not p_dir.exists():
        return []
    
    patches = sorted(p_dir.glob("*.diff"), key=lambda x: x.stat().st_mtime, reverse=True)
    return [{"name": p.name, "size": p.stat().st_size, "path": str(p)} for p in patches[:10]]
