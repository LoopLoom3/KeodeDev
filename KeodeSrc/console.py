import sys
import json
import asyncio
from pathlib import Path
from utils import setup_logger, load_json, save_json
import ipc
import lifecycle

logger = setup_logger("console")

async def run_console():
    print("╔════════════════════════════════════╗")
    print("║  Keode Interactive VPS Console    ║")
    print("╚════════════════════════════════════╝")
    print()
    print("Commands:")
    print("  status              — Show Keode status")
    print("  model               — Show LLM model config")
    print("  model <name>        — Change LLM model (hot-reload)")
    print("  trust <uid>         — Get trust value")
    print("  intimacy <uid>      — Get intimacy value")
    print("  sleep               — Show sleep status")
    print("  sleep now <hours>   — Go to sleep")
    print("  wake                — Wake up")
    print("  wake_now            — Trigger wake tick")
    print("  wake_interval <min> — Set wake loop interval")
    print("  diary               — Show recent diary")
    print("  restart app         — Restart KeodeApp")
    print("  stop                — Graceful shutdown")
    print("  exit                — Exit console")
    print()
    
    loop = asyncio.get_event_loop()
    
    while True:
        try:
            line = await loop.run_in_executor(None, input, "keode> ")
            
            if not line:
                continue
            
            line = line.strip()
            if not line:
                continue
            
            parts = line.split()
            cmd = parts[0].lower()
            
            if cmd in ("exit", "quit"):
                print("Goodbye!")
                break
            
            elif cmd == "status":
                resp = await ipc.send_command({"cmd": "status"})
                if resp:
                    print(f"Status: {json.dumps(resp, indent=2)}")
            
            elif cmd == "model":
                cfg = load_json("KeodeSrc/Config.json", {})
                llm = cfg.get("llm", {})
                print(f"Model: {llm.get('model')}")
                print(f"Base URL: {llm.get('base_url')}")
                print(f"Fallbacks: {llm.get('fallback_models')}")
            
            elif cmd == "trust":
                if len(parts) > 1:
                    uid = parts[1]
                    cfg = load_json("KeodeSrc/Config.json", {})
                    trust_map = cfg.get("trust", {})
                    print(f"Trust for {uid}: {trust_map.get(uid, 'not_set')}")
                else:
                    cfg = load_json("KeodeSrc/Config.json", {})
                    print(f"Trust map: {cfg.get('trust', {})}")
            
            elif cmd == "intimacy":
                if len(parts) > 1:
                    uid = parts[1]
                    cfg = load_json("KeodeSrc/Config.json", {})
                    intimacy_map = cfg.get("intimacy", {})
                    print(f"Intimacy for {uid}: {intimacy_map.get(uid, 'not_set')}")
                else:
                    cfg = load_json("KeodeSrc/Config.json", {})
                    print(f"Intimacy map: {cfg.get('intimacy', {})}")
            
            elif cmd == "sleep":
                if len(parts) > 1 and parts[1].lower() == "now":
                    hours = float(parts[2]) if len(parts) > 2 else 6.0
                    resp = await ipc.send_command({"cmd": "sleep", "hours": hours})
                    print(f"Sleep: {resp}")
                else:
                    cfg = load_json("KeodeSrc/Config.json", {})
                    sleep_state = cfg.get("sleep_state", {})
                    print(f"Is sleeping: {sleep_state.get('is_sleeping')}")
                    print(f"Wake at: {sleep_state.get('wake_at')}")
            
            elif cmd == "wake":
                resp = await ipc.send_command({"cmd": "wake"})
                print(f"Wake: {resp}")
            
            elif cmd == "wake_now":
                resp = await ipc.send_command({"cmd": "wake_now"})
                print(f"Wake now: {resp}")
            
            elif cmd == "wake_interval":
                if len(parts) > 1:
                    try:
                        mins = float(parts[1])
                        resp = await ipc.send_command({"cmd": "set_wake_interval", "minutes": mins})
                        print(f"Wake interval: {resp}")
                    except:
                        print("Invalid minutes value")
            
            elif cmd == "diary":
                resp = await ipc.send_command({"cmd": "get_diary"})
                if resp and resp.get("status") == "ok":
                    for entry in resp.get("entries", []):
                        print(f"[{entry.get('date')}] {entry.get('content', '')[:80]}")
            
            elif cmd == "restart" and len(parts) > 1 and parts[1].lower() == "app":
                resp = await ipc.send_command({"cmd": "restart_app"})
                print(f"App restart: {resp}")
            
            elif cmd == "stop":
                resp = await ipc.send_command({"cmd": "stop"})
                print(f"Stop: {resp}")
                break
            
            else:
                print(f"Unknown command: {cmd}")
        
        except (KeyboardInterrupt, EOFError):
            print("\nGoodbye!")
            break
        except Exception as e:
            print(f"Error: {e}")

if __name__ == "__main__":
    try:
        asyncio.run(run_console())
    except KeyboardInterrupt:
        pass
    except Exception as e:
        logger.error(f"Console error: {e}", exc_info=True)
        sys.exit(1)
