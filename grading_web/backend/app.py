"""FastAPI 入口"""
import sys
from pathlib import Path

# 确保 backend 包可被导入
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from backend.routers import data, models, prompts, extraction, comparison, pipeline

app = FastAPI(title="LLM 阅卷评测平台", version="1.0")

# CORS（开发环境允许所有来源）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(data.router)
app.include_router(models.router)
app.include_router(prompts.router)
app.include_router(extraction.router)
app.include_router(comparison.router)
app.include_router(pipeline.router)

# 前端静态文件
frontend_dir = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/static", StaticFiles(directory=str(frontend_dir)), name="static")


@app.get("/")
def index():
    return FileResponse(str(frontend_dir / "index.html"))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.app:app", host="0.0.0.0", port=8000, reload=True)
