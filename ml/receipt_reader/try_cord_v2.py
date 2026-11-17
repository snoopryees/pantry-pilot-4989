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
from difflib import SequenceMatcher
from pathlib import Path

import torch
from PIL import Image
from transformers import DonutProcessor, VisionEncoderDecoderModel

MODEL_ID = "naver-clova-ix/donut-base-finetuned-cord-v2"
TASK_PROMPT = "<s_cord-v2>"


def load_model(model_id: str = MODEL_ID):
    """(processor, model, device, task prompt), on the GPU when there is one.

    `model_id` is a Hugging Face id or a folder saved by train.py, whose task_prompt.txt says
    which token starts its output.
    """
    device = "cuda" if torch.cuda.is_available() else "cpu"
    processor = DonutProcessor.from_pretrained(model_id)
    model = VisionEncoderDecoderModel.from_pretrained(model_id).to(device)
    model.eval()
    prompt_file = Path(model_id) / "task_prompt.txt"
    task_prompt = prompt_file.read_text(encoding="utf-8").strip() if prompt_file.is_file() else None
    return processor, model, device, task_prompt or TASK_PROMPT


@torch.no_grad()
def read_receipt(
    image: Image.Image, processor, model, device: str, task_prompt: str = TASK_PROMPT
) -> dict:
    """Donut's parse of one receipt image, as JSON (CORD: menu, sub_total, total; ours: items)."""
    pixel_values = processor(image.convert("RGB"), return_tensors="pt").pixel_values.to(device)
    decoder_input_ids = processor.tokenizer(
        task_prompt, add_special_tokens=False, return_tensors="pt"
    ).input_ids.to(device)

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
    r"CHEQUING|TEND|SUBTOTAL|TOTAL|GST|PST|HST|RRN|AUTH|ACCOUNT|SOLD|REGULATIONS|CHANGE DUE)\b",
    re.IGNORECASE,
)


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
    blocks = parsed if isinstance(parsed, list) else [parsed]
    lines = []
    for block in blocks:
        if isinstance(block, dict):
            menu = block.get("menu", [])
            lines += [line for line in (menu if isinstance(menu, list) else [menu]) if line]
    return lines


def _same_line(a: dict, b: dict) -> bool:
    """The same printed line read twice (once per tile): same price, similar text."""
    if str(a.get("price", "")).strip() != str(b.get("price", "")).strip():
        return False
    return SequenceMatcher(None, str(a.get("nm", "")), str(b.get("nm", ""))).ratio() >= 0.6


def _overlap(merged: list[dict], lines: list[dict]) -> int:
    """How many of `lines` repeat what's already in `merged` (the part both tiles saw).

    The new tile's first lines are lined up against every position in `merged`, earliest
    first, and must match all the way to its end. A tile can start before the previous one's
    last line, and can miss a line the previous one read (one of four POK CARDS), so the
    repeat isn't always the end of `merged`.
    """
    for start in range(len(merged)):
        k = min(len(merged) - start, len(lines))
        if k and all(_same_line(a, b) for a, b in zip(merged[start : start + k], lines[:k])):
            return k
    return 0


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
    once. Matching the whole run keeps real repeats (two MUSHROOM lines) and allows one tile
    to misread a letter the other got right.
    """
    image = image.convert("RGB")
    merged: list[dict] = []
    for box in tile_boxes(*image.size, overlap=overlap):
        lines = _menu_lines(read_receipt(image.crop(box), processor, model, device, task_prompt))
        merged += lines[_overlap(merged, lines) :]
    return {"menu": merged}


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
    when it's tall, then tidy_lines."""
    parsed = read_tiled(image, processor, model, device, task_prompt, overlap=AUTO_OVERLAP)
    return {"menu": tidy_lines(_menu_lines(parsed))}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("image", help="path to a receipt photo")
    args = parser.parse_args()

    processor, model, device, task_prompt = load_model()
    parsed = read_receipt(Image.open(args.image), processor, model, device, task_prompt)
    print(json.dumps(parsed, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
