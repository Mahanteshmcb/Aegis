"""Scheduled retention cleanup for digital-twin telemetry and camera media."""
import asyncio
import logging
from datetime import datetime, timedelta
from pathlib import Path
from time import monotonic
import uuid

from backend.config import settings
from backend.database import SessionLocal
from backend.models_db import DigitalTwinMedia, DigitalTwinTelemetry
from backend.models.safety import RecommendationFeedback

logger = logging.getLogger(__name__)
_last_run: tuple[str, float | None] = ("not_run", None)


def retention_job_health() -> tuple[str, float | None]:
    status, last_success = _last_run
    return status, None if last_success is None else monotonic() - last_success


def cleanup_expired_digital_twin_data(now: datetime | None = None) -> dict[str, int]:
    current_time = now or datetime.utcnow()
    telemetry_cutoff = current_time - timedelta(days=settings.digital_twin_telemetry_retention_days)
    removed_telemetry = 0
    removed_media = 0
    skipped_media = 0
    removed_feedback = 0
    with SessionLocal() as db:
        removed_telemetry = db.query(DigitalTwinTelemetry).filter(
            DigitalTwinTelemetry.recorded_at < telemetry_cutoff
        ).delete(synchronize_session=False)
        removed_feedback = db.query(RecommendationFeedback).filter(
            RecommendationFeedback.retention_until <= current_time
        ).delete(synchronize_session=False)

        expired = db.query(DigitalTwinMedia).filter(
            DigitalTwinMedia.expires_at <= current_time
        ).all()
        root = Path(settings.digital_twin_media_dir).resolve()
        for media in expired:
            try:
                storage_key = str(uuid.UUID(media.storage_key))
            except ValueError:
                skipped_media += 1
                logger.error("Skipping media cleanup for invalid storage key on record %s", media.id)
                continue
            path = root / storage_key
            try:
                if path.exists():
                    path.unlink()
            except OSError:
                skipped_media += 1
                logger.exception("Unable to remove expired digital-twin media record %s", media.id)
                continue
            db.delete(media)
            removed_media += 1
        db.commit()
    return {
        "telemetry": removed_telemetry,
        "media": removed_media,
        "media_skipped": skipped_media,
        "recommendation_feedback": removed_feedback,
    }


async def retention_cleanup_loop():
    global _last_run
    while True:
        try:
            result = await asyncio.to_thread(cleanup_expired_digital_twin_data)
            if result["media_skipped"]:
                _last_run = ("partial", _last_run[1])
            else:
                _last_run = ("completed", monotonic())
            logger.info(
                "Retention cleanup removed %s telemetry records, %s media files, and %s expired recommendation-feedback records",
                result["telemetry"],
                result["media"],
                result["recommendation_feedback"],
            )
        except Exception as exc:
            _last_run = ("failed", _last_run[1])
            logger.error("Digital-twin retention cleanup failed: %s", type(exc).__name__)
        await asyncio.sleep(24 * 60 * 60)
