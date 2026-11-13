import os
from pathlib import Path
from utils import setup_logger, now_iso
import llm_client

logger = setup_logger("diary_loop")

def write_entry(memory_manager, text, date_str=None):
    if not text:
        return
    memory_manager.append_diary(text, date_str)
    logger.info(f"Diary entry added: {text[:60]}")

async def compress_diary(memory_manager, config, settings):
    recent_entries = memory_manager.get_recent_diary(limit=10)
    if not recent_entries or len(recent_entries) < 3:
        return
    text_corpus = "\n".join([f"- [{e['date']}] {e['text']}" for e in recent_entries])
    llm_cfg = config.get("llm", {})
    prompt = (
        "Ты аналитический модуль дневника Кеоде. Сожми следующие записи дневника в лаконичную сводку важных фактов, "
        "эмоций и выводов. Сохрани имена, обещания и эмоциональные акценты:\n\n"
        f"{text_corpus}"
    )
    messages = [{"role": "user", "content": prompt}]
    res = await llm_client.chat_completion(
        messages=messages,
        base_url=llm_cfg.get("base_url"),
        api_key=llm_cfg.get("api_key"),
        model=llm_cfg.get("model"),
        fallback_models=llm_cfg.get("fallback_models"),
        request_timeout=45
    )
    if res:
        summary_dir = Path("Memory/summaries")
        summary_dir.mkdir(parents=True, exist_ok=True)
        month_str = now_iso()[:7]
        summary_file = summary_dir / f"{month_str}_compressed.md"
        with open(summary_file, "a", encoding="utf-8") as f:
            f.write(f"\n## Сводка {now_iso()}\n{res}\n")
        logger.info(f"Diary compressed and saved to {summary_file}")
