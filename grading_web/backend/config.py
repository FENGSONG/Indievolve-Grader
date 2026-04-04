"""
全局配置：数据路径、模型注册表、API 端点
"""
import os
from pathlib import Path

# ── 路径配置 ──
BASE_DIR = Path(__file__).resolve().parent.parent.parent  # D:/indievolve
DATA_DIR = BASE_DIR / "data_online" / "data_online"
PROMPTS_DIR = BASE_DIR / "答案提取指令"
PROMPTS_OBJECTIVE_DIR = PROMPTS_DIR / "客观题"
PROMPTS_SUBJECTIVE_DIR = PROMPTS_DIR / "主观题"

# ── 各学科选择题题数 ──
SUBJECT_CHOICE_COUNT = {
    "化学": 14,
    "历史": 16,
    "地理": 16,
    "政治": 16,
    "数学": 11,
    "物理": 10,
    "生物": 16,
    "英语": 55,
    "语文": 11,
}

# ── OpenRouter ──
OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"

# ── 模型注册表 ──
MODELS = {
    "Claude-Sonnet-4.6": {
        "openrouter_id": "anthropic/claude-sonnet-4.6",
        "native": {
            "base_url": "https://api.anthropic.com/v1/messages",
            "model_id": "claude-sonnet-4-6-20260218",
            "api_type": "anthropic",
        },
        "input_price": 3.00,
        "output_price": 15.00,
    },
    "Gemini-3.1-Pro": {
        "openrouter_id": "google/gemini-3.1-pro-preview",
        "native": {
            "base_url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-pro:generateContent",
            "api_type": "google",
        },
        "input_price": 2.00,
        "output_price": 12.00,
    },
    "Gemini-3-Flash": {
        "openrouter_id": "google/gemini-3-flash-preview",
        "native": {
            "base_url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3-flash:generateContent",
            "api_type": "google",
        },
        "input_price": 0.50,
        "output_price": 3.00,
    },
    "Qwen3.5-Plus": {
        "openrouter_id": "qwen/qwen3.5-plus-02-15",
        "native": {
            "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
            "model_id": "qwen3.5-plus",
            "api_type": "openai_compatible",
        },
        "input_price": 0.11,
        "output_price": 0.11,
    },
    "GLM-4.6V": {
        "openrouter_id": "z-ai/glm-4.6v",
        "native": {
            "base_url": "https://open.bigmodel.cn/api/paas/v4/chat/completions",
            "model_id": "glm-4.6v",
            "api_type": "openai_compatible",
        },
        "input_price": 0.30,
        "output_price": 0.90,
    },
}

# ── Pipeline 混合架构配置 ──
PIPELINE_CONFIG_PATH = BASE_DIR / "pipeline" / "pipeline_config.yaml"
