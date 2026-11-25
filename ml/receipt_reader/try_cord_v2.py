"""Baseline: run Donut fine-tuned on CORD v2 on one of our receipts, before any fine-tuning.

    python receipt_reader/try_cord_v2.py data/raw/walmart_001.jpg

Model: https://huggingface.co/naver-clova-ix/donut-base-finetuned-cord-v2
CORD is Indonesian restaurant receipts, so expect weak UPC output on Walmart receipts. That gap
is the baseline we report before fine-tuning on our labelled receipts (see receipt_reader/README.md).
To read and score a whole folder of receipts, use baseline.py.
"""

import argparse
import json
import math
import re
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

from PIL import Image

# torch and transformers are imported where the model is used, so the line helpers below
# (tiles, joining, tidying) load without them: the API's tests run them with no torch installed.

MODEL_ID = "naver-clova-ix/donut-base-finetuned-cord-v2"
TASK_PROMPT = "<s_cord-v2>"


def load_model(model_id: str = MODEL_ID):
    """(processor, model, device, task prompt), on the GPU when there is one.

    `model_id` is a Hugging Face id or a folder saved by train.py, whose task_prompt.txt says
    which token starts its output.
    """
    import torch
    from transformers import DonutProcessor, VisionEncoderDecoderModel

    device = "cuda" if torch.cuda.is_available() else "cpu"
    processor = DonutProcessor.from_pretrained(model_id)
    model = VisionEncoderDecoderModel.from_pretrained(model_id).to(device)
    model.eval()
    prompt_file = Path(model_id) / "task_prompt.txt"
    task_prompt = prompt_file.read_text(encoding="utf-8").strip() if prompt_file.is_file() else None
    return processor, model, device, task_prompt or TASK_PROMPT


def read_receipt(
    image: Image.Image, processor, model, device: str, task_prompt: str = TASK_PROMPT
) -> dict:
    """Donut's parse of one receipt image, as JSON (CORD: menu, sub_total, total; ours: items)."""
    import torch

    pixel_values = processor(image.convert("RGB"), return_tensors="pt").pixel_values.to(device)
    decoder_input_ids = processor.tokenizer(
        task_prompt, add_special_tokens=False, return_tensors="pt"
    ).input_ids.to(device)

    with torch.no_grad():
        outputs = model.generate(
            pixel_values,
            decoder_input_ids=decoder_input_ids,
            max_length=model.decoder.config.max_position_embeddings,
            pad_token_id=processor.tokenizer.pad_token_id,
            eos_token_id=processor.tokenizer.eos_token_id,
            use_cache=True,
            bad_words_ids=[[processor.tokenizer.unk_token_id]],
            return_dict_in_generate=True,
        )

    sequence = processor.batch_decode(outputs.sequences)[0]
    sequence = sequence.replace(processor.tokenizer.eos_token, "").replace(
        processor.tokenizer.pad_token, ""
    )
    sequence = re.sub(r"<.*?>", "", sequence, count=1).strip()  # drop the task prompt
    return processor.token2json(sequence)


TILE_OVERLAP = 0.2  # share of a tile's height that overlaps the next one
# --auto: half of each tile overlaps the next, so every line gets two chances. On the 34-item
# test receipt some tiles near the top of the item list came back empty (not just the ones that
# start at the barcode); with 0.2 overlap those lines were lost.
AUTO_OVERLAP = 0.5

MONEY = re.compile(r"^-?\d{1,4}\.\d{2}$")
CODE = re.compile(r"\d{8,}")
# Words from receipt headers, totals and the card-payment block, never from an item name.
NOT_ITEM = re.compile(
    r"\b(AID|TC#?|TERMINAL|APPROVED|APPROVAL|INTERAC|VISA|MASTERCARD|MCARD|DEBIT|CREDIT|"
    r"CHEQUING|TEND|SUBTOTAL|TOTAL|RRN|AUTH|ACCOUNT|SOLD|REGULATIONS|CHANGE DUE|"
    r"PIN|VERIFIED|PURCHASE|RECORD|THANK|MGR|REPRINT|"
    # Tax lines, also when the model glues "GST/HST" into one word ("GSTZHST", "GSTHST").
    r"[GPHQ]ST(?:\W?[A-Z]?[GPHQ]ST)?)\b",
    re.IGNORECASE,
)
# The purchase date in the footer: Walmart Canada prints MM/DD/YY ("11/11/26 09:08:20").
RECEIPT_DATE = re.compile(r"(?<!\d)(\d{2})/(\d{2})/(\d{2})(?!\d)")
# Walmart's count of items bought, printed above the items: "# ITEMS SOLD 41" (fees not counted).
ITEMS_SOLD = re.compile(r"ITEMS\s+SOLD\s*:?\s*(\d{1,3})\b", re.IGNORECASE)


