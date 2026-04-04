"""Pipeline API：查询和配置混合架构状态"""
from fastapi import APIRouter
from backend.services.answer_extractor import get_pipeline_router, PIPELINE_AVAILABLE

router = APIRouter(prefix="/api/pipeline", tags=["pipeline"])


@router.get("/status")
def get_pipeline_status():
    """查询 Pipeline 状态：哪些提取器可用"""
    if not PIPELINE_AVAILABLE:
        return {
            "available": False,
            "message": "Pipeline 包未安装",
            "extractors": {},
        }

    pipeline = get_pipeline_router()
    if not pipeline:
        return {
            "available": False,
            "message": "Pipeline 初始化失败",
            "extractors": {},
        }

    status = pipeline.get_status()
    return {
        "available": True,
        "message": "Pipeline 已就绪",
        **status,
    }
