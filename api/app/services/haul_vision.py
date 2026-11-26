"""Haul photos the grocery detector found nothing in: ask Gemini what loose food is there.

The detector runs in the browser and is the first choice, because the photo stays on the phone.
Only when it finds nothing (or isn't set up on the device) does the web app send the photo here,
and this asks a Gemini vision model for the foods it can see, with a box around each. Answers
are kept only for labels the app knows (haul.LABELS), so the reply turns into the same
detections the detector gives and the user checks them on the same photo editor.
"""

import base64
import io
import logging

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from PIL import Image, ImageOps

from app.config import get_settings
from app.llm.json_reply import parse_json_object
from app.services.haul import LABELS

log = logging.getLogger(__name__)

MAX_SIDE = 1024  # plenty for naming produce; smaller is faster and sends less
JPEG_QUALITY = 85
TIMEOUT = 20  # seconds per model; the user is waiting on the photo
MAX_ITEMS = 40
ASKS = 2  # an empty answer is asked once more (see identify)
# Gemini doesn't give a confidence. Its boxes start below the detector's usual scores, so they
# read as suggestions to check, but above the detector's own showing threshold.
CONFIDENCE = 0.5

PROMPT = """This is a photo of groceries, taken from above. Find every loose food item in it \
(fresh produce and trays of fresh meat), and only those.

For each item, give its label and a box. Use only these labels:
{labels}
Skip anything that isn't one of them, such as packaged or canned food, bags, people and \
tables. A tray of raw meat is "meat_tray". Give each item its own box, even when several \
of the same food are together.

Reply with only a JSON object:
{{"items": [{{"label": "apple", "box_2d": [ymin, xmin, ymax, xmax]}}]}}
Box values run from 0 to 1000 across the photo. If there is no loose food, reply \
{{"items": []}}."""


class VisionUnavailable(RuntimeError):
    """No Gemini key (or LLM_LOCAL_ONLY), so there's no fallback to ask."""


def _vision_model() -> BaseChatModel:
    s = get_settings()
    if s.llm_local_only or not s.gemini_api_key:
        raise VisionUnavailable("Set GEMINI_API_KEY to look at haul photos with Gemini")
    from langchain_google_genai import ChatGoogleGenerativeAI

    names = [n.strip() for n in s.haul_vision_models.split(",") if n.strip()]
    if not names:
        raise VisionUnavailable("Set HAUL_VISION_MODELS to at least one Gemini model")
    # A popular model is often busy (503 "high demand"), so the next one is tried.
    primary, *fallbacks = [
        ChatGoogleGenerativeAI(
            model=name,
            google_api_key=s.gemini_api_key,
            timeout=TIMEOUT,
            max_retries=0,
            response_mime_type="application/json",
        )
        for name in names
    ]
    return primary.with_fallbacks(fallbacks) if fallbacks else primary


def shrink(data: bytes) -> bytes:
    """Upright, at most MAX_SIDE on the long side, as a JPEG with no metadata (EXIF can hold
    where the photo was taken). Raises PIL's errors for something that isn't a photo."""
    with Image.open(io.BytesIO(data)) as image:
        upright = ImageOps.exif_transpose(image).convert("RGB")
    upright.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    upright.save(out, format="JPEG", quality=JPEG_QUALITY)
    return out.getvalue()


def _box(box_2d) -> dict | None:
    """Gemini's [ymin, xmin, ymax, xmax] in 0-1000 -> {x, y, w, h} fractions, or None."""
    try:
        ymin, xmin, ymax, xmax = (min(max(float(v), 0.0), 1000.0) / 1000 for v in box_2d)
    except (TypeError, ValueError):
        return None
    x, y = min(xmin, xmax), min(ymin, ymax)
    w, h = abs(xmax - xmin), abs(ymax - ymin)
    if w < 0.01 or h < 0.01:  # a point, not a box
        return None
    return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}


def to_detections(reply: dict) -> list[dict]:
    """The model's items -> detections like the browser detector's, for known labels only."""
    found = []
    for item in reply.get("items") or []:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label", "")).strip().lower().replace(" ", "_")
        box = _box(item.get("box_2d"))
        if label in LABELS and box:
            found.append({"label": label, "confidence": CONFIDENCE, "box": box})
        if len(found) == MAX_ITEMS:
            break
    return [{"id": f"g{i}", **d} for i, d in enumerate(found, start=1)]


def identify(jpeg_bytes: bytes) -> list[dict]:
    """The loose foods Gemini sees in a photo already through shrink(), as detections.
    Blocking; run in a thread.

    Raises VisionUnavailable without a key, and the provider's own errors when the call fails.
    An unreadable reply counts as nothing found."""
    model = _vision_model()
    jpeg = base64.b64encode(jpeg_bytes).decode()
    message = HumanMessage(
        content=[
            {"type": "text", "text": PROMPT.format(labels=", ".join(sorted(LABELS)))},
            {"type": "image_url", "image_url": f"data:image/jpeg;base64,{jpeg}"},
        ]
    )
    # The lite model sometimes answers "nothing" for a photo it reads fine the next time (about
    # 1 in 10 on real produce photos), so an empty answer is asked once more.
    for _ in range(ASKS):
        found = _ask(model, message)
        if found:
            return found
    return []


def _ask(model: BaseChatModel, message: HumanMessage) -> list[dict]:
    reply = model.invoke([message])
    try:
        parsed = parse_json_object(reply.text)
    except ValueError:
        log.warning("Gemini's haul photo reply wasn't a JSON object: %.200s", reply.text)
        return []
    return to_detections(parsed)
