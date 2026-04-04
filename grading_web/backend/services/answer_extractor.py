"""答案提取服务：组装 prompt + 调用 LLM + 解析响应，支持 Pipeline 混合架构"""
import asyncio
import base64
import json
import logging
import re
import sys
from pathlib import Path
from backend.config import (
    DATA_DIR, PROMPTS_OBJECTIVE_DIR, PROMPTS_SUBJECTIVE_DIR,
    SUBJECT_CHOICE_COUNT, PIPELINE_CONFIG_PATH,
)
from backend.services.llm_client import call_model

logger = logging.getLogger(__name__)

# Pipeline 支持 (可选)
try:
    _base = Path(__file__).resolve().parent.parent.parent.parent  # D:/indievolve
    sys.path.insert(0, str(_base))
    from pipeline.router import PipelineRouter
    from pipeline.models import ExtractionInput
    from pipeline.config import classify_question_type
    PIPELINE_AVAILABLE = True
except ImportError:
    PIPELINE_AVAILABLE = False

_pipeline_router = None


def get_pipeline_router():
    """获取或创建 Pipeline 路由器 (单例)"""
    global _pipeline_router
    if _pipeline_router is not None:
        return _pipeline_router

    if not PIPELINE_AVAILABLE:
        return None

    config_path = str(PIPELINE_CONFIG_PATH) if PIPELINE_CONFIG_PATH.exists() else None
    try:
        _pipeline_router = PipelineRouter(config_path=config_path)
        logger.info("Pipeline 路由器已初始化")
    except Exception as e:
        logger.warning(f"Pipeline 初始化失败: {e}")
        _pipeline_router = None

    return _pipeline_router


def encode_image(image_path: str | Path) -> str:
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def build_prompt(
    subject: str,
    question_number: str,
    question_type: str = "subjective",
    custom_prompt: str | None = None,
) -> tuple[str, str]:
    """
    构建提取提示词。
    question_type: "objective"(选择题) / "subjective"(主观题/填空题)
    返回 (system_prompt, user_prompt)
    """
    if custom_prompt:
        rendered = custom_prompt.replace("{q_hint}", f"第{question_number}题")
        total = SUBJECT_CHOICE_COUNT.get(subject, 0)
        rendered = rendered.replace("{total_questions}", str(total))
        return "你是一个专业的答题卡内容提取系统。", rendered

    if question_type == "objective":
        return _build_objective_prompt(subject)
    else:
        return _build_subjective_prompt(subject, question_number)


def _build_objective_prompt(subject: str) -> tuple[str, str]:
    """构建选择题提取提示词"""
    system_prompt = "你是一个专业的答题卡识别系统。请严格按照指令识别学生填涂的选择题答案。"

    prompt_path = PROMPTS_OBJECTIVE_DIR / "客观题提示词.txt"
    if prompt_path.exists():
        user_prompt = prompt_path.read_text(encoding="utf-8").strip()
    else:
        user_prompt = "请识别这张答题卡图片中学生填涂的选择题答案，以 JSON 格式输出。"

    # 替换题数占位符
    total = SUBJECT_CHOICE_COUNT.get(subject, 0)
    if total > 0:
        # 替换硬编码的题数描述
        user_prompt = re.sub(
            r'【本卷题号】：共\d+题，题号为：[\d, .]+',
            f'【本卷题号】：共{total}题，题号为：{", ".join(str(i) for i in range(1, total + 1))}',
            user_prompt,
        )

    return system_prompt, user_prompt


def _build_subjective_prompt(subject: str, question_number: str) -> tuple[str, str]:
    """构建主观题/填空题提取提示词"""
    system_prompt = "你是一个专业的答题卡内容提取系统。请严格按照指令提取学生手写答案。"

    # 读取通用指令
    general_path = PROMPTS_SUBJECTIVE_DIR / "通用提取指令.txt"
    general = general_path.read_text(encoding="utf-8").strip() if general_path.exists() else ""

    # 读取学科专项
    specific_path = PROMPTS_SUBJECTIVE_DIR / f"{subject}.txt"
    specific = specific_path.read_text(encoding="utf-8").strip() if specific_path.exists() else ""

    user_prompt = general
    if specific:
        user_prompt += "\n\n" + specific
    user_prompt = user_prompt.replace("{q_hint}", f"第{question_number}题")

    # 添加输出格式要求
    user_prompt += "\n\n## 输出格式\n请将提取到的学生答案以纯文本形式输出，保持原始结构。如果是选择题，请以 JSON 格式输出：{\"题号\": \"答案\"}。"

    return system_prompt, user_prompt


