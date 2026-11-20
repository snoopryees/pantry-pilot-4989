"""Send a shared haul photo straight to the team's Roboflow project, with its boxes.

Off unless ROBOFLOW_API_KEY is set in api/.env. Without it, shared photos only go to the
training_photos table, and `python -m app.export_training` writes them out for a batch upload.
Each photo lands in the "Pantry Pilot app" batch, tagged "app", so it can be checked before it's
added to the dataset. Retraining is still a separate step: Roboflow only collects the photos.
"""

import logging

import httpx

from app.config import Settings
from app.services.yolo_labels import class_ids, yolo_lines

log = logging.getLogger(__name__)

API = "https://api.roboflow.com"
BATCH = "Pantry Pilot app"
TAG = "app"
TIMEOUT = 30.0


def enabled(settings: Settings) -> bool:
    return bool(settings.roboflow_api_key and settings.roboflow_project)


def upload(settings: Settings, name: str, jpeg: bytes, labels: list[dict]) -> str | None:
    """Upload one photo, then its boxes as YOLO text. Returns Roboflow's image id, or None when
    it failed (logged; the photo is still in the database, so the export can send it later)."""
    project = settings.roboflow_project
    key = {"api_key": settings.roboflow_api_key}
    try:
        res = httpx.post(
            f"{API}/dataset/{project}/upload",
            params={**key, "name": f"{name}.jpg", "split": "train", "batch": BATCH, "tag": TAG},
            files={"file": (f"{name}.jpg", jpeg, "image/jpeg")},
            timeout=TIMEOUT,
        )
        res.raise_for_status()
        image_id = res.json().get("id")
        if not image_id:
            raise ValueError(f"no image id in {res.text[:200]}")

        ids = class_ids()
        lines, _missing = yolo_lines(labels, ids)
        if lines:  # a photo with no boxes stays unannotated, to be marked "null" in Roboflow
            res = httpx.post(
                f"{API}/dataset/{project}/annotate/{image_id}",
                params={**key, "name": f"{name}.txt"},
                json={
                    "annotationFile": "\n".join(lines),
                    "labelmap": {str(i): label for label, i in ids.items()},
                },
                timeout=TIMEOUT,
            )
            res.raise_for_status()
        return image_id
    except (httpx.HTTPError, ValueError) as err:
        # The key is a query parameter, so never log the request itself.
        log.warning("Roboflow upload of %s failed: %s", name, type(err).__name__)
        return None
