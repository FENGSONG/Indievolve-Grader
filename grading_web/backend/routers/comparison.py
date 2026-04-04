"""对比与报告 API"""
from fastapi import APIRouter
from pydantic import BaseModel
from backend.services.comparator import compare_extraction
from backend.services.report_generator import generate_report

router = APIRouter(prefix="/api", tags=["comparison"])


class CompareRequest(BaseModel):
    subject: str
    folder: str
    extraction_results: list[dict]


class ReportRequest(BaseModel):
    comparisons: list[dict]
    extraction_results: list[dict]


@router.post("/compare")
def compare(req: CompareRequest):
    """将提取结果与教师标注对比"""
    return compare_extraction(req.subject, req.folder, req.extraction_results)


@router.post("/report")
def gen_report(req: ReportRequest):
    """生成汇总报告"""
    return generate_report(req.comparisons, req.extraction_results)
