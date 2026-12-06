"""Supabase Storage integration and safe image downloading."""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

import httpx
from supabase import Client, create_client

from .config import Settings

logger = logging.getLogger(__name__)

EXTENSIONS = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/bmp": "bmp",
}

REFERENCE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
REFERENCE_PAGE_SIZE = 1000
REFERENCE_MAX_DEPTH = 8


class StorageNotConfigured(RuntimeError):
    """Raised when Supabase credentials are missing."""


class StorageError(RuntimeError):
    """Raised when an upload or signed URL operation fails."""


class ImageDownloadError(RuntimeError):
    """Raised when the uploaded image cannot be downloaded safely."""


def sniff_image_type(data: bytes) -> str | None:
    """Return the MIME type based on the file signature, not the client header."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"BM"):
        return "image/bmp"
    return None


@dataclass(frozen=True)
class UploadedImage:
    image_url: str
    object_path: str
    expires_in: int


@dataclass(frozen=True)
class ReferenceImage:
    """A reference photo downloaded from the Supabase reference bucket."""

    name: str
    object_path: str
    data: bytes


class SupabaseStorage:
    """Server-side Supabase Storage client.

    The service role key never reaches the browser. The frontend talks only to
    this API; the API uploads to Supabase and returns a short-lived signed URL.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: Client | None = None
        self._lock = threading.Lock()

    @property
    def configured(self) -> bool:
        return self._settings.supabase_configured

    def _get_client(self) -> Client:
        if not self.configured:
            raise StorageNotConfigured(
                "Supabase Storage sozlanmagan. .env faylida SUPABASE_URL, "
                "SUPABASE_SERVICE_ROLE_KEY va SUPABASE_BUCKET qiymatlarini to'ldiring."
            )
        if self._client is None:
            with self._lock:
                if self._client is None:
                    try:
                        self._client = create_client(
                            self._settings.supabase_url,
                            self._settings.supabase_service_role_key,
                        )
                    except Exception as exc:  # noqa: BLE001
                        raise StorageError(
                            "Supabase mijozi yaratilmadi. Sozlamalarni tekshiring."
                        ) from exc
        return self._client

    def list_reference_images(self) -> list[ReferenceImage]:
        """Download every supported reference image from the reference bucket.

        The bucket may contain files at its root or be grouped into folders.
        One unreadable file does not stop the rest from loading.
        """
        if not self.configured:
            raise StorageNotConfigured(
                "Supabase Storage sozlanmagan. .env faylida SUPABASE_URL, "
                "SUPABASE_SERVICE_ROLE_KEY va SUPABASE_REFERENCE_BUCKET "
                "qiymatlarini to'ldiring."
            )

        client = self._get_client()
        bucket_name = self._settings.supabase_reference_bucket
        max_bytes = self._settings.max_upload_bytes
        images: list[ReferenceImage] = []

        try:
            bucket = client.storage.from_(bucket_name)
            object_paths = list(self._walk_reference_objects(bucket))
        except Exception as exc:  # noqa: BLE001 - SDK raises several error types
            logger.exception("Could not list reference bucket '%s'", bucket_name)
            raise StorageError(
                f"'{bucket_name}' bucket'idagi reference rasmlar ro'yxatini "
                "olib bo'lmadi."
            ) from exc

        for object_path in object_paths:
            if Path(object_path).suffix.lower() not in REFERENCE_EXTENSIONS:
                continue
            try:
                data = bucket.download(object_path)
            except Exception:  # noqa: BLE001 - skip a single bad object
                logger.exception(
                    "Could not download reference image: %s", object_path
                )
                continue

            if not data:
                logger.warning("Skipping empty reference image: %s", object_path)
                continue
            if len(data) > max_bytes:
                logger.warning(
                    "Skipping oversized reference image (%s bytes): %s",
                    len(data),
                    object_path,
                )
                continue
            if sniff_image_type(data) is None:
                logger.warning(
                    "Skipping reference file with unsupported content: %s",
                    object_path,
                )
                continue

            images.append(
                ReferenceImage(
                    name=self._reference_name(object_path),
                    object_path=object_path,
                    data=data,
                )
            )

        logger.info(
            "Downloaded %s reference image(s) from Supabase bucket '%s'",
            len(images),
            bucket_name,
        )
        return images

    @classmethod
    def _walk_reference_objects(
        cls,
        bucket: Any,
        prefix: str = "",
        depth: int = 0,
    ) -> Iterator[str]:
        """Yield object paths recursively, skipping folders and hidden files."""
        if depth > REFERENCE_MAX_DEPTH:
            logger.warning("Reference bucket nesting is too deep at %r", prefix)
            return

        offset = 0
        while True:
            entries = bucket.list(
                prefix or None,
                {"limit": REFERENCE_PAGE_SIZE, "offset": offset},
            )
            if not entries:
                return

            for entry in entries:
                name = entry.get("name") if isinstance(entry, dict) else None
                if not name or name.startswith("."):
                    continue

                object_path = f"{prefix}/{name}" if prefix else name
                # Supabase marks folders with a null id and metadata.
                is_folder = entry.get("id") is None
                if is_folder:
                    yield from cls._walk_reference_objects(
                        bucket, object_path, depth + 1
                    )
                else:
                    yield object_path

            if len(entries) < REFERENCE_PAGE_SIZE:
                return
            offset += len(entries)

    @staticmethod
    def _reference_name(object_path: str) -> str:
        """Use the first folder (or the file name) as the internal person name."""
        parts = [part for part in object_path.split("/") if part]
        if not parts:
            return "reference"
        if len(parts) > 1:
            return parts[0]
        return Path(parts[0]).stem

    def upload(self, data: bytes, content_type: str) -> UploadedImage:
        extension = EXTENSIONS.get(content_type)
        if extension is None:
            raise StorageError("Qo'llab-quvvatlanmaydigan rasm formati.")

        client = self._get_client()
        date_path = datetime.now(timezone.utc).strftime("%Y/%m/%d")
        object_path = f"checks/{date_path}/{uuid4().hex}.{extension}"
        bucket = client.storage.from_(self._settings.supabase_bucket)

        try:
            bucket.upload(
                object_path,
                data,
                {"content-type": content_type, "upsert": "false"},
            )
            signed = bucket.create_signed_url(
                object_path,
                self._settings.signed_url_expires_seconds,
            )
        except Exception as exc:  # noqa: BLE001 - SDK raises several error types
            logger.exception("Supabase Storage upload failed")
            raise StorageError(
                "Rasmni Supabase Storage'ga yuklab bo'lmadi. "
                "Bucket nomi va kalitlarni tekshiring."
            ) from exc

        image_url = None
        if isinstance(signed, dict):
            image_url = signed.get("signedURL") or signed.get("signedUrl")
        if not image_url:
            raise StorageError("Supabase imzolangan URL qaytarmadi.")

        image_url = str(image_url)
        if image_url.startswith("/"):
            image_url = f"{self._settings.supabase_url}{image_url}"

        return UploadedImage(
            image_url=image_url,
            object_path=object_path,
            expires_in=self._settings.signed_url_expires_seconds,
        )

    def is_allowed_url(self, url: str) -> bool:
        """Only allow downloading objects from our own Supabase bucket."""
        if not self.configured:
            return False
        try:
            parsed = urlparse(url)
            base = urlparse(self._settings.supabase_url)
            parsed_port = parsed.port
            base_port = base.port
        except ValueError:
            return False

        if parsed.scheme not in ("http", "https"):
            return False
        if not parsed.hostname or not base.hostname:
            return False
        if parsed.hostname.lower() != base.hostname.lower():
            return False
        if parsed_port != base_port:
            return False
        if parsed.username or parsed.password:
            return False
        if ".." in parsed.path or "%2e" in parsed.path.lower():
            return False

        bucket = self._settings.supabase_bucket
        base_path = base.path.rstrip("/")
        allowed_prefixes = (
            f"{base_path}/storage/v1/object/sign/{bucket}/",
            f"{base_path}/storage/v1/object/public/{bucket}/",
        )
        return any(parsed.path.startswith(prefix) for prefix in allowed_prefixes)

    def download_image(self, url: str) -> bytes:
        """Download the signed URL, enforcing a size limit."""
        max_bytes = self._settings.max_upload_bytes
        buffer = bytearray()

        try:
            timeout = httpx.Timeout(20.0, connect=10.0)
            with httpx.Client(follow_redirects=True, timeout=timeout) as client:
                with client.stream("GET", url) as response:
                    if response.status_code != 200:
                        raise ImageDownloadError(
                            f"Rasmni yuklab bo'lmadi (HTTP {response.status_code})."
                        )

                    content_type = (
                        (response.headers.get("content-type") or "")
                        .split(";")[0]
                        .strip()
                        .lower()
                    )
                    if content_type and not content_type.startswith("image/") and (
                        content_type != "application/octet-stream"
                    ):
                        raise ImageDownloadError("Yuklangan fayl rasm emas.")

                    length = response.headers.get("content-length")
                    if length:
                        try:
                            if int(length) > max_bytes:
                                raise ImageDownloadError("Rasm hajmi juda katta.")
                        except ValueError:
                            pass

                    for chunk in response.iter_bytes():
                        buffer.extend(chunk)
                        if len(buffer) > max_bytes:
                            raise ImageDownloadError("Rasm hajmi juda katta.")
        except httpx.HTTPError as exc:
            raise ImageDownloadError(
                "Rasmni yuklab bo'lmadi. Internet aloqasini tekshiring."
            ) from exc

        if not buffer:
            raise ImageDownloadError("Yuklangan rasm bo'sh.")
        return bytes(buffer)
