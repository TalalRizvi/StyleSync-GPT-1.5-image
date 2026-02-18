"""API v1 router: includes gemini routes. Health is mounted at app root."""
from fastapi import APIRouter

from app.api.v1.routes import gemini

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(gemini.router, prefix="/gemini", tags=["gemini"])
