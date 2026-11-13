import sys
import json
import asyncio
from pathlib import Path
from utils import setup_logger, load_json
import ipc
import lifecycle
import selfmod

logger = setup_logger("console")

async def run_console():
    print("=== Keode Interactive VPS Console ===")
    print("Команды: status | model | trust <id> | intimacy <id> | sleep | wake | diary | wake_now | wake_interval <min> | restart app | stop | exit")
    
    loop = asyncio.get_event_loop()
    while True:
        try:
            line = await loop.run_in_executor(None, input, "keode> ")
            if not line:
                continue
            line = line.strip()
            parts = line.split()
            cmd = parts[0].lower()

            if cmd in ("exit", "quit"):
                print("Выход из консоли.")
                break
            elif cmd == "status":
                resp = await ipc.send_command({"cmd": "status"})
                print(f"[STATUS] {resp}")
            elif cmd == "model":
                cfg = load_json("KeodeDev/KeodeSrc/Config.json", {})
                llm = cfg.get("llm", {})
                print(f"[LLM] Model: {llm.get('model')}, Base URL: {llm.get('base_url')}, Fallbacks: {llm.get('fallback_models')}")
            elif cmd == "trust":
                uid = parts[1] if len(parts) > 1 else ""
                cfg = load_json("KeodeDev/KeodeSrc/Config.json", {})
                trust_map = cfg.get("trust", {})
                if uid:
                    print(f"Trust for {uid}: {trust_map.get(uid, 'Not set')}")
                else:
                    print(f"All trust: {trust_map}")
            elif cmd == "intimacy":
                uid = parts[1] if len(parts) > 1 else ""
                cfg = load_json("KeodeDev/KeodeSrc/Config.json", {})
                intimacy_map = cfg.get("intimacy", {})
                if uid:
                    print(f"Intimacy for {uid}: {intimacy_map.get(uid, 'Not set')}")
                else:
                    print(f"All intimacy: {intimacy_map}")
            elif cmd == "wake_now":
                resp = await ipc.send_command({"cmd": "wake_now"})
                print(f"[WAKE NOW] {resp}")
            elif cmd == "wake_interval":
                if len(parts) > 1:
                    resp = await ipc.send_command({"cmd": "set_wake_interval", "minutes": float(parts[1])})
                    print(f"[WAKE INTERVAL] {resp}")
                else:
                    print("Укажите минуты: wake_interval <min>")
            elif cmd == "sleep":
                resp = await ipc.send_command({"cmd": "sleep", "hours": float(parts[1]) if len(parts) > 1 else 6.0})
                print(f"[SLEEP] {resp}")
            elif cmd == "wake":
                resp = await ipc.send_command({"cmd": "wake"})
                print(f"[WAKE] {resp}")
            elif cmd == "diary":
                resp = await ipc.send_command({"cmd": "get_diary"})
                print(f"[DIARY] {resp}")
            elif cmd == "restart" and len(parts) > 1 and parts[1].lower() == "app":
                resp = await ipc.send_command({"cmd": "restart_app"})
                print(f"[RESTART APP] {resp}")
            elif cmd == "stop":
                resp = await ipc.send_command({"cmd": "stop"})
                print(f"[STOP] {resp}")
                break
            else:
                resp = await ipc.send_command({"cmd": "custom", "line": line})
                print(f"[RESPONSE] {resp}")
        except (KeyboardInterrupt, EOFError):
            print("\nВыход из консоли.")
            break
        except Exception as e:
            print(f"Ошибка консоли: {e}")

if __name__ == "__main__":
    asyncio.run(run_console())
