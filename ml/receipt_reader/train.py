"""Fine-tune Donut on our receipts (run prepare_data.py first).

    python receipt_reader/train.py                  # CORD format, saves to weights/receipt_reader
    python receipt_reader/train.py --schema ours    # our own fields (needs far more receipts)

Starts from the CORD v2 model and trains on data/donut/train with light augmentation (small
rotations, lighting, blur). After every epoch it measures the loss on data/donut/validation and
keeps the best epoch. Then score it on the held-out receipts:

    python receipt_reader/baseline.py data/donut/test --model weights/receipt_reader

Two output formats:
- "cord" (default): the model keeps CORD's format, one menu line per item with the printed code in
  the name ({"menu": [{"nm": "TOMATO 057836021900", "price": "3.94"}]}), so it only has to learn
  to read our receipts. This is what works with a few dozen receipts.
- "ours": new tokens for our schema (store, purchase_date, items with name/code/price). With 27
  training receipts the model learned the format but not the reading: it gave every receipt the
  same date and repeated one word. Try it again once we have hundreds of receipts.

Fits a GPU with 11 GB (batch 1, fp16, gradient checkpointing). On CPU it works but is very slow.
"""

import argparse
import json
import math
import random
import re
import time
from pathlib import Path

import torch
from PIL import Image, ImageFilter
from torch.utils.data import DataLoader, Dataset
from torchvision import transforms
from transformers import DonutProcessor, VisionEncoderDecoderModel, get_cosine_schedule_with_warmup

from try_cord_v2 import MODEL_ID

ML = Path(__file__).resolve().parent.parent
DATA = ML / "data" / "donut"
TASK_PROMPT = "<s_receipt>"
CORD_PROMPT = "<s_cord-v2>"
FIELDS = ["store", "purchase_date", "items", "name", "code", "price", "weight", "type"]
MAX_LENGTH = 768  # the CORD decoder's position limit
IGNORE = -100


def json2token(value) -> str:
    """Donut's target text: {"items": [{"name": "X"}]} -> <s_items><s_name>X</s_name></s_items>."""
    if isinstance(value, dict):
        return "".join(f"<s_{k}>{json2token(v)}</s_{k}>" for k, v in value.items())
    if isinstance(value, list):
        return "<sep/>".join(json2token(v) for v in value)
    return str(value)


WEIGHT = re.compile(r"(\d+\.\d+)\s*kg\s*@\s*\$?(\d+\.\d{2})")


def printed_date(iso: str) -> str:
    """"2026-11-20" as Walmart prints it in the footer: "11/20/26"."""
    year, month, day = iso.split("-")
    return f"{month}/{day}/{year[2:]}"


def as_cord(parse: dict, dates: bool = False) -> dict:
    """Our labels in CORD's format: one menu line per item, the printed code after the name.

    A weighed line's weight ("0.896 kg @ $8.11 /kg") goes in CORD's own cnt ("0.896 kg") and
    unitprice ("8.11") fields, which the CORD model's tokenizer already has.

    A Walmart receipt's "# ITEMS SOLD N" line comes first, as an extra line with no price: no new
    tokens, and read_auto pulls it out before tidy_lines (which drops priceless lines) runs.
    Other stores print it differently, so their receipts don't get it. With dates=True the
    footer date ("11/20/26") comes last too; that model (2026-11-20) read the count on 19 of 20
    real receipts but the date on only 6 of 21, and looped, so dates are off by default.
    """
    walmart = parse.get("store") == "Walmart"
    menu = []
    if walmart and parse.get("items_sold") is not None:
        menu.append({"nm": f"# ITEMS SOLD {parse['items_sold']}"})
    for item in parse.get("items", []):
        line = {"nm": " ".join(p for p in (item.get("name", ""), item.get("code", "")) if p)}
        if match := WEIGHT.search(item.get("weight", "")):
            line["cnt"] = f"{match[1]} kg"
            line["unitprice"] = match[2]
        line["price"] = item["price"]
        menu.append(line)
    if dates and walmart and parse.get("purchase_date"):
        menu.append({"nm": printed_date(parse["purchase_date"])})
    return {"menu": menu}


