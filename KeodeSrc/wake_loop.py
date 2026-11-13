import time
import random
import asyncio
import datetime
from utils import setup_logger, now_iso
import sleep_loop

logger = setup_logger("wake")

def next_interval(cfg, settings):
    w_cfg = settings.get("wake_loop", {})
    min_m = w_cfg.get("min_minutes", 10)
    max_m = w_cfg.get("max_minutes", 25)
    return random.uniform(min_m, max_m) * 60

def build_autonomous_context(memory, config, settings):
    now_dt = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    mood = config.get("mood", "neutral")
    energy = config.get("energy", 80)
    trust = config.get("trust", {})
    intimacy = config.get("intimacy", {})
    working_mem = memory.get_working_memory()
    recent_diary = memory.get_recent_diary(limit=3)
    recent_msgs = memory.get_recent_messages(limit=10)
    fewshot = memory.get_fewshot_pairs(limit=3)
    known_groups = config.get("known_groups", [])
    pending = config.get("pending_actions", [])
    owner_id = settings.get("owner_id")
    last_seen_owner = config.get("last_seen_owner")

    ctx = (
        f"Текущее время: {now_dt}\n"
        f"Состояние: настроение={mood}, энергия={energy}/100\n"
        f"Топ доверия: {trust}\n"
        f"Топ близости: {intimacy}\n"
        f"Хозяин ID: {owner_id}, последний контакт: {last_seen_owner}\n"
        f"Рабочая память:\n{working_mem}\n\n"
        f"Последние заметки дневника:\n" + "\n".join([f"- {d['date']}: {d['text']}" for d in recent_diary]) + "\n\n"
        f"Последние сообщения в чатах:\n" + "\n".join([f"- [{m['chat_id']}] {'Кеоде' if m['is_from_me'] else m['sender_id']}: {m['text']}" for m in recent_msgs]) + "\n\n"
        f"Известные группы: {len(known_groups)}\n"
        f"Отложенные действия: {pending}\n"
    )
    return ctx

async def run_wake_tick(main_instance):
    config = main_instance.config
    settings = main_instance.settings
    memory = main_instance.memory
    ai_engine = main_instance.ai_engine

    if sleep_loop.is_sleeping(config):
        logger.info("[TICK] Skipping: Keode is currently sleeping.")
        if random.random() < 0.3:
            logger.info("[TICK] Dream cycle triggered during sleep.")
            recent_d = memory.get_recent_diary(limit=3)
            if recent_d:
                dream_prompt = "Ты спишь и видишь сон на основе своих дневников. Сформулируй одну короткую мысль/сон (до 100 знаков)."
                resp = await ai_engine.generate_autonomous_thought(dream_prompt)
                if resp and resp.get("reply"):
                    memory.append_diary(f"Сон: {resp['reply']}")
        return

    energy = config.get("energy", 80)
    if energy < 15 and random.random() < 0.7:
        logger.info("[TICK] Low energy (<15), resting.")
        return

    wake_state = config.setdefault("wake_state", {})
    idle_ticks = wake_state.get("consecutive_idle_ticks", 0)

    ctx_text = build_autonomous_context(memory, config, settings)
    system_msg = (
        "Ты Кеоде. Ты проснулась в своем автономном цикле (wake_loop). Никто тебя прямо сейчас не звал.\n"
        "Оцени обстановку и реши, чем заняться. Можешь:\n"
        "- написать хозяину или в чат (send_message)\n"
        "- поискать что-то интересное в сети (web_search)\n"
        "- зайти в группу (join_group)\n"
        "- почитать чат (read_chat)\n"
        "- поставить реакцию (react)\n"
        "- уйти в оффлайн (go_offline)\n"
        "- лечь спать (start_sleep)\n"
        "- или ничего не делать (reply: null, actions: [])\n"
        "Отвечай ТОЛЬКО валидным JSON согласно схеме."
    )
    if idle_ticks >= 3:
        system_msg += "\nТебе уже давно скучно (несколько пустых циклов). Займись чем-нибудь любопытным (сеть, чтение, мысль)!"

    prompt = f"{system_msg}\n\n[КОНТЕКСТ ДЛЯ АНАЛИЗА]:\n{ctx_text}"
    response_payload = await ai_engine.generate_autonomous_thought(prompt)

    if not response_payload:
        logger.info("[TICK] No response or parse error from LLM.")
        wake_state["consecutive_idle_ticks"] = idle_ticks + 1
        return

    actions = response_payload.get("actions", [])
    reply = response_payload.get("reply")
    diary_note = response_payload.get("diary_note")
    mood = response_payload.get("mood")
    energy_delta = response_payload.get("energy_delta", 0)

    if mood:
        config["mood"] = mood
    config["energy"] = max(5, min(100, energy + energy_delta - 1))

    if diary_note:
        memory.append_diary(diary_note)

    executed_count = 0
    if actions:
        for act in actions:
            res = await ai_engine.dispatch_action(act, is_owner_user=True, is_group=False)
            logger.info(f"[ACTION EXEC] {act.get('tool')} -> {res}")
            executed_count += 1

    if reply:
        owner_id = settings.get("owner_id")
        await main_instance.send_message_via_app(owner_id, reply)
        executed_count += 1

    if executed_count > 0:
        wake_state["consecutive_idle_ticks"] = 0
    else:
        wake_state["consecutive_idle_ticks"] = idle_ticks + 1

    wake_state["last_tick_at"] = now_iso()
    logger.info(f"[TICK] Completed. Executed: {executed_count}, mood={config.get('mood')}, energy={config.get('energy')}")

async def start_wake_loop(main_instance):
    logger.info("Starting autonomous wake loop...")
    while True:
        try:
            interval = next_interval(main_instance.config, main_instance.settings)
            main_instance.config.setdefault("wake_state", {})["next_tick_at"] = (datetime.datetime.now() + datetime.timedelta(seconds=interval)).isoformat()
            await asyncio.sleep(interval)
            await run_wake_tick(main_instance)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Error in wake_loop tick: {e}", exc_info=True)
            await asyncio.sleep(60)
