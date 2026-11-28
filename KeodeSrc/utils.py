import os
import sys
import json
import time
import math
import logging
import asyncio
import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
SRC = Path(__file__).resolve().parent

LOGS_DIR = ROOT / "Memory" / "Logs"
DIARY_DIR = ROOT / "Memory" / "diary"
SUMMARIES_DIR = ROOT / "Memory" / "summaries"
PATCHES_DIR = SRC / "patches"
BACKUPS_DIR = SRC / "backups"

TAGS = (
    "INFO", "WARN", "ERROR", "MSG", "REPLY", "ACTION", "SHELL", "ROOT",
    "BROWSER", "LIFECYCLE", "SELFMOD", "LEARN", "SLEEP", "LLM", "MEM", "DIARY",
)

_LOG_CACHE = {}
_START_TS = time.time()


def ensure_dirs():
    for d in (LOGS_DIR, DIARY_DIR, DIARY_DIR / "raw", DIARY_DIR / "compressed", SUMMARIES_DIR, PATCHES_DIR, BACKUPS_DIR, ROOT / "Memory"):
        d.mkdir(parents=True, exist_ok=True)


ensure_dirs()


def _logger_for(suffix):
    key = suffix or "keode"
    if key in _LOG_CACHE:
        return _LOG_CACHE[key]
    lg = logging.getLogger(f"keode.{key}")
    lg.setLevel(logging.INFO)
    lg.propagate = False
    if not lg.handlers:
        stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        fname = LOGS_DIR / (f"{stamp}_{key}.log" if key != "keode" else f"{stamp}.log")
        try:
            fh = logging.FileHandler(fname, encoding="utf-8")
        except Exception:
            fh = logging.FileHandler(LOGS_DIR / "fallback.log", encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(message)s"))
        lg.addHandler(fh)
        if key == "keode":
            sh = logging.StreamHandler(sys.stdout)
            sh.setFormatter(logging.Formatter("%(message)s"))
            lg.addHandler(sh)
    _LOG_CACHE[key] = lg
    return lg


def _now_str():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def log(level, msg, tag="INFO", channel=None):
    level = str(level).upper()
    if level not in TAGS:
        level = "INFO"
    line = f"[{_now_str()}] [{level}] [{tag}] {msg}"
    _logger_for(channel).info(line)
    return line


def log_msg(chat_id, user, text, sender_id=None):
    return log("MSG", f'[chat={chat_id} user={user} id={sender_id}] "{_clip(text)}"', "MSG")


def log_reply(chat_id, text, msg_id=None):
    return log("REPLY", f'[chat={chat_id} msg={msg_id}] "{_clip(text)}"', "REPLY")


def log_action(tool, args_summary, result_status):
    return log("ACTION", f"{tool} args={_clip(args_summary, 120)} -> {result_status}", "ACTION")


def log_llm(model, prompt_tokens, completion_tokens, latency, status="ok"):
    return log("LLM", f"model={model} tokens={prompt_tokens}/{completion_tokens} latency={latency:.2f}s {status}", "LLM")


def log_shell(cmd, rc, output_len):
    return log("SHELL", f"cmd={_clip(cmd, 120)} rc={rc} out={output_len}b", "SHELL", "shell")


def log_root(cmd, rc):
    return log("ROOT", f"cmd={_clip(cmd, 120)} rc={rc}", "ROOT", "root")


def log_browser(action, detail):
    return log("BROWSER", f"{action} {_clip(detail, 120)}", "BROWSER", "browser")


def log_selfmod(action, detail):
    return log("SELFMOD", f"{action} {_clip(detail, 200)}", "SELFMOD", "selfmod")


def log_sleep(action, detail):
    return log("SLEEP", f"{action} {_clip(detail, 200)}", "SLEEP", "sleep")


def log_learn(action, detail):
    return log("LEARN", f"{action} {_clip(detail, 200)}", "LEARN", "learn")


def log_lifecycle(action, detail):
    return log("INFO", f"{action} {_clip(detail, 200)}", "LIFECYCLE")


def _clip(text, n=160):
    if text is None:
        return ""
    s = str(text).replace("\n", "\\n")
    return s if len(s) <= n else s[:n] + "..."


def mask_api_key(key):
    if not key:
        return "<none>"
    s = str(key)
    if len(s) <= 4:
        return "****"
    return f"sk-...{s[-4:]}"


def scrub(text):
    if not isinstance(text, str):
        text = str(text)
    out = text
    for m in _key_holders():
        if m and len(m) > 6:
            out = out.replace(m, mask_api_key(m))
    import re
    out = re.sub(r"sk-[A-Za-z0-9_\-]{6,}", "sk-***", out)
    out = re.sub(r'("api_key"\s*:\s*")[^"]+(")', r"\1***\2", out)
    return out


_KEY_HOLDERS = []


def _key_holders():
    return _KEY_HOLDERS


def register_secret(value):
    if value and value not in _KEY_HOLDERS:
        _KEY_HOLDERS.append(value)


def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default if default is not None else {}


def save_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    _safe_chmod(p)


def _safe_chmod(p):
    if os.name == "nt":
        return
    try:
        os.chmod(p, 0o600)
    except Exception:
        pass


def safe_json(obj):
    try:
        return json.dumps(obj, ensure_ascii=False)
    except Exception:
        return json.dumps({"error": "unserializable"})


def parse_json_loose(text):
    if text is None:
        return None
    if isinstance(text, (dict, list)):
        return text
    s = str(text).strip()
    if not s:
        return None
    if s.startswith("```"):
        s = s.strip("`")
        if s.lower().startswith("json"):
            s = s[4:]
        s = s.strip()
    try:
        return json.loads(s)
    except Exception:
        pass
    depth = 0
    start = None
    for i, ch in enumerate(s):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start is not None:
                candidate = s[start:i + 1]
                try:
                    return json.loads(candidate)
                except Exception:
                    start = None
    return None


def now_ts():
    return int(time.time())


def now_mono():
    return time.time()


def now_iso():
    return datetime.datetime.now().isoformat(timespec="seconds")


def local_tz(settings=None):
    tzname = "Asia/Novokuznetsk"
    try:
        tzname = ((settings or {}).get("sleep_window") or {}).get("tz", tzname)
    except Exception:
        pass
    try:
        return ZoneInfo(tzname)
    except Exception:
        return None


def local_now(settings=None):
    tz = local_tz(settings)
    if tz:
        return datetime.datetime.now(tz)
    return datetime.datetime.now()


def parse_hhmm(value, default=(23, 0)):
    try:
        h, m = str(value).split(":")
        return int(h), int(m)
    except Exception:
        return default


def date_str(dt=None):
    return (dt or datetime.datetime.now()).strftime("%Y-%m-%d")


def month_str(dt=None):
    return (dt or datetime.datetime.now()).strftime("%Y-%m")


def clamp(value, lo, hi):
    try:
        v = float(value)
    except Exception:
        v = lo
    return max(lo, min(hi, v))


def clamp_int(value, lo, hi):
    try:
        v = int(round(float(value)))
    except Exception:
        v = lo
    return max(lo, min(hi, v))


def rand_in(a, b):
    import random
    return random.uniform(float(a), float(b))


def rand_int_in(a, b):
    import random
    return random.randint(int(a), int(b))


def cosine_similarity(v1, v2):
    if not v1 or not v2:
        return 0.0
    n = min(len(v1), len(v2))
    if n == 0:
        return 0.0
    dot = 0.0
    n1 = 0.0
    n2 = 0.0
    for i in range(n):
        a = float(v1[i])
        b = float(v2[i])
        dot += a * b
        n1 += a * a
        n2 += b * b
    if n1 <= 0.0 or n2 <= 0.0:
        return 0.0
    return dot / (math.sqrt(n1) * math.sqrt(n2))


def pack_vec(vec):
    if vec is None:
        return None
    import struct
    clean = [float(x) for x in vec]
    return struct.pack(f"<{len(clean)}f", *clean)


def unpack_vec(blob):
    if not blob:
        return None
    import struct
    try:
        n = len(blob) // 4
        return list(struct.unpack(f"<{n}f", blob[: n * 4]))
    except Exception:
        return None


async def retry(times=3, base_delay=1.0, factor=2.0, exceptions=(Exception,)):
    def deco(fn):
        async def wrapper(*args, **kwargs):
            delay = base_delay
            last = None
            for attempt in range(times):
                try:
                    return await fn(*args, **kwargs)
                except exceptions as exc:
                    last = exc
                    if attempt < times - 1:
                        await asyncio.sleep(delay)
                        delay *= factor
            raise last
        return wrapper
    return deco


def tokenize(text):
    import re
    if not text:
        return []
    return re.findall(r"[а-яёa-z0-9]+", str(text).lower())


STOPWORDS = {
    "и", "в", "во", "не", "что", "он", "на", "я", "с", "со", "как", "а", "то",
    "все", "она", "так", "его", "но", "да", "ты", "к", "у", "же", "вы", "за",
    "бы", "по", "только", "ее", "мне", "было", "вот", "от", "меня", "еще", "нет",
    "о", "из", "ему", "теперь", "когда", "даже", "ну", "вдруг", "ли", "если",
    "уже", "или", "ни", "быть", "был", "до", "них", "ее", "я", "the", "a", "an",
    "and", "or", "to", "of", "in", "is", "it", "was", "for", "on", "are", "with",
}


def tfidf_vector(text, idf=None):
    toks = [t for t in tokenize(text) if t not in STOPWORDS and len(t) > 1]
    if not toks:
        return {}
    tf = {}
    for t in toks:
        tf[t] = tf.get(t, 0) + 1
    total = len(toks)
    vec = {}
    for t, c in tf.items():
        w = (c / total) * (idf.get(t, 1.0) if idf else 1.0 + math.log(1 + total / max(c, 1)))
        vec[t] = w
    return vec


def vec_dot_sparse(a, b):
    if not a or not b:
        return 0.0
    common = a.keys() & b.keys()
    dot = sum(a[k] * b[k] for k in common)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return dot / (na * nb)


def tail_lines(path, n=40):
    p = Path(path)
    if not p.exists():
        return []
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
        return [ln.rstrip("\n") for ln in lines[-n:]]
    except Exception as exc:
        return [f"error reading {path}: {exc}"]


def newest_logs(limit=12, channel=None):
    if not LOGS_DIR.exists():
        return []
    pat = f"*_{channel}.log" if channel else "*.log"
    files = sorted(LOGS_DIR.glob(pat), key=lambda x: x.stat().st_mtime, reverse=True)
    return [str(f) for f in files[:limit]]


def uptime_str():
    return f"{time.time() - _START_TS:.0f}s"


def setup_logger(name, *args, **kwargs):
    return _logger_for(name)
