"""Pydantic 数据模型"""
from __future__ import annotations
from pydantic import BaseModel
from typing import Optional


class StudentInfo(BaseModel):
    name: str
    student_id: str
    folder: str
    subject: str


class ImageInfo(BaseModel):
    filename: str
    question_number: str
    question_type: str
    max_score: float | None = None


class ExtractionRequest(BaseModel):
    images: list[dict]       # [{subject, folder, filename, question_number}]
    models: list[str]        # ["Claude-Sonnet-4.6", ...]
    provider: str = "openrouter"  # "openrouter" | "native"
    custom_prompt: str | None = None
    api_keys: dict = {}


class ExtractionResult(BaseModel):
    model_name: str
    subject: str
    folder: str
    filename: str
    question_number: str
    extracted_text: str | None = None
    extracted_answers: dict | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    elapsed_seconds: float = 0.0
    error: str | None = None


class ComparisonItem(BaseModel):
    question_number: str
    question_type: str
    teacher_answer: str | None = None
    model_answers: dict = {}   # {model_name: extracted_answer}
    matches: dict = {}         # {model_name: bool}


class ReportData(BaseModel):
    models: list[str]
    overall_accuracy: dict = {}
    by_subject: dict = {}
    cost_summary: dict = {}
    time_summary: dict = {}
