"""Face detection and recognition using OpenCV Zoo models.

Pipeline:
1. YuNet detects faces in the uploaded frame.
2. SFace extracts a 128-dimensional embedding for the largest (only) face.
3. Cosine similarity is compared with reference embeddings downloaded from the
   Supabase Storage reference bucket (``face-images`` by default).

The models are downloaded into ``models/`` and bundled with the project.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Protocol

import cv2
import numpy as np

from .config import Settings

logger = logging.getLogger(__name__)


class ReferenceImageLike(Protocol):
    """Minimal shape of a reference photo supplied by the storage layer."""

    name: str
    object_path: str
    data: bytes


# OpenCV 4.x uses DIS_TYPE_COSINE, OpenCV 5.x exposes FR_COSINE.
COSINE_METRIC = getattr(
    cv2,
    "FaceRecognizerSF_FR_COSINE",
    getattr(cv2, "FaceRecognizerSF_DIS_TYPE_COSINE", 0),
)

DETECTOR_FILENAME = "face_detection_yunet_2023mar.onnx"
RECOGNIZER_FILENAME = "face_recognition_sface_2021dec.onnx"


class FaceEngineNotReady(RuntimeError):
    """Raised when the models or the reference face database are unavailable."""


@dataclass(frozen=True)
class ReferenceFace:
    name: str
    object_path: str
    feature: np.ndarray


@dataclass
class VerifyOutcome:
    match: bool
    reason: str
    threshold: float
    score: float | None = None
    matched_name: str | None = None
    face_count: int = 0

    def as_dict(self) -> dict[str, Any]:
        # The reference name stays internal; the API only exposes the match
        # result and similarity score.
        return {
            "success": self.match,
            "match": self.match,
            "reason": self.reason,
            "score": self.score,
            "threshold": self.threshold,
            "face_count": self.face_count,
        }


class FaceEngine:
    """Thread-safe wrapper around the OpenCV face models."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._lock = threading.Lock()
        self._detector: cv2.FaceDetectorYN | None = None
        self._recognizer: cv2.FaceRecognizerSF | None = None
        self._references: list[ReferenceFace] = []
        self._ready = False
        self._error: str | None = None
        self._reference_error: str | None = None

    @property
    def ready(self) -> bool:
        return self._ready

    @property
    def error(self) -> str | None:
        return self._error

    @property
    def reference_count(self) -> int:
        return len(self._references)

    def load(
        self,
        reference_images: Iterable[ReferenceImageLike] | None = None,
        reference_error: str | None = None,
    ) -> None:
        """Load the models and reference embeddings. Never raises at startup.

        Reference photos are supplied by the caller (the Supabase storage
        layer) so the engine has no dependency on local image files.
        ``reference_error`` carries a download/list failure for the health
        endpoint while still allowing the models themselves to load.
        """
        try:
            detector = self._load_detector()
            recognizer = self._load_recognizer()
            references = self._load_references(
                detector,
                recognizer,
                reference_images or (),
            )
        except Exception as exc:  # noqa: BLE001 - startup must not crash the API
            self._ready = False
            self._error = str(exc)
            self._reference_error = reference_error
            self._references = []
            logger.exception("Face engine could not be initialised")
            return

        with self._lock:
            self._detector = detector
            self._recognizer = recognizer
            self._references = references
            self._ready = True
            self._error = None
            self._reference_error = reference_error

        logger.info(
            "Face engine ready (%s reference face(s) from %s people)",
            len(references),
            len({ref.name for ref in references}),
        )

    def _load_detector(self) -> cv2.FaceDetectorYN:
        path = self._settings.models_dir / DETECTOR_FILENAME
        if not path.is_file():
            raise FileNotFoundError(f"Face detector model not found: {path.name}")
        return cv2.FaceDetectorYN.create(
            str(path),
            "",
            (320, 320),
            self._settings.detect_threshold,
            0.3,
            5000,
        )

    def _load_recognizer(self) -> cv2.FaceRecognizerSF:
        path = self._settings.models_dir / RECOGNIZER_FILENAME
        if not path.is_file():
            raise FileNotFoundError(f"Face recognizer model not found: {path.name}")
        return cv2.FaceRecognizerSF.create(str(path), "")

    def _load_references(
        self,
        detector: cv2.FaceDetectorYN,
        recognizer: cv2.FaceRecognizerSF,
        reference_images: Iterable[ReferenceImageLike],
    ) -> list[ReferenceFace]:
        references: list[ReferenceFace] = []
        for reference in reference_images:
            object_path = getattr(reference, "object_path", "reference")
            try:
                buffer = np.frombuffer(reference.data, dtype=np.uint8)
                try:
                    image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
                except (cv2.error, ValueError):
                    image = None
                if image is None:
                    logger.warning(
                        "Skipping unreadable reference image: %s", object_path
                    )
                    continue

                image = self._limit_size(image)
                faces = self._detect(detector, image)
                faces = self._valid_faces(faces, image.shape)
                if not faces:
                    logger.warning(
                        "No face found in reference image: %s", object_path
                    )
                    continue

                face = max(faces, key=lambda item: float(item[2] * item[3]))
                aligned = recognizer.alignCrop(image, face)
                feature = recognizer.feature(aligned)
                if feature is None:
                    logger.warning(
                        "No embedding extracted from reference image: %s",
                        object_path,
                    )
                    continue

                references.append(
                    ReferenceFace(
                        name=reference.name,
                        object_path=object_path,
                        feature=feature,
                    )
                )
            except Exception:  # noqa: BLE001 - one bad photo must not stop loading
                logger.exception(
                    "Could not process reference image: %s", object_path
                )

        if not references:
            logger.warning(
                "No usable reference faces found in Supabase bucket '%s'",
                self._settings.supabase_reference_bucket,
            )
        return references

    @staticmethod
    def _detect(
        detector: cv2.FaceDetectorYN,
        image: np.ndarray,
    ) -> list[np.ndarray]:
        height, width = image.shape[:2]
        detector.setInputSize((width, height))
        _, faces = detector.detect(image)
        if faces is None:
            return []
        return [face for face in faces]

    @staticmethod
    def _valid_faces(
        faces: list[np.ndarray],
        image_shape: tuple[int, ...],
    ) -> list[np.ndarray]:
        height, width = image_shape[:2]
        min_area = max(1.0, width * height * 0.005)
        valid: list[np.ndarray] = []
        for face in faces:
            face_width = float(face[2])
            face_height = float(face[3])
            if face_width <= 0 or face_height <= 0:
                continue
            if face_width * face_height < min_area:
                continue
            valid.append(face)
        return valid

    @staticmethod
    def _limit_size(image: np.ndarray, max_side: int = 1920) -> np.ndarray:
        height, width = image.shape[:2]
        longest = max(height, width)
        if longest <= max_side:
            return image
        scale = max_side / float(longest)
        return cv2.resize(
            image,
            (max(1, int(width * scale)), max(1, int(height * scale))),
            interpolation=cv2.INTER_AREA,
        )

    def verify_bytes(self, data: bytes) -> VerifyOutcome:
        """Check whether the image contains a face matching the known database."""
        threshold = self._settings.match_threshold

        if not self._ready or self._detector is None or self._recognizer is None:
            raise FaceEngineNotReady(self._error or "Yuz modeli yuklanmagan.")
        if not self._references:
            raise FaceEngineNotReady(
                f"'{self._settings.supabase_reference_bucket}' bucket'ida hech "
                "qanday namuna rasm topilmadi."
            )

        buffer = np.frombuffer(data, dtype=np.uint8)
        try:
            image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
        except (cv2.error, ValueError):
            image = None
        if image is None:
            return VerifyOutcome(
                match=False,
                reason="invalid_image",
                threshold=threshold,
            )

        image = self._limit_size(image)

        with self._lock:
            try:
                faces = self._detect(self._detector, image)
            except (cv2.error, ValueError) as exc:
                logger.warning("Could not detect faces: %s", exc)
                return VerifyOutcome(
                    match=False,
                    reason="invalid_image",
                    threshold=threshold,
                )
            faces = self._valid_faces(faces, image.shape)

            if not faces:
                return VerifyOutcome(
                    match=False,
                    reason="no_face",
                    threshold=threshold,
                )
            if len(faces) > 1:
                return VerifyOutcome(
                    match=False,
                    reason="multiple_faces",
                    threshold=threshold,
                    face_count=len(faces),
                )

            face = faces[0]
            try:
                aligned = self._recognizer.alignCrop(image, face)
                feature = self._recognizer.feature(aligned)
            except (cv2.error, ValueError) as exc:
                logger.warning("Could not extract a face embedding: %s", exc)
                return VerifyOutcome(
                    match=False,
                    reason="invalid_face",
                    threshold=threshold,
                    face_count=1,
                )

            best_name: str | None = None
            best_score = -1.0
            for reference in self._references:
                score = float(
                    self._recognizer.match(feature, reference.feature, COSINE_METRIC)
                )
                if score > best_score:
                    best_name = reference.name
                    best_score = score

        matched = best_score >= threshold
        return VerifyOutcome(
            match=matched,
            reason="matched" if matched else "low_similarity",
            threshold=threshold,
            score=round(best_score, 4),
            matched_name=best_name if matched else None,
            face_count=1,
        )

    def status(self) -> dict[str, Any]:
        models = {
            "detector": (self._settings.models_dir / DETECTOR_FILENAME).is_file(),
            "recognizer": (self._settings.models_dir / RECOGNIZER_FILENAME).is_file(),
        }
        return {
            "ready": self._ready,
            "error": self._error,
            "reference_faces": len(self._references),
            "reference_bucket": self._settings.supabase_reference_bucket,
            "reference_error": self._reference_error,
            "threshold": self._settings.match_threshold,
            "models": models,
        }
