# Receipt reader (Donut)

Goal: receipt photo → JSON lines with `upc`, `name`, `weight`, `price`, plus `purchase_date`.

## Steps
1. **Baseline:** run `try_cord_v2.py` on 5 to 10 of our receipts and save the outputs for the report. `python receipt_reader/baseline.py data/raw/my_receipts` reads a whole folder and scores item precision/recall against the folder's `ground_truth.json` (format in the script's docstring). First run, 5 receipts (2 Costco, 3 Walmart Canada): 8% item recall, 10% precision, 0/5 totals right. It reads much of the text but treats headers as items and pairs prices with the wrong lines.
2. **Label:** annotate our 30 to 50 receipts in [Label Studio](https://labelstud.io/), then export to the Donut JSON format (`ground_truth` with a `gt_parse` object). Split them into train, val and a held-out test set.
3. **Fine-tune:** start from `naver-clova-ix/donut-base-finetuned-cord-v2` and follow the
   [NielsRogge Donut notebooks](https://github.com/NielsRogge/Transformers-Tutorials/tree/master/Donut). Add our new field tokens to the tokenizer. Augment the images (rotation, blur, brightness).
4. **Evaluate:** measure item precision and recall on the held-out receipts (proposal: evaluation).
5. Save the weights to `ml/weights/receipt_reader/`, which is gitignored. Share them through Hugging Face Hub or Drive.

## Links
- Model: https://huggingface.co/naver-clova-ix/donut-base-finetuned-cord-v2
- Base: https://huggingface.co/naver-clova-ix/donut-base
- CORD v2: https://huggingface.co/datasets/naver-clova-ix/cord-v2
- Donut repo: https://github.com/clovaai/donut
