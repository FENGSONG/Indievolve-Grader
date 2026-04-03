"""模型管理 API"""
from fastapi import APIRouter
from backend.config import MODELS

router = APIRouter(prefix="/api/models", tags=["models"])


@router.get("/")
def list_models():
    """返回所有可用模型及其配置"""
    result = []
    for name, cfg in MODELS.items():
        result.append({
            "name": name,
            "openrouter_id": cfg["openrouter_id"],
            "native_api_type": cfg["native"]["api_type"],
            "input_price": cfg["input_price"],
            "output_price": cfg["output_price"],
        })
    return result


@router.get("/providers")
def list_providers():
    return [
        {"id": "openrouter", "name": "OpenRouter 统一接口", "description": "通过 OpenRouter 调用所有模型，只需一个 API Key"},
        {"id": "native", "name": "各家原生 API", "description": "直接调用各模型厂商的原生 API，需要分别配置 API Key"},
    ]
