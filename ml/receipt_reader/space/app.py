"""The receipt reader as a small web service, for a Hugging Face Space (Docker, free CPU tier).

The Pantry Pilot API sends it a receipt photo that's already cropped and upright, and gets back
read_auto's result unchanged: {"menu": [...], "date": "YYYY-MM-DD" | null, "items_sold": n | null}.
The API does everything after that (codes, names, best-before dates), as it does when it reads
locally (api/app/services/receipt_reader.py).

Settings (the Space's Settings → Variables and secrets):
- MODEL_REPO (variable): the Hugging Face model repo holding the trained weights, e.g.
  "pantry-pilot/receipt-reader". Downloaded once when the Space starts.
- HF_TOKEN (secret): only when that model repo is private.
- READER_TOKEN (secret): the shared password the API sends as X-Reader-Token, so strangers can't
  use the Space. Set the same value as RECEIPT_READER_TOKEN in the API's settings.

publish.py builds and uploads this Space; try_cord_v2.py is copied in next to this file.
"""

import io
import logging
import os
import secrets
import threading

from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from PIL import Image, UnidentifiedImageError

import try_cord_v2 as reader

log = logging.getLogger("receipt-reader")
logging.basicConfig(level=logging.INFO)

MAX_UPLOAD = 20 * 1024 * 1024  # bytes

app = FastAPI(title="Pantry Pilot receipt reader")

_model: tuple | None = None  # (processor, model, device, task prompt) once loaded
_load_error: str | None = None
_read_lock = threading.Lock()  # one receipt at a time: the free tier has 2 CPUs


def _load() -> None:
    """Download the weights and load them, in the background so the Space answers at once."""
    global _model, _load_error
    try:
        from huggingface_hub import snapshot_download

        repo = os.environ["MODEL_REPO"]
        folder = snapshot_download(repo, token=os.environ.get("HF_TOKEN") or None)
        log.info("loading the receipt reader from %s", repo)
        # A local folder, so load_model finds task_prompt.txt next to the weights.
        _model = reader.load_model(folder)
        log.info("receipt reader ready on %s", _model[2])
    except Exception as err:  # reported by / and /read instead of crashing the Space
        log.exception("couldn't load the receipt reader")
        _load_error = f"{type(err).__name__}: {err}"


threading.Thread(target=_load, name="load-model", daemon=True).start()


@app.get("/")
def health() -> dict:
    """Up, and whether the model has loaded. The API calls this to wake the Space early."""
    if _load_error:
        return {"status": "error", "ready": False, "error": _load_error}
    return {"status": "ok", "ready": _model is not None}


def _check_token(given: str | None) -> None:
    expected = os.environ.get("READER_TOKEN", "")
    if not expected:
        return  # no token set: open (only sensible for a private Space)
    if not given or not secrets.compare_digest(given, expected):
        raise HTTPException(status_code=401, detail="Wrong or missing X-Reader-Token")


def _read(data: bytes) -> dict:
    image = Image.open(io.BytesIO(data)).convert("RGB")
    processor, model, device, prompt = _model
    with _read_lock:
        return reader.read_auto(image, processor, model, device, prompt)


@app.post("/read")
async def read(
    image: UploadFile = File(...),
    x_reader_token: str | None = Header(default=None),
) -> dict:
    """A cropped, upright receipt photo -> read_auto's result. 503 while the model loads."""
    _check_token(x_reader_token)
    if _load_error:
        raise HTTPException(status_code=500, detail=f"The model didn't load: {_load_error}")
    if _model is None:
        raise HTTPException(status_code=503, detail="The model is still loading")
    data = await image.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(status_code=413, detail="That photo is too big")
    try:
        return await run_in_threadpool(_read, data)
    except UnidentifiedImageError as err:
        raise HTTPException(status_code=415, detail="That photo couldn't be opened") from err
