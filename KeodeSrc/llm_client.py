import json
import time
import asyncio
import aiohttp
from utils import setup_logger, mask_api_key

logger = setup_logger("llm_client")

async def chat_completion(messages, base_url, api_key, model, fallback_models=None, temperature=0.7, max_tokens=2048, request_timeout=60, extra_headers=None, proxy=None, json_mode=False, **kwargs):
    models_to_try = [model] + (fallback_models or [])
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    if extra_headers and isinstance(extra_headers, dict):
        headers.update(extra_headers)

    payload = {
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        **kwargs
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    timeout = aiohttp.ClientTimeout(total=request_timeout)
    last_error = None

    for m in models_to_try:
        payload["model"] = m
        for attempt in range(3):
            try:
                async with aiohttp.ClientSession(timeout=timeout) as session:
                    async with session.post(url, headers=headers, json=payload, proxy=proxy) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            content = data["choices"][0]["message"]["content"]
                            return content
                        err_text = await resp.text()
                        logger.warning(f"LLM error {resp.status} for model {m} (attempt {attempt+1}): {err_text[:200]}")
                        if resp.status in (429, 500, 502, 503, 504):
                            await asyncio.sleep(2 ** attempt)
                            continue
                        last_error = f"HTTP {resp.status}: {err_text[:200]}"
                        break
            except Exception as e:
                logger.warning(f"LLM request failed for {m} (attempt {attempt+1}): {e}")
                last_error = str(e)
                await asyncio.sleep(2 ** attempt)
    logger.error(f"All LLM models failed. Last error: {last_error}")
    return None

async def chat_json(messages, base_url, api_key, model, fallback_models=None, request_timeout=60, extra_headers=None, proxy=None, **kwargs):
    content = await chat_completion(
        messages=messages,
        base_url=base_url,
        api_key=api_key,
        model=model,
        fallback_models=fallback_models,
        request_timeout=request_timeout,
        extra_headers=extra_headers,
        proxy=proxy,
        json_mode=True,
        **kwargs
    )
    if not content:
        retry_messages = list(messages) + [{"role": "user", "content": "Ошибка формата. Ответь ТОЛЬКО валидным JSON без markdown."}]
        content = await chat_completion(
            messages=retry_messages,
            base_url=base_url,
            api_key=api_key,
            model=model,
            fallback_models=fallback_models,
            request_timeout=request_timeout,
            extra_headers=extra_headers,
            proxy=proxy,
            json_mode=True,
            **kwargs
        )
    return content

async def chat_with_tools(messages, tools, base_url, api_key, model, fallback_models=None, request_timeout=60, extra_headers=None, proxy=None, **kwargs):
    return await chat_completion(
        messages=messages,
        base_url=base_url,
        api_key=api_key,
        model=model,
        fallback_models=fallback_models,
        request_timeout=request_timeout,
        extra_headers=extra_headers,
        proxy=proxy,
        tools=tools,
        **kwargs
    )

async def embeddings(texts, base_url=None, api_key=None, model="text-embedding-3-small", extra_headers=None, proxy=None):
    if base_url and api_key:
        try:
            url = f"{base_url.rstrip('/')}/embeddings"
            headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
            if extra_headers:
                headers.update(extra_headers)
            timeout = aiohttp.ClientTimeout(total=30)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, headers=headers, json={"input": texts, "model": model}, proxy=proxy) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return [item["embedding"] for item in data.get("data", [])]
        except Exception as e:
            logger.warning(f"Embedding API failed, using fallback: {e}")
    return [fallback_embedding(t) for t in texts]

def fallback_embedding(text):
    dim = 64
    vec = [0.0] * dim
    if not text:
        return vec
    words = text.lower().split()
    for w in words:
        h = abs(hash(w))
        idx = h % dim
        vec[idx] += 1.0
    norm = sum(x * x for x in vec) ** 0.5
    if norm > 0:
        vec = [x / norm for x in vec]
    return vec
