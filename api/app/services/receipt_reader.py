"""Run the receipt reader (Donut, ml/receipt_reader) inside the API, when it's installed.

The reading code stays in ml/receipt_reader/try_cord_v2.py (read_auto: whole when short, tiles
when tall, junk lines dropped), loaded from there so there's one copy. It needs torch and
transformers in the API venv (`pip install -e ".[reader]"`, CUDA torch first for a GPU) and the
trained weights: RECEIPT_MODEL_DIR, or else the first of MODEL_DIRS that's installed (synth_clean
is on the team Drive). Without them available() is False and /receipts returns the sample receipt.
"""

import importlib.util
import io
import json
import logging
import math
import re
import threading
from datetime import date
from pathlib import Path
from typing import NamedTuple

from PIL import Image, ImageOps

from app.config import get_settings

log = logging.getLogger(__name__)

REPO = Path(__file__).resolve().parents[3]
ML_READER = REPO / "ml" / "receipt_reader" / "try_cord_v2.py"
# The first of these that's installed. receipt_reader_count (Nov 21) also reads Walmart's
# "# ITEMS SOLD" line (19 of 20 real receipts) and reads as well as weights on 21 real receipts.
# receipt_reader_weights (Nov 19) also reads a weighed item's
# weight (6 of 6 on real receipts, none before). receipt_reader_long (trained with tiles of long
# receipts, Nov 18) reads a long receipt fully however the user crops it; synth_clean (the Drive's
# BEST) lost the top items of a 34-item receipt on 2 of 4 slightly different crops.
MODEL_DIRS = [
    REPO / "ml" / "weights" / "receipt_reader_count",
    REPO / "ml" / "weights" / "receipt_reader_weights",
    REPO / "ml" / "weights" / "receipt_reader_long",
    REPO / "ml" / "weights" / "receipt_reader_synth_clean",
]
_CODE = re.compile(r"(\d{4,})(?!.*\d{4,})")  # the last run of digits on a line is its code


class ReadLine(NamedTuple):
    name: str
    code: str
    price: str
    # A weighed line's weight and price per kg, as printed ("0.896 kg", "8.11"). Only models
    # trained with weights in the labels (CORD's cnt and unitprice) read them.
    weight: str = ""
    unit_price: str = ""


_lock = threading.Lock()  # one model load, and one receipt at a time on the GPU
_loaded: tuple | None = None


def model_dir() -> Path:
    if chosen := get_settings().receipt_model_dir:
        return Path(chosen)
    return next((d for d in MODEL_DIRS if (d / "model.safetensors").is_file()), MODEL_DIRS[-1])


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


def split_line(text: str, price: str, weight: str = "", unit_price: str = "") -> ReadLine:
    """CORD output puts the printed code after the name: "TOMATO 057836021900"."""
    text = " ".join(str(text).split())
    extra = (str(weight or "").strip(), str(unit_price or "").strip())
    match = _CODE.search(text)
    if not match:
        return ReadLine(text, "", str(price).strip(), *extra)
    name = " ".join((text[: match.start()] + text[match.end() :]).split())
    return ReadLine(name, match[1], str(price).strip(), *extra)


Corners = list[
    tuple[float, float]
]  # top-left, top-right, bottom-right, bottom-left; 0-1 of the photo
MIN_AREA = 0.02  # a receipt smaller than 2% of the photo is a slip of the finger, not a crop


def parse_corners(text: str) -> Corners:
    """The crop the user set on the phone, as sent: "[[x, y], ...]" with four points in 0-1.

    Raises ValueError with a message for the user when it isn't a usable crop.
    """
    try:
        points = [(float(x), float(y)) for x, y in json.loads(text)]
    except (ValueError, TypeError) as err:
        raise ValueError("The crop couldn't be read. Try setting the corners again.") from err
    if len(points) != 4 or not all(0 <= v <= 1 for point in points for v in point):
        raise ValueError("The crop needs four corners inside the photo.")
    # Shoelace formula: the outline's area, as a share of the photo.
    area = abs(
        sum(
            x1 * y2 - x2 * y1
            for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1], strict=True)
        )
    )
    if area / 2 < MIN_AREA:
        raise ValueError("The crop is too small. Drag the corners to the edges of the receipt.")
    return points


def straighten(image: Image.Image, corners: Corners) -> Image.Image:
    """Cut the receipt out along the user's four corners and square it up (fixes a tilted or
    angled photo). Corners at the photo's own edges leave it as it is."""
    if all(min(v, 1 - v) < 0.005 for point in corners for v in point):
        return image
    tl, tr, br, bl = [(x * image.width, y * image.height) for x, y in corners]
    width = (math.dist(tl, tr) + math.dist(bl, br)) / 2
    height = (math.dist(tl, bl) + math.dist(tr, br)) / 2
    # PIL's QUAD takes the source corners as upper-left, lower-left, lower-right, upper-right.
    return image.transform(
        (max(1, round(width)), max(1, round(height))),
        Image.Transform.QUAD,
        data=(*tl, *bl, *br, *tr),
        resample=Image.Resampling.BICUBIC,
    )


def open_photo(image_bytes: bytes, corners: Corners | None = None) -> Image.Image:
    """The photo upright (as the phone showed it), cut to the user's crop if there is one."""
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(image_bytes))).convert("RGB")
    return straighten(image, corners) if corners else image


class ReadReceipt(NamedTuple):
    lines: list[ReadLine]
    purchased_on: date | None  # the date printed in the footer, when it was read
    items_sold: int | None = None  # Walmart's "# ITEMS SOLD N", when the model read it


def read_lines(image_bytes: bytes, corners: Corners | None = None) -> ReadReceipt:
    """The receipt's item lines, date and printed item count.

    Blocking (seconds on a GPU), so run it in a thread."""
    module, (processor, model, device, prompt) = _load()
    image = open_photo(image_bytes, corners)
    with _lock:
        parsed = module.read_auto(image, processor, model, device, prompt)
    lines = [
        split_line(
            line.get("nm", ""), line.get("price", ""), line.get("cnt"), line.get("unitprice")
        )
        for line in parsed["menu"]
    ]  # cnt/unitprice: a weighed line's weight, read only by models trained with weights
    printed = parsed.get("date")
    return ReadReceipt(
        lines, date.fromisoformat(printed) if printed else None, parsed.get("items_sold")
    )
