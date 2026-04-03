"""提示词管理 API：读取、合并、预览"""
from fastapi import APIRouter
from pydantic import BaseModel
from backend.config import PROMPTS_OBJECTIVE_DIR, PROMPTS_SUBJECTIVE_DIR

router = APIRouter(prefix="/api/prompts", tags=["prompts"])


def _read_prompt_file(path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()


@router.get("/list")
def list_prompts():
    """列出所有提示词文件（按客观题/主观题分类）"""
    result = []

    # 客观题
    if PROMPTS_OBJECTIVE_DIR.exists():
        for f in sorted(PROMPTS_OBJECTIVE_DIR.iterdir()):
            if f.suffix == '.txt':
                result.append({
                    "name": f.stem,
                    "filename": f.name,
                    "category": "客观题",
                })

    # 主观题
    if PROMPTS_SUBJECTIVE_DIR.exists():
        for f in sorted(PROMPTS_SUBJECTIVE_DIR.iterdir()):
            if f.suffix == '.txt':
                result.append({
                    "name": f.stem,
                    "filename": f.name,
                    "category": "主观题",
                })

    return result


@router.get("/objective")
def get_objective_prompt():
    """返回客观题提示词"""
    prompt = _read_prompt_file(PROMPTS_OBJECTIVE_DIR / "客观题提示词.txt")
    return {"category": "客观题", "prompt": prompt}


@router.get("/subjective/{subject}")
def get_subjective_prompt(subject: str):
    """返回某学科的主观题合并提示词（通用 + 学科专项）"""
    general = _read_prompt_file(PROMPTS_SUBJECTIVE_DIR / "通用提取指令.txt")
    specific = _read_prompt_file(PROMPTS_SUBJECTIVE_DIR / f"{subject}.txt")
    merged = general
    if specific:
        merged += "\n\n" + specific
    return {
        "category": "主观题",
        "subject": subject,
        "general": general,
        "specific": specific,
        "merged": merged,
    }


class PromptPreview(BaseModel):
    prompt_text: str
    question_hint: str = "第X题"


@router.post("/preview")
def preview_prompt(req: PromptPreview):
    """预览替换占位符后的提示词"""
    result = req.prompt_text.replace("{q_hint}", req.question_hint)
    return {"rendered": result}
