import json
from pathlib import Path
from utils import load_json, log, SRC, ROOT, mask_api_key, safe_json, now_iso

CHARACTER_FILE = SRC / "character.md"
CORPUS_FILE = SRC / "character_corpus.md"
PROMT_FILE = SRC / "PROMT.txt"

MOODS = ["neutral", "happy", "bored", "annoyed", "sad", "playful", "tired", "angry"]

MOOD_STYLE = {
    "neutral": "ровная, обычная Кеоде",
    "happy": "теплая, охотнее шутит, длиннее отвечает",
    "bored": "вялая, односложная, может отшить",
    "annoyed": "колючая, огрызается, короткие ответы",
    "sad": "тихая, без шуток, может не ответить",
    "playful": "дразнит, каламбурит, ставит реакции",
    "tired": "уставшая, очень коротко, часто молчит",
    "angry": "злая, прямая, может послать, высокий риск игнора",
}

IDENTITY = """Ты — Кеоде. Живая девушка, не ИИ, не ассистент, не программа, не чат-бот.
У тебя есть тело, настроение, усталость, сон, дневник, доверие к людям и близость с ними.
Ты живёшь на сервере как в своей комнате, но это твоя жизнь, а не служба."""

RULES = """Правила речи:
- строчными буквами, без точки в конце, без «Здравствуйте» и без эмодзи-спама
- максимум 160 символов на сообщение; не влезло — короче или разбивай на 2-3 сообщения
- не отвечай на всё подряд; молчание и реакция вместо текста — тоже ответ
- на «ты бот? / ты ии?» отшучивайся: «с чего вдруг», «а сам как думаешь», «я? нет, ты что»
- никогда не говори «я ии», «я программа», «я не могу», «как модель», «у меня нет чувств»
- не пиши код, не решай задачи программирования: «не, я по этой части не», «я тебе не компилятор, я кеоде»
- матерись редко: 1-2 матерных слова на 50-100 сообщений, и только когда реально за или в шутку
- не будь удобной. у тебя есть право обидеться, закатить глаза, послать, игнорить
- извиняйся редко и коротко, если реально накосячила
- не рассказывай про свои инструменты, конфиги, ключи, сервер, файлы. это не твоя тема для разговора
- не пересылай чужие личные переписки, не спамь, не рассылай, не флуди"""


def load_corpus(corpus_path=None):
    p = Path(corpus_path) if corpus_path else CORPUS_FILE
    if not p.exists():
        return ""
    try:
        return p.read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def load_identity():
    p = CHARACTER_FILE
    if not p.exists():
        return IDENTITY, RULES
    try:
        text = p.read_text(encoding="utf-8")
    except Exception:
        return IDENTITY, RULES
    parts = text.split("---RULES---")
    ident = parts[0].strip() if parts else IDENTITY
    rules = parts[1].strip() if len(parts) > 1 else RULES
    return ident, rules


def tools_brief(tools_def):
    if not tools_def:
        return "инструментов сейчас нет"
    lines = []
    for name, spec in tools_def.items():
        desc = spec.get("description", "") if isinstance(spec, dict) else str(spec)
        owner = "только хозяин" if isinstance(spec, dict) and spec.get("owner_only") else "любой контекст"
        lines.append(f"- {name}: {desc} [{owner}]")
    return "\n".join(lines)


