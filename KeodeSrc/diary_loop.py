from pathlib import Path
from utils import setup_logger, now_iso
import llm_client

logger = setup_logger("diary_loop")

def write_entry(memory_manager, text, date_str=None, mood="neutral"):
    if not text:
        return False
    
    if not date_str:
        date_str = now_iso().split("T")[0]
    
    try:
        memory_manager.append_diary(text, date_str, mood)
        logger.info(f"Diary entry written: {text[:60]}")
        return True
    except Exception as e:
        logger.error(f"Write entry error: {e}")
        return False

async def compress_diary(memory_manager, config, settings, ai_engine=None):
    recent_entries = memory_manager.get_recent_diary(limit=15)
    
    if not recent_entries or len(recent_entries) < 3:
        logger.info("Not enough diary entries to compress")
        return
    
    text_corpus = "\n".join([
        f"[{e.get('date')}] {e.get('content', '')}"
        for e in recent_entries
    ])
    
    if not text_corpus.strip():
        return
    
    llm_cfg = config.get("llm", {})
    
    prompt = (
        "Ты аналитический модуль дневника Кеоде. Сожми эти записи дневника в лаконичную сводку. "
        "Сохрани важные эмоции, имена, события и решения. Формат: markdown, очень кратко.\n\n"
        f"{text_corpus}"
    )
    
    messages = [{"role": "user", "content": prompt}]
    
    try:
        import llm_client as llm_module
        res = await llm_module.chat_completion(
            messages=messages,
            base_url=llm_cfg.get("base_url"),
            api_key=llm_cfg.get("api_key"),
            model=llm_cfg.get("model"),
            fallback_models=llm_cfg.get("fallback_models", []),
            request_timeout=45
        )
        
        if res:
            summary_dir = Path("Memory/summaries")
            summary_dir.mkdir(parents=True, exist_ok=True)
            
            month_str = now_iso()[:7]
            summary_file = summary_dir / f"{month_str}_compressed.md"
            
            with open(summary_file, "a", encoding="utf-8") as f:
                f.write(f"\n## Сводка {now_iso()}\n{res}\n")
            
            logger.info(f"Diary compressed: {len(recent_entries)} entries -> {summary_file}")
        
    except Exception as e:
        logger.error(f"Diary compression error: {e}")
