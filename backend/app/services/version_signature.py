from __future__ import annotations

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image as PillowImage, UnidentifiedImageError

from app.account.signature import MAX_SIGNATURE_BYTES, MAX_SIGNATURE_HEIGHT, MAX_SIGNATURE_WIDTH, read_signature
from app.repositories.store import utcnow
from app.services.workdrive import WorkDriveError


def capture_signature_snapshot(actor: dict[str, Any], upload_directory: str | Path,
                               workdrive_service: Any | None = None) -> dict[str, Any] | None:
    """Capture the actor's signature without changing the profile or stored file."""
    loaded = read_signature(actor, upload_directory)
    if not loaded and workdrive_service and actor.get("signature_workdrive_resource_id"):
        try:
            content = workdrive_service.download_asset(str(actor["signature_workdrive_resource_id"]))
            metadata = {
                "filename": actor.get("signature_workdrive_filename") or actor.get("signature_filename") or "signature.png",
                "mime_type": actor.get("signature_mime_type") or "image/png",
            }
            loaded = metadata, content
        except (WorkDriveError, OSError, ValueError):
            return None
    if not loaded:
        return None
    metadata, content = loaded
    try:
        if not content or len(content) > MAX_SIGNATURE_BYTES:
            return None
        with PillowImage.open(BytesIO(content)) as image:
            if image.format != {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}.get(metadata["mime_type"]):
                return None
            if not (0 < image.width <= MAX_SIGNATURE_WIDTH and 0 < image.height <= MAX_SIGNATURE_HEIGHT):
                return None
            image.verify()
    except (OSError, UnidentifiedImageError, ValueError):
        return None
    return {
        "actor_user_id": actor.get("_id"),
        "actor_name": actor.get("name"),
        "actor_email": actor.get("email"),
        "original_filename": metadata.get("filename"),
        "mime_type": metadata.get("mime_type"),
        "width": metadata.get("width"),
        "height": metadata.get("height"),
        "captured_at": utcnow(),
        "content_sha256": sha256(content).hexdigest(),
        "content": content,
    }


def public_signature_snapshot(snapshot: Any) -> dict[str, Any] | None:
    """Return safe signature metadata without exposing image bytes in JSON."""
    if not isinstance(snapshot, dict):
        return None
    return {key: value for key, value in snapshot.items() if key != "content"}
