"""Baseline: run Donut fine-tuned on CORD v2 on one of our receipts, before any fine-tuning.

    python receipt_reader/try_cord_v2.py data/raw/walmart_001.jpg

Model: https://huggingface.co/naver-clova-ix/donut-base-finetuned-cord-v2
CORD is Indonesian restaurant receipts, so expect weak UPC output on Walmart receipts. That gap
is the baseline we report before fine-tuning on our labelled receipts (see receipt_reader/README.md).
To read and score a whole folder of receipts, use baseline.py.
"""

import argparse
import json
import re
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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("image", help="path to a receipt photo")
    args = parser.parse_args()

    processor, model, device, task_prompt = load_model()
    parsed = read_receipt(Image.open(args.image), processor, model, device, task_prompt)
    print(json.dumps(parsed, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