def tile_boxes(
    width: int, height: int, aspect: float = 960 / 1280, overlap: float = TILE_OVERLAP
) -> list[tuple]:
    """Overlapping top-to-bottom tiles with Donut's input shape, or one box if it already fits.

    A tall receipt read whole is scaled to fit Donut's height, which shrinks the text; each tile
    is scaled to fit the width instead, so its text comes out bigger.
    """
    tile = round(width / aspect)
    if height <= tile * (1 + overlap):
        return [(0, 0, width, height)]
    step = tile * (1 - overlap)
    count = math.ceil((height - tile) / step) + 1
    tops = [round(i * (height - tile) / (count - 1)) for i in range(count)]
    return [(0, top, width, top + tile) for top in tops]


def _menu_lines(parsed) -> list[dict]:
    """The item lines in a parse. Usually {"menu": [...]}, but on some tiles the model answers
    with the lines themselves ([{"nm", "price"}, ...]); those used to be dropped, which lost 9
    lines of a 34-item receipt."""
    blocks = parsed if isinstance(parsed, list) else [parsed]
    lines = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if "menu" in block:
            menu = block["menu"]
            lines += [line for line in (menu if isinstance(menu, list) else [menu]) if line]
        elif "nm" in block:
            lines.append(block)
    return lines


