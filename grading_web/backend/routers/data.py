"""数据浏览 API：科目、学生、图片、评分结果"""
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from backend.services import data_loader

router = APIRouter(prefix="/api/data", tags=["data"])


@router.get("/subjects")
def get_subjects():
    return data_loader.list_subjects()


@router.get("/subjects/{subject}/students")
def get_students(subject: str):
    students = data_loader.list_students(subject)
    if not students:
        raise HTTPException(404, f"科目 '{subject}' 不存在或无学生数据")
    return students


@router.get("/students/{subject}/{folder}/images")
def get_images(subject: str, folder: str):
    images = data_loader.list_images(subject, folder)
    if not images:
        raise HTTPException(404, f"文件夹 '{folder}' 不存在或无图片")
    return images


@router.get("/students/{subject}/{folder}/grading")
def get_grading(subject: str, folder: str):
    grading = data_loader.load_grading(subject, folder)
    if grading is None:
        raise HTTPException(404, "grading_result.json 不存在")
    return grading


@router.get("/image/{subject}/{folder}/{filename}")
def get_image(subject: str, folder: str, filename: str):
    path = data_loader.get_image_path(subject, folder, filename)
    if path is None:
        raise HTTPException(404, "图片不存在")
    return FileResponse(path, media_type="image/png")
