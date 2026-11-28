import json
import time
import asyncio
import os
from pathlib import Path
from utils import log, load_json, now_iso, cosine_similarity, pack_vec, unpack_vec

_LLM_CFG = {}
_SESSION = None
_LAST_REQUEST_TS = 0
_RPM_WINDOW = []


def configure(cfg):
    global _LLM_CFG, _SESSION
    _LLM_CFG = dict(cfg or {})
    _SESSION = None


def llm_cfg():
    return _LLM_CFG or {}


def _headers():
    cfg = llm_cfg()
    api_key = cfg.get("api_key") or os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
    h = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    extra = cfg.get("extra_headers") or {}
    if isinstance(extra, dict):
        h.update(extra)
    return h


def _url(suffix):
    base = (llm_cfg().get("base_url") or "").rstrip("/")
    return f"{base}/{suffix.lstrip('/')}"


def _models():
    cfg = llm_cfg()
    out = [cfg.get("model")]
    for m in (cfg.get("fallback_models") or []):
        if m and m not in out:
            out.append(m)
    return [m for m in out if m]


def _rate_gate():
    global _RPM_WINDOW
    limit = int(llm_cfg().get("rpm") or 30)
    now = time.time()
    _RPM_WINDOW = [t for t in _RPM_WINDOW if now - t < 60]
    if len(_RPM_WINDOW) >= limit:
        wait = 60 - (now - _RPM_WINDOW[0]) + 0.2
        return max(0.5, wait)
    _RPM_WINDOW.append(now)
    return 0


async def _get_session():
    global _SESSION
    if _SESSION is None or _SESSION.closed:
        import aiohttp
        cfg = llm_cfg()
        timeout = aiohttp.ClientTimeout(total=float(cfg.get("request_timeout") or 60))
        connector = aiohttp.TCPConnector(limit=5)
        _SESSION = aiohttp.ClientSession(timeout=timeout, connector=connector)
    return _SESSION


async def close():
    global _SESSION
    if _SESSION and not _SESSION.closed:
        await _SESSION.close()
    _SESSION = None


async def _post(path, payload, timeout=None):
    wait = _rate_gate()
    if wait:
        await asyncio.sleep(wait)
    session = await _get_session()
    cfg = llm_cfg()
    proxy = cfg.get("proxy") or None
    client_timeout = None
    if timeout:
        import aiohttp
        client_timeout = aiohttp.ClientTimeout(total=float(timeout))
    async with session.post(_url(path), json=payload, headers=_headers(), proxy=proxy, timeout=client_timeout) as resp:
        text = await resp.text()
        if resp.status >= 400:
            raise RuntimeError(f"http {resp.status}: {text[:300]}")
        try:
            return json.loads(text)
        except Exception:
            raise RuntimeError(f"bad json body: {text[:200]}")


async def chat_completion(messages, **overrides):
    cfg = {**llm_cfg(), **overrides}
    payload = {
        "messages": messages,
        "temperature": cfg.get("temperature", 0.9),
        "top_p": cfg.get("top_p", 0.95),
        "max_tokens": cfg.get("max_tokens", 4096),
        "frequency_penalty": cfg.get("frequency_penalty", 0.3),
        "presence_penalty": cfg.get("presence_penalty", 0.3),
        "stream": False,
    }
    for key in ("response_format", "enable_thinking", "thinking"):
        if cfg.get(key) not in (None, False):
            payload[key] = cfg[key]
    if cfg.get("json_mode"):
        payload["response_format"] = {"type": "json_object"}

    models = _models() or [cfg.get("model")]
    last_err = None
    for model in models:
        payload["model"] = model
        for attempt in range(3):
            t0 = time.time()
            try:
                data = await _post("chat/completions", payload, cfg.get("request_timeout"))
                choice = (data.get("choices") or [{}])[0]
                usage = data.get("usage") or {}
                log("LLM", f"model={model} tokens={usage.get('prompt_tokens', '?')}/{usage.get('completion_tokens', '?')} "
                           f"latency={time.time() - t0:.2f}s ok", "LLM")
                return {
                    "content": (choice.get("message") or {}).get("content"),
                    "tool_calls": (choice.get("message") or {}).get("tool_calls"),
                    "role": (choice.get("message") or {}).get("role", "assistant"),
                    "finish": choice.get("finish_reason"),
                    "model": model,
                    "usage": usage,
                }
            except Exception as exc:
                last_err = str(exc)
                log("WARN", f"llm model={model} attempt={attempt + 1} fail: {last_err[:200]}", "LLM")
                if "http 4" in last_err and "http 429" not in last_err and "http 400" not in last_err:
                    break
                await asyncio.sleep(2 ** attempt)
    log("ERROR", f"all llm models failed: {last_err}", "LLM")
    return None