def _similar(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def _same_line(a: dict, b: dict) -> bool:
    """The same printed line read twice (once per tile): same price, similar text.

    With a code on both, the code and the name must each be similar: "GV PMOZZ 627735276330" and
    "GV 3CHS BLD 627735276440" (both $4.98, next to each other) share most of their characters
    through the code alone, but are two products.
    """
    if str(a.get("price", "")).strip() != str(b.get("price", "")).strip():
        return False
    text_a, text_b = str(a.get("nm", "")), str(b.get("nm", ""))
    code_a, code_b = CODE.search(text_a), CODE.search(text_b)
    name_a, name_b = CODE.sub("", text_a).strip(), CODE.sub("", text_b).strip()
    if code_a and code_b:
        return _similar(code_a[0], code_b[0]) >= 0.8 and _similar(name_a, name_b) >= 0.6
    # A code on one side only (cut off at a tile's edge): the names decide.
    return _similar(name_a, name_b) >= 0.6


MAX_SKIPS = 2  # lines one tile has and the other doesn't, within one overlap


def _align(merged: list[dict], start: int, lines: list[dict], max_skips: int) -> list | None:
    """`merged` with `lines` joined on, if `lines` repeats `merged` from `start` to its end.

    Up to `max_skips` lines may be in one tile and not the other. A line that's the same as the
    one before it is a stutter (the model read it twice) and is kept once; any other is a line
    one tile missed, and is kept.
    """
    out = merged[:start]
    i, j, skips = start, 0, 0
    while i < len(merged) and j < len(lines):
        a, b = merged[i], lines[j]
        if _same_line(a, b):
            out.append(a)
            i, j = i + 1, j + 1
            continue
        skips += 1
        if skips > max_skips:
            return None
        if j + 1 < len(lines) and _same_line(a, lines[j + 1]):
            if not (out and _same_line(out[-1], b)):
                out.append(b)  # the earlier tiles missed it
            j += 1
        elif i + 1 == len(merged) or _same_line(merged[i + 1], b):
            if not (out and _same_line(out[-1], a)):
                out.append(a)  # this tile missed it
            i += 1
        else:
            return None
    return out + merged[i:] + lines[j:]


def _join(merged: list[dict], lines: list[dict]) -> list[dict]:
    """The lines so far with a new tile's lines added, the part both tiles saw kept once.

    The new tile's first line is lined up against every position in `merged`, and the rest must
    match to the end of `merged` (or of the tile). An exact run is preferred, so real repeats
    (two MUSHROOM lines) stay; then one with a stutter or a missed line. If nothing lines up,
    the tiles didn't overlap on any line and the new lines are all added.

    Up to MAX_SKIPS lines at the top of the new tile may match nothing: lines the earlier tile
    missed near its bottom edge (on a 2026-11-21 phone scan it skipped "CABBAGE GRN", which the
    next tile read). They are put back just before the line where the tiles start to match.
    """
    for head in range(MAX_SKIPS + 1):  # 0 first: the usual case, the tile's first line matches
        if found := _join_from(merged, lines[head:]):
            joined, start = found
            before = merged[start - 1] if start else None
            missed = [line for line in lines[:head] if not (before and _same_line(before, line))]
            return joined[:start] + missed + joined[start:]
    return merged + lines


def _join_from(merged: list[dict], lines: list[dict]) -> tuple[list[dict], int] | None:
    """_join with the new tile starting at `lines[0]`, and where in `merged` it starts; None if
    it doesn't line up. The joined lines begin with `merged[:start]`."""
    for max_skips in (0, MAX_SKIPS):
        for start in range(len(merged)):
            if lines and _same_line(merged[start], lines[0]):
                joined = _align(merged, start, lines, max_skips)
                if joined is not None:
                    return joined, start
    # The tiles start the same but then disagree by more than MAX_SKIPS lines: one tile looped
    # (a 2026-11-21 model read a milk, fee and deposit 7 times where the receipt has 5). Adding
    # the whole tile would read the top of the receipt twice, so the new tile's reading is kept
    # from where they start to match.
    start, run = _longest_match(merged, lines)
    return (merged[:start] + lines, start) if run >= MIN_MATCH else None


MIN_MATCH = 3  # lines in a row both tiles read the same: enough to say the tiles overlap


def _longest_match(merged: list[dict], lines: list[dict]) -> tuple[int, int]:
    """Where in `merged` the new tile's first lines repeat it the longest, and for how many."""
    best = (0, 0)
    for start in range(len(merged)):
        run = 0
        while (
            start + run < len(merged)
            and run < len(lines)
            and _same_line(merged[start + run], lines[run])
        ):
            run += 1
        if run > best[1]:
            best = (start, run)
    return best


def find_date(lines: list[dict]) -> str | None:
    """The receipt's date ("2026-11-11") from the first MM/DD/YY in its raw lines, or None."""
    for line in lines:
        text = f"{line.get('nm', '')} {line.get('price', '')}"
        for month, day, year in RECEIPT_DATE.findall(text):
            try:
                return date(2000 + int(year), int(month), int(day)).isoformat()
            except ValueError:
                continue
    return None


def find_items_sold(lines: list[dict]) -> int | None:
    """The receipt's printed item count ("# ITEMS SOLD 41" -> 41) from its raw lines, or None."""
    for line in lines:
        if found := ITEMS_SOLD.search(str(line.get("nm", ""))):
            return int(found[1])
    return None


MAX_RUN = 4  # the same line this many times in a row is real; more is the model looping


def drop_loops(lines: list[dict]) -> list[dict]:
    """Cut a run of more than MAX_RUN lines with the same code (or, without one, the same text)
    down to one. A model can get stuck repeating a line: a 2026-11-20 model read Corn Flakes 23
    times on an 8-item receipt. Real repeats (2 BLUEBERRIES, 5 milks with a fee between each)
    stay, since they are short runs."""
    def key(line: dict) -> str:
        text = str(line.get("nm", ""))
        found = CODE.search(text)
        return found[0] if found else text

    out: list[dict] = []
    i = 0
    while i < len(lines):
        j = i
        while j < len(lines) and key(lines[j]) == key(lines[i]):
            j += 1
        out += lines[i:j] if j - i <= MAX_RUN else lines[i : i + 1]
        i = j
    return out


def _is_mark(line: dict) -> bool:
    """A priceless line that only carries the date or the item count, not an item."""
    price = str(line.get("price", "")).replace(",", "").strip()
    text = str(line.get("nm", ""))
    return not MONEY.match(price) and bool(RECEIPT_DATE.search(text) or ITEMS_SOLD.search(text))


def read_tiled(
    image: Image.Image,
    processor,
    model,
    device: str,
    task_prompt: str = TASK_PROMPT,
    overlap: float = TILE_OVERLAP,
):
    """Read a tall receipt in overlapping tiles and join the menu lines (CORD-format models).

    The run of lines at the start of a tile that repeats the end of the lines so far is kept
    once (see _join). Matching the whole run keeps real repeats (two MUSHROOM lines) and allows
    one tile to misread a letter the other got right.
    """
    image = image.convert("RGB")
    merged: list[dict] = []
    marks: list[dict] = []  # date and item-count lines, kept out of the join
    for box in tile_boxes(*image.size, overlap=overlap):
        lines = _menu_lines(read_receipt(image.crop(box), processor, model, device, task_prompt))
        lines = drop_loops(lines)
        marks += [line for line in lines if _is_mark(line)]
        merged = _join(merged, [line for line in lines if not _is_mark(line)])
    return {"menu": merged, "marks": marks}


def tidy_lines(lines: list[dict]) -> list[dict]:
    """Drop lines that can't be items: no money-shaped price (header and card-payment text
    read as a line, e.g. price "1617"), header or payment words (NOT_ITEM), or no barcode and
    a price equal to the sum of the lines above it (the subtotal read as an item)."""
    kept: list[dict] = []
    for line in lines:
        price = str(line.get("price", "")).replace(",", "").strip()
        if not MONEY.match(price) or NOT_ITEM.search(str(line.get("nm", ""))):
            continue
        total = sum(float(k["price"]) for k in kept)
        is_sum = len(kept) >= 2 and abs(float(price) - total) < 0.005
        if is_sum and not CODE.search(str(line.get("nm", ""))):
            continue
        kept.append({**line, "price": price})
    return kept


def read_auto(image: Image.Image, processor, model, device: str, task_prompt: str = TASK_PROMPT):
    """What the app should run: whole when the receipt fits one tile, tiles with half overlap
    when it's tall, then tidy_lines. "date" is the receipt's date (find_date) and "items_sold" its
    printed item count (find_items_sold), both read from lines tidy_lines would drop."""
    parsed = read_tiled(image, processor, model, device, task_prompt, overlap=AUTO_OVERLAP)
    lines = _menu_lines(parsed)
    raw = parsed["marks"] + lines
    return {"menu": tidy_lines(lines), "date": find_date(raw), "items_sold": find_items_sold(raw)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("image", help="path to a receipt photo")
    args = parser.parse_args()

    processor, model, device, task_prompt = load_model()
    parsed = read_receipt(Image.open(args.image), processor, model, device, task_prompt)
    print(json.dumps(parsed, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
