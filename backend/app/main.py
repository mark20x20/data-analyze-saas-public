# F:\data-analyze-saas\backend\app\main.py

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.api.routes_auth import router as auth_router
from app.api.routes_projects import router as projects_router
from app.api.routes_datasets import router as datasets_router
from app.api.routes_jobs import router as jobs_router
from app.api.routes_analysis import router as analysis_router
from app.api.routes_usage import router as usage_router

from app.errors import AppError


app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # TODO: production では適切に制限する
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    """
    Global handler for application-level errors.
    Ensures a consistent JSON error shape for API + UI + debugging.
    """
    status_code = exc.http_status or 500
    return JSONResponse(
        status_code=status_code,
        content={
            "ok": False,
            "error": exc.to_dict(),
        },
    )


@app.get("/health")
def health_check():
    return {"status": "ok"}


# 認証ルーターを登録
app.include_router(auth_router)

app.include_router(projects_router)

app.include_router(datasets_router)

app.include_router(jobs_router)

app.include_router(analysis_router)

app.include_router(usage_router)
