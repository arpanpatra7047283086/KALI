from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.auth import router as auth_router
from api.documents import router as documents_router
from api.profile import router as profile_router
from api.users import router as users_router
from api.chat import router as chat_router

from config import settings

from core.exceptions import AppException
from core.logging import setup_logging

from db.indexes import create_document_indexes, create_chat_indexes
from db.mongodb import mongodb
from db.profile_questions import create_profile_setup_questions

from rag.pinecone_client import ensure_index_exists as ensure_pinecone_index_exists

setup_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting application...")

    await mongodb.connect()
    database = mongodb.get_database()
    await create_document_indexes(database)
    await create_profile_setup_questions(database)
    await create_chat_indexes(database)

    logger.info("MongoDB connection, indexes, and profile questions ready.")

    await ensure_pinecone_index_exists()

    logger.info("Pinecone index ready.")

    yield

    logger.info("Shutting down application...")
    await mongodb.close()
    logger.info("MongoDB connection closed.")


async def app_exception_handler(
    request: Request,
    exc: AppException,
) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": {
                "code": exc.code,
                "message": exc.message,
            },
        },
    )


app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
    lifespan=lifespan,
)

app.add_exception_handler(AppException, app_exception_handler)

cors_origins = {
    settings.loadbalancer_url,
    "http://localhost:3000",
    "http://localhost:5173",
    "http://localhost:8000",
}

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin for origin in cors_origins if origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(users_router)
app.include_router(documents_router)
app.include_router(profile_router)
app.include_router(chat_router)


@app.get("/api/health")
@app.get("/api/health/")
async def health_live():
    return {
        "status": "ok",
        "service": settings.app_name,
    }