class Receipts(Dataset):
    def __init__(self, split: str, processor: DonutProcessor, augment: bool, schema: str):
        folder = DATA / split
        self.processor = processor
        self.samples = []
        for line in (folder / "metadata.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                parse = json.loads(row["ground_truth"])["gt_parse"]
                for item in parse.get("items", []):
                    item.pop("food", None)  # a scoring label, not something to read
                target = json2token(as_cord(parse) if schema == "cord" else parse)
                self.samples.append((folder / row["file_name"], target))
        self.augment = (
            transforms.Compose(
                [
                    transforms.RandomRotation(3, expand=True, fill=(255, 255, 255)),
                    transforms.ColorJitter(brightness=0.3, contrast=0.3),
                ]
            )
            if augment
            else None
        )

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, index: int):
        path, target = self.samples[index]
        image = Image.open(path).convert("RGB")
        if self.augment is not None:
            image = self.augment(image)
            if random.random() < 0.3:
                image = image.filter(ImageFilter.GaussianBlur(radius=random.uniform(0.5, 1.2)))
        pixel_values = self.processor(image, return_tensors="pt").pixel_values[0]
        tokenizer = self.processor.tokenizer
        labels = tokenizer(
            target + tokenizer.eos_token,
            add_special_tokens=False,
            max_length=MAX_LENGTH,
            truncation=True,
            padding="max_length",
            return_tensors="pt",
        ).input_ids[0]
        labels[labels == tokenizer.pad_token_id] = IGNORE
        return pixel_values, labels


def add_schema_tokens(processor: DonutProcessor, model: VisionEncoderDecoderModel) -> None:
    tokens = [TASK_PROMPT] + [t for f in FIELDS for t in (f"<s_{f}>", f"</s_{f}>")]
    processor.tokenizer.add_tokens(tokens, special_tokens=True)
    model.decoder.resize_token_embeddings(len(processor.tokenizer))
    model.config.pad_token_id = processor.tokenizer.pad_token_id
    model.config.decoder_start_token_id = processor.tokenizer.convert_tokens_to_ids(TASK_PROMPT)


@torch.no_grad()
def validation_loss(model, loader, device) -> float:
    model.eval()
    total = 0.0
    for pixel_values, labels in loader:
        with torch.autocast(device_type=device, dtype=torch.float16, enabled=device == "cuda"):
            total += model(pixel_values.to(device), labels=labels.to(device)).loss.item()
    model.train()
    return total / max(len(loader), 1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--schema", choices=["cord", "ours"], default="cord")
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--lr", type=float, default=3e-5)
    parser.add_argument("--accumulate", type=int, default=1, help="receipts per optimizer step")
    parser.add_argument("--out", type=Path, default=ML / "weights" / "receipt_reader")
    parser.add_argument("--seed", type=int, default=4989)
    args = parser.parse_args()

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    processor = DonutProcessor.from_pretrained(MODEL_ID)
    model = VisionEncoderDecoderModel.from_pretrained(MODEL_ID)
    if args.schema == "ours":
        add_schema_tokens(processor, model)
        task_prompt = TASK_PROMPT
    else:
        task_prompt = CORD_PROMPT
        model.config.pad_token_id = processor.tokenizer.pad_token_id
        model.config.decoder_start_token_id = processor.tokenizer.convert_tokens_to_ids(CORD_PROMPT)
    model.gradient_checkpointing_enable()
    model.config.use_cache = False
    model.to(device).train()

    train = Receipts("train", processor, augment=True, schema=args.schema)
    longest = max(len(processor.tokenizer(t).input_ids) for _, t in train.samples)
    print(f"{len(train)} training receipts, longest label {longest} tokens (limit {MAX_LENGTH})")
    train_loader = DataLoader(train, batch_size=1, shuffle=True)
    val_loader = DataLoader(
        Receipts("validation", processor, augment=False, schema=args.schema), batch_size=1
    )

    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr)
    steps = math.ceil(len(train_loader) / args.accumulate) * args.epochs
    scheduler = get_cosine_schedule_with_warmup(optimizer, max(1, steps // 10), steps)
    scaler = torch.amp.GradScaler(enabled=device == "cuda")

    best = math.inf
    for epoch in range(1, args.epochs + 1):
        start, train_total = time.perf_counter(), 0.0
        for step, (pixel_values, labels) in enumerate(train_loader, start=1):
            with torch.autocast(device_type=device, dtype=torch.float16, enabled=device == "cuda"):
                loss = model(pixel_values.to(device), labels=labels.to(device)).loss
            scaler.scale(loss / args.accumulate).backward()
            train_total += loss.item()
            if step % args.accumulate == 0 or step == len(train_loader):
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                scaler.step(optimizer)
                scaler.update()
                optimizer.zero_grad()
                scheduler.step()

        val = validation_loss(model, val_loader, device)
        saved = ""
        if val < best:
            best = val
            model.config.use_cache = True
            model.save_pretrained(args.out)
            processor.save_pretrained(args.out)
            (args.out / "task_prompt.txt").write_text(task_prompt, encoding="utf-8")
            model.config.use_cache = False
            saved = "  saved"
        print(
            f"epoch {epoch:2}/{args.epochs}  train loss {train_total / len(train_loader):.3f}  "
            f"val loss {val:.3f}  {time.perf_counter() - start:4.0f}s{saved}",
            flush=True,
        )
    print(f"Best validation loss {best:.3f}. Weights in {args.out}")


if __name__ == "__main__":
    main()