async def chat_with_tools(messages, tools, **overrides):
    payload = {"messages": messages, "tools": tools, "tool_choice": "auto"}
    cfg = {**llm_cfg(), **overrides}
    payload["temperature"] = cfg.get("temperature", 0.9)
    payload["max_tokens"] = cfg.get("max_tokens", 4096)
    models = _models()
    last_err = None
    for model in models:
        payload["model"] = model
        for attempt in range(2):
            t0 = time.time()
            try:
                data = await _post("chat/completions", payload, cfg.get("request_timeout"))
                choice = (data.get("choices") or [{}])[0]
                usage = data.get("usage") or {}
                log("LLM", f"tools model={model} tokens={usage.get('prompt_tokens', '?')}/{usage.get('completion_tokens', '?')} "
                           f"latency={time.time() - t0:.2f}s", "LLM")
                return choice.get("message") or {}
            except Exception as exc:
                last_err = str(exc)
                log("WARN", f"tools llm model={model} attempt={attempt + 1} fail: {last_err[:200]}", "LLM")
                await asyncio.sleep(2 ** attempt)
    log("ERROR", f"tools call failed everywhere: {last_err}", "LLM")
    return None


_EMBED_CACHE = {}


async def embeddings(texts):
    if not texts:
        return []
    cfg = llm_cfg()
    model = cfg.get("embedding_model") or "text-embedding-3-small"
    try:
        data = await _post("embeddings", {"input": texts, "model": model}, 30)
        rows = sorted(data.get("data") or [], key=lambda r: r.get("index", 0))
        vecs = [r.get("embedding") for r in rows]
        if len(vecs) == len(texts) and all(isinstance(v, list) for v in vecs):
            return vecs
        raise RuntimeError("bad embedding shape")
    except Exception as exc:
        log("WARN", f"embeddings api unavailable ({str(exc)[:120]}), tfidf fallback", "MEM")
        return [tfidf_vec(t) for t in texts]


def tfidf_vec(text):
    from utils import tokenize, STOPWORDS
    toks = [t for t in tokenize(text) if t not in STOPWORDS and len(t) > 1]
    counts = {}
    for t in toks:
        counts[t] = counts.get(t, 0) + 1
    total = max(len(toks), 1)
    return {t: c / total for t, c in counts.items()}


async def embed_or_tfidf(text):
    if not text:
        return None
    key = text[:400]
    if key in _EMBED_CACHE:
        return _EMBED_CACHE[key]
    try:
        vecs = await embeddings([key])
        vec = vecs[0] if vecs else None
    except Exception:
        vec = None
    if vec is None:
        vec = tfidf_vec(key)
    _EMBED_CACHE[key] = vec
    return vec


def similarity(a, b):
    if isinstance(a, dict) or isinstance(b, dict):
        from utils import vec_dot_sparse
        return vec_dot_sparse(a or {}, b or {})
    return cosine_similarity(a or [], b or [])


async def summarize(text, instruction):
    out = await chat_completion([
        {"role": "system", "content": instruction},
        {"role": "user", "content": text[:12000]},
    ], json_mode=False, temperature=0.4)
    return (out or {}).get("content") or ""
