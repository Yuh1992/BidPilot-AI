from typing import Literal

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from app.documents import router
from app.reviews import router as reviews_router

app = FastAPI(title="BidPilot API", version="0.1.0", max_body_size=51 * 1024 * 1024)


class Health(BaseModel):
    status: Literal["ok"] = "ok"


@app.get("/api/health", tags=["system"])
def health() -> Health:
    """Liveness only. No database or model calls."""
    return Health()


app.include_router(router)
app.include_router(reviews_router)


@app.exception_handler(SQLAlchemyError)
async def unavailable(request, exc):
    return JSONResponse(
        status_code=503,
        content={
            "detail": {"code": "DATABASE_ERROR", "message": "数据库暂不可用，请检查服务和迁移状态"}
        },
    )
