#!/usr/bin/env python3
"""统一 API 调用模块 — 支持 DashScope / OpenRouter，带重试 + 指数退避 + 连接池 + 限流"""
import os, time, json, requests, threading
from pathlib import Path
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# 从 .env 文件加载配置（不依赖 python-dotenv）
def _load_env(env_path):
    if not os.path.exists(env_path):
        return
    with open(env_path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if '=' in line:
                key, _, value = line.partition('=')
                os.environ.setdefault(key.strip(), value.strip())

_load_env(Path(__file__).resolve().parent.parent / ".env")

DASHSCOPE_KEY = os.environ.get("DASHSCOPE_API_KEY", "")
OPENROUTER_KEY = os.environ.get("OPENROUTER_API_KEY", "")

MAX_RETRIES = int(os.environ.get("MAX_RETRIES", "3"))
BASE_DELAY = float(os.environ.get("RETRY_BASE_DELAY", "5"))  # 5s -> 10s -> 20s

# 按提供商限流：控制同时发出的请求数
_semaphores = {
    "dashscope": threading.Semaphore(int(os.environ.get("DASHSCOPE_CONCURRENCY", "10"))),
    "openrouter": threading.Semaphore(int(os.environ.get("OPENROUTER_CONCURRENCY", "20"))),
}

# 共享 Session + 连接池 + 连接层自动重试（处理 stale 连接、ConnectionReset 等）
_retry_strategy = Retry(
    total=3,                          # 连接层最多重试 3 次
    backoff_factor=1,                 # 退避: 1s -> 2s -> 4s
    status_forcelist=[502, 503, 504], # 这些 HTTP 状态码也触发重试
    allowed_methods=["POST"],         # POST 也重试（默认只重试 GET）
    raise_on_status=False,            # 不在 adapter 层抛异常，留给业务层处理
)
_session = requests.Session()
_adapter = HTTPAdapter(
    pool_connections=20,
    pool_maxsize=50,
    max_retries=_retry_strategy,
)
_session.mount("https://", _adapter)
_session.mount("http://", _adapter)

_print_lock = threading.Lock()


def _log(msg):
    with _print_lock:
        print(msg, flush=True)


# ── DashScope ─────────────────────────────────────────────────────────
def _call_dashscope(model_id, prompt, img_b64):
    url = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {DASHSCOPE_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model_id,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
        ]}],
        "max_tokens": 2048,
        "temperature": 0,
    }
    t0 = time.time()
    resp = _session.post(url, headers=headers, json=payload, timeout=300)
    elapsed = time.time() - t0
    resp.raise_for_status()
    body = resp.json()
    content = body["choices"][0]["message"]["content"]
    usage = body.get("usage", {})
    return content, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0), elapsed


# ── OpenRouter ────────────────────────────────────────────────────────
def _call_openrouter(model_id, prompt, img_b64, max_tokens=4096):
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model_id,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
        ]}],
        "max_tokens": max_tokens,
        "temperature": 0,
    }
    t0 = time.time()
    resp = _session.post(url, headers=headers, json=payload, timeout=300)
    elapsed = time.time() - t0
    resp.raise_for_status()
    body = resp.json()
    msg = body["choices"][0]["message"]
    content = msg.get("content", "")
    if not content and "parts" in msg:
        content = "".join(p.get("text", "") for p in msg["parts"])
    finish = body["choices"][0].get("finish_reason", "")
    if finish == "length":
        raise TruncatedError(f"finish_reason=length (max_tokens={max_tokens})")
    usage = body.get("usage", {})
    return content, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0), elapsed


class TruncatedError(Exception):
    """响应被截断"""
    pass


# ── 带重试的统一调用 ──────────────────────────────────────────────────
def call_model(model, prompt, img_b64):
    """
    调用模型 API，自动重试（指数退避）。

    参数:
        model: dict，必须包含 'api' ('dashscope'/'openrouter') 和 'model_id'
        prompt: 提示词文本
        img_b64: base64 编码的图片

    返回:
        (content, input_tokens, output_tokens, elapsed_seconds)

    异常:
        所有重试用尽后抛出最后一个异常
    """
    api = model['api']
    sem = _semaphores.get(api)
    last_err = None
    max_tokens = 8192  # OpenRouter 初始值（避免 Gemini 4096 截断），截断时翻倍

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            if sem:
                sem.acquire()
            try:
                if api == 'dashscope':
                    return _call_dashscope(model['model_id'], prompt, img_b64)
                else:
                    return _call_openrouter(model['model_id'], prompt, img_b64, max_tokens)
            finally:
                if sem:
                    sem.release()

        except TruncatedError as e:
            last_err = e
            max_tokens = min(max_tokens * 2, 16384)
            if attempt < MAX_RETRIES:
                delay = BASE_DELAY * (2 ** (attempt - 1))
                _log(f"    ⚠ {model['name']} 截断，加大 max_tokens={max_tokens}，{delay:.0f}s后重试 ({attempt}/{MAX_RETRIES})")
                time.sleep(delay)

        except Exception as e:
            last_err = e
            if attempt < MAX_RETRIES:
                delay = BASE_DELAY * (2 ** (attempt - 1))
                _log(f"    ⚠ {model['name']} 失败: {str(e)[:80]}，{delay:.0f}s后重试 ({attempt}/{MAX_RETRIES})")
                time.sleep(delay)

    raise last_err


# ── 费用计算 ──────────────────────────────────────────────────────────
CNY_PER_USD = 6.88

def calc_cost(model, input_tokens, output_tokens):
    """根据模型定义的价格计算费用，统一返回 (cost_cny, cost_label)"""
    cost_cny = (input_tokens / 1_000_000) * model['input_price'] + \
               (output_tokens / 1_000_000) * model['output_price']
    if model.get('currency') == 'usd':
        cost_cny = cost_cny * CNY_PER_USD
    return cost_cny, f"¥{cost_cny:.4f}"
