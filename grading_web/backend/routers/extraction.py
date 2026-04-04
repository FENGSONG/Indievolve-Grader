"""答案提取 API：提交任务、查询进度、获取结果"""
import asyncio
import uuid
from fastapi import APIRouter
from pydantic import BaseModel
from backend.services.answer_extractor import extract_answer

router = APIRouter(prefix="/api/extract", tags=["extraction"])

# 简单的内存任务存储
_tasks: dict[str, dict] = {}


class ExtractionRequest(BaseModel):
    images: list[dict]       # [{subject, folder, filename, question_number, question_type?}]
    models: list[str]
    provider: str = "openrouter"
    custom_prompt: str | None = None
    api_keys: dict = {}
    question_type: str = "subjective"  # 默认题型，可被 images 中的单项覆盖


@router.post("/")
async def start_extraction(req: ExtractionRequest):
    """提交提取任务，立即返回 task_id"""
    task_id = str(uuid.uuid4())[:8]
    total = len(req.images) * len(req.models)
    _tasks[task_id] = {
        "status": "running",
        "total": total,
        "completed": 0,
        "results": [],
        "errors": 0,
    }

    # 在后台运行提取
    asyncio.create_task(_run_extraction(task_id, req))
    return {"task_id": task_id, "total": total}


async def _run_extraction(task_id: str, req: ExtractionRequest):
    task = _tasks[task_id]
    # 创建所有提取任务的协程
    coros = []
    for img in req.images:
        # 单项 question_type 优先，否则用请求级别的默认值
        q_type = img.get("question_type", req.question_type)
        for model in req.models:
            coros.append(extract_answer(
                subject=img["subject"],
                folder=img["folder"],
                filename=img["filename"],
                question_number=img.get("question_number", ""),
                model_name=model,
                provider=req.provider,
                api_keys=req.api_keys,
                custom_prompt=req.custom_prompt,
                question_type=q_type,
            ))

    # 逐个完成，更新进度
    for coro in asyncio.as_completed(coros):
        result = await coro
        task["results"].append(result)
        task["completed"] += 1
        if result.get("error"):
            task["errors"] += 1

    task["status"] = "done"


@router.get("/tasks/{task_id}")
def get_task_status(task_id: str):
    """查询任务状态和进度"""
    task = _tasks.get(task_id)
    if not task:
        return {"error": "任务不存在"}
    return {
        "status": task["status"],
        "total": task["total"],
        "completed": task["completed"],
        "errors": task["errors"],
    }


@router.get("/results/{task_id}")
def get_task_results(task_id: str):
    """获取完整提取结果"""
    task = _tasks.get(task_id)
    if not task:
        return {"error": "任务不存在"}
    return {
        "status": task["status"],
        "total": task["total"],
        "completed": task["completed"],
        "results": task["results"],
    }