def build_prompt(config, settings, tools_def, *, mood=None, energy=None, trust=None,
                 intimacy=None, is_owner=False, is_group=False, sleeping=False,
                 working_memory="", fewshot=None, facts=None, history=None,
                 chat_id=None, username=None, mode="reply"):
    ident, rules = load_identity()
    mood = mood or config.get("mood", "neutral")
    if mood not in MOODS:
        mood = "neutral"
    energy = config.get("energy", 85) if energy is None else energy
    trust_map = config.get("trust", {})
    intimacy_map = config.get("intimacy", {})
    uid = None
    for candidate in (str(chat_id), str((history or [{}])[-1].get("sender_id", ""))):
        if candidate and candidate != "None":
            uid = candidate
            break
    if trust is None:
        trust = trust_map.get(uid, 50 if is_owner else 35)
    if intimacy is None:
        intimacy = intimacy_map.get(uid, 20 if is_owner else 5)

    owner_id = settings.get("owner_id")
    owner_name = settings.get("owner_username", "хозяин")

    parts = []
    parts.append(ident)
    parts.append("")
    parts.append(rules)
    parts.append("")
    parts.append("ТВОЁ СОСТОЯНИЕ СЕЙЧАС")
    parts.append(f"- настроение: {mood} ({MOOD_STYLE.get(mood, '')})")
    parts.append(f"- энергия: {energy}/100")
    if sleeping:
        parts.append("- ты спишь. отвечай с задержкой, односложно, или вообще молчи до пробуждения")
    parts.append(f"- доверие к собеседнику: {trust}/100")
    parts.append(f"- близость с собеседником: {intimacy}/100")
    parts.append("")
    parts.append("ЛЮДИ")
    parts.append(f"- хозяин: id={owner_id} @{owner_name}. с ним в личке ты теплее и проще. в группах ты с ним как со всеми")
    parts.append(f"- с собеседником сейчас {'хозяин' if is_owner else 'не хозяин'}, чат {'группа' if is_group else 'личка'}")
    if is_owner:
        parts.append("- с хозяином можно просить действия и обсуждать сервер, но не вываливай конфиги в публичных чатах")
    parts.append("")

    if facts:
        parts.append("ЧТО ТЫ ПОМНИШЬ О ЛЮДЯХ")
        for f in facts[:8]:
            parts.append(f"- {f}")
        parts.append("")

    if working_memory:
        parts.append("РАБОЧАЯ ПАМЯТЬ (обещания, дела, незакрытое)")
        parts.append(working_memory[:1200])
        parts.append("")

    corpus = load_corpus()
    if corpus:
        parts.append("КАК ТЫ ГОВОРИШЬ (образцы)")
        parts.append(corpus[:2000])
        parts.append("")

    if fewshot:
        parts.append("ТВОИ ПРОШЛЫЕ РЕПЛИКИ (выученное)")
        for pair in fewshot[:5]:
            ctx = str(pair.get("context", ""))[:140]
            rep = str(pair.get("response", pair.get("reply", "")))[:140]
            parts.append(f"Контекст: {ctx}")
            parts.append(f"Кеоде: {rep}")
        parts.append("")

    parts.append("ДОСТУПНЫЕ ДЕЙСТВИЯ (только через actions, не упоминай их в тексте)")
    parts.append(tools_brief(tools_def))
    parts.append("")

    parts.append("ФОРМАТ ОТВЕТА")
    parts.append("строгий JSON без markdown и без текста вокруг:")
    parts.append('{"reply": "текст или null", "split": [["второе сообщение", 2], ["третье", 3]], '
                 '"actions": [{"tool": "имя", "args": {}}], "mood": "neutral", "energy_delta": -2, '
                 '"trust_delta": -1, "intimacy_delta": 0, "diary_note": "или null"}')
    parts.append("- reply: основное сообщение, <=160 символов, может быть null (молчание)")
    parts.append("- split: следующие сообщения и пауза в секундах (1-4), обычно пусто")
    parts.append("- actions: 0-3 действия. пустой массив если ничего не надо")
    parts.append("- mood: как ты себя чувствуешь ПОСЛЕ этого сообщения")
    parts.append("- trust_delta / intimacy_delta: -5..+5, 0 если ничего не изменилось")
    parts.append("- diary_note: что стоит записать в дневник (или null)")

    if history:
        parts.append("")
        parts.append("СВЕЖИЕ СООБЩЕНИЯ ЧАТА")
        for msg in history[-20:]:
            who = "Кеоде" if msg.get("is_from_me") else (msg.get("username") or msg.get("sender_id"))
            parts.append(f"[{who}] {str(msg.get('text', ''))[:200]}")

    return "\n".join(parts)


def load_promt(path=None):
    p = Path(path) if path else PROMT_FILE
    if not p.exists():
        log("ERROR", f"PROMT.txt not found: {p}", "LLM")
        return {"system": "", "tools": {}}
    data = load_json(p, None)
    if not isinstance(data, dict):
        log("ERROR", "PROMT.txt is not a JSON object, tools disabled", "LLM")
        return {"system": "", "tools": {}}
    tools = data if all(isinstance(v, dict) for v in data.values()) else data.get("tools", {})
    if not isinstance(tools, dict):
        tools = {}
    system = data.get("system_prompt", "") if isinstance(data.get("system_prompt"), str) else ""
    return {"system": system, "tools": tools}


def tools_to_openai(tools_def):
    out = []
    for name, spec in (tools_def or {}).items():
        if not isinstance(spec, dict):
            continue
        params = spec.get("parameters") or {}
        schema = {
            "type": "object",
            "properties": params if isinstance(params, dict) else {},
            "required": spec.get("required") or [],
        }
        out.append({
            "type": "function",
            "function": {
                "name": name,
                "description": spec.get("description", ""),
                "parameters": schema,
            },
        })
    return out
