"""加载数据目录中的科目、学生、图片、评分结果"""
import json
import re
from pathlib import Path
from backend.config import DATA_DIR


def list_subjects() -> list[str]:
    """列出所有科目名称"""
    if not DATA_DIR.exists():
        return []
    return sorted([
        d.name for d in DATA_DIR.iterdir()
        if d.is_dir() and not d.name.startswith('.')
    ])


def list_students(subject: str) -> list[dict]:
    """列出某科目下所有学生"""
    subject_dir = DATA_DIR / subject
    if not subject_dir.exists():
        return []
    students = []
    for d in sorted(subject_dir.iterdir()):
        if not d.is_dir():
            continue
        # 文件夹格式: 科目_姓名_学号
        parts = d.name.split('_')
        if len(parts) >= 3:
            name = parts[1]
            sid = parts[2]
        else:
            name = d.name
            sid = ""
        students.append({
            "name": name,
            "student_id": sid,
            "folder": d.name,
        })
    return students


def list_images(subject: str, folder: str) -> list[dict]:
    """列出某学生文件夹内的所有试卷图片，附带题目信息"""
    student_dir = DATA_DIR / subject / folder
    if not student_dir.exists():
        return []

    # 从 grading_result.json 读取题目元信息
    grading = load_grading(subject, folder)
    question_map = {}
    if grading:
        for q in grading.get("questions", []):
            fname = q.get("image_filename", "")
            question_map[fname] = {
                "question_number": q.get("question_number", ""),
                "question_type": q.get("question_type", ""),
                "max_score": q.get("max_score"),
                "teacher_score": q.get("teacher_score"),
            }

    images = []
    for f in sorted(student_dir.iterdir()):
        if f.suffix.lower() in ('.png', '.jpg', '.jpeg'):
            info = question_map.get(f.name, {})
            images.append({
                "filename": f.name,
                "question_number": info.get("question_number", f.stem),
                "question_type": info.get("question_type", "unknown"),
                "max_score": info.get("max_score"),
                "teacher_score": info.get("teacher_score"),
            })
    return images


def load_grading(subject: str, folder: str) -> dict | None:
    """加载某学生的 grading_result.json"""
    json_path = DATA_DIR / subject / folder / "grading_result.json"
    if not json_path.exists():
        return None
    with open(json_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def get_image_path(subject: str, folder: str, filename: str) -> Path | None:
    """获取图片文件的完整路径"""
    p = DATA_DIR / subject / folder / filename
    return p if p.exists() else None