async def extract_answer(
    subject: str,
    folder: str,
    filename: str,
    question_number: str,
    model_name: str,
    provider: str,
    api_keys: dict,
    custom_prompt: str | None = None,
    question_type: str = "subjective",
    use_pipeline: bool = True,
) -> dict:
    """
    对单张图片调用指定模型进行答案提取。
    question_type: "objective" / "subjective"

    当 use_pipeline=True 且客观题时，优先使用 PaddleOCR 本地识别。
    返回提取结果 dict。
    """
    image_path = DATA_DIR / subject / folder / filename
    if not image_path.exists():
        return {
            "model_name": model_name,
            "subject": subject,
            "folder": folder,
            "filename": filename,
            "question_number": question_number,
            "question_type": question_type,
            "error": f"图片不存在: {image_path}",
        }

    # Pipeline 模式：客观题用 PaddleOCR
    if use_pipeline and question_type == "objective" and not custom_prompt:
        pipeline = get_pipeline_router()
        if pipeline:
            try:
                q_type = classify_question_type(subject, question_type)
                pipeline_input = ExtractionInput(
                    image_path=str(image_path),
                    subject=subject,
                    question_id=f"Q{question_number}",
                    question_type=q_type,
                    student_id=folder,
                    metadata={"total_questions": SUBJECT_CHOICE_COUNT.get(subject, 0)},
                )
                # PaddleOCR 是同步的，放到线程池运行
                loop = asyncio.get_event_loop()
                pipeline_output = await loop.run_in_executor(
                    None, pipeline.extract, pipeline_input
                )

                if pipeline_output.success:
                    return {
                        "model_name": f"Pipeline/{pipeline_output.extractor_used}",
                        "subject": subject,
                        "folder": folder,
                        "filename": filename,
                        "question_number": question_number,
                        "question_type": question_type,
                        "extracted_text": pipeline_output.extracted_content,
                        "extracted_answers": pipeline_output.extracted_answers,
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "cost_usd": 0.0,
                        "elapsed_seconds": round(pipeline_output.elapsed_seconds, 2),
                        "error": None,
                        "extractor_used": pipeline_output.extractor_used,
                    }
                else:
                    logger.info(f"Pipeline 提取失败，回退到 LLM: {pipeline_output.error}")
            except Exception as e:
                logger.warning(f"Pipeline 异常，回退到 LLM: {e}")

    # 标准 LLM 模式
    image_b64 = encode_image(image_path)
    system_prompt, user_prompt = build_prompt(
        subject, question_number, question_type, custom_prompt
    )

    result = await call_model(
        model_name=model_name,
        image_base64=image_b64,
        prompt=user_prompt,
        provider=provider,
        api_keys=api_keys,
        system_prompt=system_prompt,
    )

    # 解析模型返回的答案
    extracted_answers = None
    if result["text"]:
        if question_type == "objective":
            extracted_answers = _parse_objective_json(result["text"])
        else:
            extracted_answers = _try_parse_json(result["text"])

    return {
        "model_name": model_name,
        "subject": subject,
        "folder": folder,
        "filename": filename,
        "question_number": question_number,
        "question_type": question_type,
        "extracted_text": result["text"],
        "extracted_answers": extracted_answers,
        "input_tokens": result["input_tokens"],
        "output_tokens": result["output_tokens"],
        "cost_usd": result["cost"],
        "elapsed_seconds": round(result["elapsed"], 2),
        "error": result["error"],
        "extractor_used": "vision_llm",
    }


def _parse_objective_json(text: str) -> dict | None:
    """
    解析客观题 JSON 输出。
    支持两种格式:
      - 新格式: {"answers": {"1":"A",...}, "confidence": {...}, "flags": {...}}
      - 旧格式: {"1":"A", "2":"B", ...}
    统一返回 {"1":"A", "2":"B", ...} 扁平结构
    """
    # 清理 markdown 代码块
    cleaned = re.sub(r'```(?:json)?\s*', '', text)
    cleaned = cleaned.replace('```', '').strip()

    # 尝试解析完整 JSON
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            # 新格式: 提取 answers 字段
            if "answers" in obj and isinstance(obj["answers"], dict):
                return obj["answers"]
            # 旧格式: 直接返回
            return obj
    except json.JSONDecodeError:
        pass

    # 尝试提取最外层 {} 块
    brace_depth = 0
    start = None
    for i, c in enumerate(cleaned):
        if c == '{':
            if brace_depth == 0:
                start = i
            brace_depth += 1
        elif c == '}':
            brace_depth -= 1
            if brace_depth == 0 and start is not None:
                try:
                    obj = json.loads(cleaned[start:i + 1])
                    if isinstance(obj, dict):
                        if "answers" in obj and isinstance(obj["answers"], dict):
                            return obj["answers"]
                        return obj
                except json.JSONDecodeError:
                    pass
                break

    return None


def _try_parse_json(text: str) -> dict | None:
    """尝试从模型返回文本中提取 JSON 对象（主观题/填空题）"""
    text = re.sub(r'```(?:json)?\s*', '', text)
    text = text.replace('```', '').strip()
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    # 尝试提取第一个 {} 块
    m = re.search(r'\{[^{}]+\}', text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group())
        except json.JSONDecodeError:
            pass
    return None
