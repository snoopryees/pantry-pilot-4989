"""Run the receipt reader (Donut, ml/receipt_reader) inside the API, when it's installed.

The reading code stays in ml/receipt_reader/try_cord_v2.py (read_auto: whole when short, tiles
when tall, junk lines dropped), loaded from there so there's one copy. It needs torch and
transformers in the API venv (`pip install -e ".[reader]"`, CUDA torch first for a GPU) and the
trained weights folder (RECEIPT_MODEL_DIR, default ml/weights/receipt_reader_synth_clean, from the
team Drive). Without them available() is False and /receipts returns the sample receipt.
"""

import importlib.util
import io
import logging
import re
import threading
from pathlib import Path
from typing import NamedTuple

from app.config import get_settings

log = logging.getLogger(__name__)

REPO = Path(__file__).resolve().parents[3]
ML_READER = REPO / "ml" / "receipt_reader" / "try_cord_v2.py"
DEFAULT_MODEL_DIR = REPO / "ml" / "weights" / "receipt_reader_synth_clean"
_CODE = re.compile(r"(\d{4,})(?!.*\d{4,})")  # the last run of digits on a line is its code


class ReadLine(NamedTuple):
    name: str
    code: str
    price: str


_lock = threading.Lock()  # one model load, and one receipt at a time on the GPU
_loaded: tuple | None = None


def model_dir() -> Path:
    return Path(get_settings().receipt_model_dir or DEFAULT_MODEL_DIR)


def available() -> bool:
    return (
        importlib.util.find_spec("torch") is not None
        and importlib.util.find_spec("transformers") is not None
        and (model_dir() / "model.safetensors").is_file()
        and ML_READER.is_file()
    )


def _load() -> tuple:
    global _loaded
    with _lock:
        if _loaded is None:
            spec = importlib.util.spec_from_file_location("pantry_receipt_reader", ML_READER)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            log.info("loading the receipt reader from %s", model_dir())
            _loaded = (module, module.load_model(str(model_dir())))
    return _loaded


def warm_up() -> None:
    """Start loading the model in a background thread, if the reader is installed."""
    if not available():
        return

    def load() -> None:
        try:
            _load()
        except Exception:  # the first scan will try again and report it
            log.exception("couldn't load the receipt reader")

    threading.Thread(target=load, name="receipt-reader-warm-up", daemon=True).start()


def split_line(text: str, price: str) -> ReadLine:
    """CORD output puts the printed code after the name: "TOMATO 057836021900"."""
    text = " ".join(str(text).split())
    match = _CODE.search(text)
    if not match:
        return ReadLine(text, "", str(price).strip())
    name = " ".join((text[: match.start()] + text[match.end() :]).split())
    return ReadLine(name, match[1], str(price).strip())


def read_lines(image_bytes: bytes) -> list[ReadLine]:
    """The receipt's item lines. Blocking (seconds on a GPU), so run it in a thread."""
    from PIL import Image, ImageOps

    module, (processor, model, device, prompt) = _load()
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(image_bytes))).convert("RGB")
    with _lock:
        parsed = module.read_auto(image, processor, model, device, prompt)
    return [split_line(line.get("nm", ""), line.get("price", "")) for line in parsed["menu"]]
