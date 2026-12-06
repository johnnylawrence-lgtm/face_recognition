
"""FastAPI application: uploads to Supabase Storage and verifies faces."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import get_settings
from .face_engine import FaceEngine, FaceEngineNotReady
from .storage import (
    ImageDownloadError,
    StorageError,
    StorageNotConfigured,
    SupabaseStorage,
    sniff_image_type,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

# Signed URLs contain access tokens; keep them out of request logs.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

settings = get_settings()
engine = FaceEngine(settings)
storage = SupabaseStorage(settings)


@asynccontextmanager
async def lifespan(_: FastAPI):
    reference_images = []
    reference_error: str | None = None

    if storage.configured:
        try:
            reference_images = storage.list_reference_images()
        except StorageNotConfigured as exc:
            reference_error = str(exc)
            logger.warning("%s", exc)
        except StorageError:
            reference_error = (
                f"'{settings.supabase_reference_bucket}' bucket'idagi "
                "reference rasmlarni yuklab bo'lmadi. Supabase ulanishini "
                "tekshiring."
            )
            logger.exception(
                "Could not load reference images from Supabase bucket '%s'",
                settings.supabase_reference_bucket,
            )
        except Exception:  # noqa: BLE001
            reference_error = (
                f"'{settings.supabase_reference_bucket}' bucket'idagi "
                "reference rasmlarni yuklab bo'lmadi. Supabase ulanishini "
                "tekshiring."
            )
            logger.exception(
                "Could not load reference images from Supabase bucket '%s'",
                settings.supabase_reference_bucket,
            )
    else:
        logger.warning(
            "Supabase is not configured; reference faces cannot be loaded."
        )

    engine.load(reference_images, reference_error=reference_error)

    logger.info(
        "Configuration: supabase_configured=%s bucket=%s reference_bucket=%s "
        "models_ready=%s reference_faces=%s",
        storage.configured,
        settings.supabase_bucket,
        settings.supabase_reference_bucket,
        engine.ready,
        engine.reference_count,
    )

    yield


# FastAPI application — faqat bir marta yaratiladi.
app = FastAPI(
    title="FaceCheck",
    version="1.0.0",
    description="Simple face verification with FastAPI, OpenCV and Supabase Storage.",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
)

# Netlify frontend uchun CORS.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://face-recognition-s.netlify.app",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

app.mount("/static", StaticFiles(directory=str(settings.static_dir)), name="static")


class UploadResponse(BaseModel):
    image_url: str
    object_path: str
    expires_in: int


class VerifyRequest(BaseModel):
    image_url: str = Field(min_length=1, max_length=8192)


class VerifyResponse(BaseModel):
    success: bool
    match: bool
    reason: str
    score: float | None
    threshold: float
    face_count: int


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(settings.static_dir / "index.html")


@app.get("/api/health")
def health() -> dict:
    return {
        "status": (
            "ok"
            if engine.ready and engine.reference_count > 0 and storage.configured
            else "degraded"
        ),
        "face_engine": engine.status(),
        "storage": {
            "configured": storage.configured,
            "bucket": settings.supabase_bucket if storage.configured else None,
            "reference_bucket": (
                settings.supabase_reference_bucket if storage.configured else None
            ),
        },
        "max_upload_mb": settings.max_upload_mb,
    }


@app.post("/api/upload", response_model=UploadResponse)
def upload_image(file: UploadFile = File(...)) -> UploadResponse:
    if not storage.configured:
        raise HTTPException(
            status_code=503,
            detail=(
                "Supabase Storage sozlanmagan. Administrator .env faylini "
                "to'ldirishi kerak."
            ),
        )

    data = file.file.read(settings.max_upload_bytes + 1)

    if not data:
        raise HTTPException(status_code=400, detail="Rasm fayli bo'sh.")

    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Rasm hajmi {settings.max_upload_mb} MB dan oshmasligi kerak.",
        )

    content_type = sniff_image_type(data)

    if content_type is None:
        raise HTTPException(
            status_code=415,
            detail=(
                "Faqat JPG, PNG, WebP yoki BMP formatidagi rasmlar "
                "qabul qilinadi."
            ),
        )

    try:
        uploaded = storage.upload(data, content_type)
    except StorageNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except StorageError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return UploadResponse(
        image_url=uploaded.image_url,
        object_path=uploaded.object_path,
        expires_in=uploaded.expires_in,
    )


@app.post("/api/verify", response_model=VerifyResponse)
def verify_face(payload: VerifyRequest) -> VerifyResponse:
    if not storage.configured:
        raise HTTPException(
            status_code=503,
            detail=(
                "Supabase Storage sozlanmagan. Administrator .env faylini "
                "to'ldirishi kerak."
            ),
        )

    if not engine.ready:
        raise HTTPException(
            status_code=503,
            detail=engine.error or "Yuz modeli yuklanmagan.",
        )

    if engine.reference_count == 0:
        raise HTTPException(
            status_code=503,
            detail=(
                f"'{settings.supabase_reference_bucket}' bucket'ida hech qanday "
                "namuna rasm topilmadi."
            ),
        )

    if not storage.is_allowed_url(payload.image_url):
        raise HTTPException(
            status_code=400,
            detail="Rasm URL manzili ruxsat etilmagan.",
        )

    try:
        image_bytes = storage.download_image(payload.image_url)
    except ImageDownloadError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    try:
        outcome = engine.verify_bytes(image_bytes)
    except FaceEngineNotReady as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    logger.info(
        "Verification: success=%s reason=%s score=%s threshold=%s",
        outcome.match,
        outcome.reason,
        outcome.score,
        outcome.threshold,
    )

    return VerifyResponse(**outcome.as_dict())
