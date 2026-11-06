"""Baseline: run Donut fine-tuned on CORD v2 on one of our receipts, before any fine-tuning.

    python receipt_reader/try_cord_v2.py data/raw/walmart_001.jpg

Model: https://huggingface.co/naver-clova-ix/donut-base-finetuned-cord-v2
CORD is Indonesian restaurant receipts, so expect weak UPC output on Walmart receipts. That gap
is the baseline we report before fine-tuning on our labelled receipts (see receipt_reader/README.md).
"""

import argparse
import json
import re

import torch
from PIL import Image
from transformers import DonutProcessor, VisionEncoderDecoderModel

MODEL_ID = "naver-clova-ix/donut-base-finetuned-cord-v2"
TASK_PROMPT = "<s_cord-v2>"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("image", help="path to a receipt photo")
    args = parser.parse_args()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    processor = DonutProcessor.from_pretrained(MODEL_ID)
    model = VisionEncoderDecoderModel.from_pretrained(MODEL_ID).to(device)

    image = Image.open(args.image).convert("RGB")
    pixel_values = processor(image, return_tensors="pt").pixel_values.to(device)
    decoder_input_ids = processor.tokenizer(
        TASK_PROMPT, add_special_tokens=False, return_tensors="pt"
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
    print(json.dumps(processor.token2json(sequence), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
