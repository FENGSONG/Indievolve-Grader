"""
统一 LLM 调用层：支持 OpenRouter 统一接口 + 各家原生 API
"""
import base64
import time
import asyncio
import httpx
from backend.config import MODELS, OPENROUTER_API_URL

# 并发信号量，防止触发 rate limit
_semaphore = asyncio.Semaphore(4)


async def call_model(
    model_name: str,
    image_base64: str,
    prompt: str,
    provider: str,
    api_keys: dict,
    system_prompt: str = "",
) -> dict:
    """
    统一调用入口。
    返回: {text, input_tokens, output_tokens, elapsed, cost, error}
    """
    async with _semaphore:
        if provider == "openrouter":
            return await _call_openrouter(model_name, image_base64, prompt, api_keys.get("openrouter", ""), system_prompt)
        else:
            cfg = MODELS[model_name]
            api_type = cfg["native"]["api_type"]
            if api_type == "anthropic":
                return await _call_anthropic(model_name, image_base64, prompt, api_keys.get("anthropic", ""), system_prompt)
            elif api_type == "google":
                return await _call_google(model_name, image_base64, prompt, api_keys.get("google", ""), system_prompt)
            else:  # openai_compatible (Qwen, GLM)
                key_name = "dashscope" if "Qwen" in model_name else "zhipu"
                return await _call_openai_compatible(model_name, image_base64, prompt, api_keys.get(key_name, ""), system_prompt)


def _calc_cost(model_name: str, in_tokens: int, out_tokens: int) -> float:
    cfg = MODELS[model_name]
    return (in_tokens * cfg["input_price"] + out_tokens * cfg["output_price"]) / 1_000_000


async def _call_openrouter(model_name, image_b64, prompt, api_key, system_prompt):
    cfg = MODELS[model_name]
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({
        "role": "user",
        "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
            {"type": "text", "text": prompt},
        ]
    })
    payload = {
        "model": cfg["openrouter_id"],
        "messages": messages,
        "max_tokens": 4096,
        "temperature": 0,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/llm-grading-benchmark",
    }
    return await _post_with_retry(OPENROUTER_API_URL, headers, payload, model_name)


async def _call_anthropic(model_name, image_b64, prompt, api_key, system_prompt):
    cfg = MODELS[model_name]
    messages = [{
        "role": "user",
        "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": image_b64}},
            {"type": "text", "text": prompt},
        ]
    }]
    payload = {
        "model": cfg["native"]["model_id"],
        "max_tokens": 4096,
        "temperature": 0,
        "messages": messages,
    }
    if system_prompt:
        payload["system"] = system_prompt
    headers = {
        "x-api-key": api_key,
        "Content-Type": "application/json",
        "anthropic-version": "2023-06-01",
    }
    return await _post_with_retry(
        cfg["native"]["base_url"], headers, payload, model_name,
        extract_fn=_extract_anthropic,
    )


async def _call_google(model_name, image_b64, prompt, api_key, system_prompt):
    cfg = MODELS[model_name]
    parts = [
        {"inlineData": {"mimeType": "image/png", "data": image_b64}},
        {"text": prompt},
    ]
    if system_prompt:
        parts.insert(0, {"text": system_prompt})
    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 4096},
    }
    url = f"{cfg['native']['base_url']}?key={api_key}"
    headers = {"Content-Type": "application/json"}
    return await _post_with_retry(
        url, headers, payload, model_name,
        extract_fn=_extract_google,
    )


async def _call_openai_compatible(model_name, image_b64, prompt, api_key, system_prompt):
    cfg = MODELS[model_name]
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({
        "role": "user",
        "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
            {"type": "text", "text": prompt},
        ]
    })
    payload = {
        "model": cfg["native"]["model_id"],
        "messages": messages,
        "max_tokens": 4096,
        "temperature": 0,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    return await _post_with_retry(cfg["native"]["base_url"], headers, payload, model_name)


# ── 通用重试逻辑 ──

def _extract_openai(body: dict) -> tuple[str, int, int]:
    content = body["choices"][0]["message"]["content"]
    usage = body.get("usage", {})
    return content, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)


def _extract_anthropic(body: dict) -> tuple[str, int, int]:
    content = "".join(b.get("text", "") for b in body.get("content", []))
    usage = body.get("usage", {})
    return content, usage.get("input_tokens", 0), usage.get("output_tokens", 0)


def _extract_google(body: dict) -> tuple[str, int, int]:
    parts = body.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts)
    usage = body.get("usageMetadata", {})
    return text, usage.get("promptTokenCount", 0), usage.get("candidatesTokenCount", 0)


async def _post_with_retry(url, headers, payload, model_name, max_retries=4, extract_fn=None):
    if extract_fn is None:
        extract_fn = _extract_openai

    async with httpx.AsyncClient(timeout=180) as client:
        for attempt in range(max_retries):
            t0 = time.time()
            try:
                resp = await client.post(url, headers=headers, json=payload)
                elapsed = time.time() - t0

                if resp.status_code == 429:
                    retry_after = resp.headers.get("Retry-After")
                    wait = int(retry_after) if retry_after and retry_after.isdigit() else min(2 ** attempt * 3, 120)
                    await asyncio.sleep(wait)
                    continue

                if resp.status_code >= 500:
                    await asyncio.sleep(min(2 ** attempt * 2, 60))
                    continue

                if resp.status_code >= 400:
                    return {"text": None, "input_tokens": 0, "output_tokens": 0,
                            "elapsed": elapsed, "cost": 0, "error": f"HTTP {resp.status_code}: {resp.text[:500]}"}

                body = resp.json()
                text, in_tok, out_tok = extract_fn(body)
                cost = _calc_cost(model_name, in_tok, out_tok)
                return {"text": text, "input_tokens": in_tok, "output_tokens": out_tok,
                        "elapsed": elapsed, "cost": cost, "error": None}

            except httpx.TimeoutException:
                if attempt < max_retries - 1:
                    await asyncio.sleep(2 ** attempt * 2)
                    continue
                return {"text": None, "input_tokens": 0, "output_tokens": 0,
                        "elapsed": time.time() - t0, "cost": 0, "error": "TIMEOUT"}
            except Exception as e:
                if attempt < max_retries - 1:
                    await asyncio.sleep(2 ** attempt * 2)
                    continue
                return {"text": None, "input_tokens": 0, "output_tokens": 0,
                        "elapsed": time.time() - t0, "cost": 0, "error": str(e)}

    return {"text": None, "input_tokens": 0, "output_tokens": 0,
            "elapsed": 0, "cost": 0, "error": "MAX_RETRIES_EXCEEDED"}
