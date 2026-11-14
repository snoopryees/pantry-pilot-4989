# Receipt reader (Donut)

Goal: receipt photo → JSON lines with `upc`, `name`, `weight`, `price`, plus `purchase_date`.

## Run it (from `ml/`, with the ml venv)
```bash
python receipt_reader/prepare_data.py                        # -> data/donut/{train,validation,test}
python receipt_reader/baseline.py data/donut/test            # score the CORD model (before)
python receipt_reader/train.py                               # ~10 min on an RTX 2080 Ti
python receipt_reader/baseline.py data/donut/test --model weights/receipt_reader   # after
```
- **Data:** `prepare_data.py` combines `data/labelled/public_receipts/metadata.jsonl` (30 public receipts, Donut `gt_parse` format) with our own receipts in `data/raw/my_receipts/ground_truth.json` (format in `baseline.py`). The 6 test receipts are fixed in `TEST` so scores stay comparable: 2 of ours (Walmart Canada, Costco) and 4 public ones. Add new receipts to `ground_truth.json` and rerun it.
- **Scoring:** an item counts as read when a predicted line has the right price and a similar name (codes may be in the name). `baseline.py` also works on any folder with a `ground_truth.json`.
- **Weights** go to `ml/weights/receipt_reader/` (gitignored, ~800 MB). Share them through Hugging Face Hub or Drive.

## Results so far
The project's scope is Walmart, so the Walmart rows are the headline (`--only walmart`).

| Held-out receipts | Model | Item recall | Item precision | Codes read exactly |
|---|---|---|---|---|
| 3 Walmart (19 items) | CORD v2, no fine-tuning | 5% | 10% | 0 |
| 3 Walmart (19 items) | Fine-tuned | **95%** | **90%** | 7 of 18 |
| All 6 (37 items) | CORD v2, no fine-tuning | 8% | 20% | 0 |
| All 6 (37 items) | Fine-tuned | 68% | 66% | 8 of 25 |

Fine-tuned = CORD format, 27 training receipts, 40 epochs, best at epoch 18. Only 3 Walmart receipts are held out, so treat the 95% as a rough number until the test set grows.

What we learned:
- **Keep CORD's output format** for now (`train.py --schema cord`, the default): one `menu` line per item, with the printed code after the name (`"TOMATO 057836021900"`). The API can split the code off with a regex.
- **Our own field tokens don't work yet** (`--schema ours`). With 27 receipts the model learned the format but not the reading: every receipt got the same date and it repeated one word to the length limit. Revisit with a few hundred receipts.
- It overfits fast. Validation loss is best around epoch 18 and then rises. More receipts matter more than more epochs.
- **Codes are the weak spot:** the item is found but its code is exact on only 7 of 18 Walmart items, usually off by a digit, two swapped digits or a dropped zero. Walmart doesn't print a real check digit, so a misread code isn't caught: it just becomes a different barcode. On the test receipts none of those matched a real product, but one could.
- Costco (out of scope) reads poorly: 1 of 4 items, with one Costco receipt to train on.

## Whole chain: photo → Donut → code → Open Food Facts
`chain_eval.py` takes `baseline.py`'s saved output through the API's own `parse_receipt_code` and Open Food Facts lookup (run it with the API's venv; answers are cached in `off_cache.json`). Not wired into `/receipts` yet.

```bash
python receipt_reader/baseline.py data/donut/test --model weights/receipt_reader --only walmart
../api/.venv/Scripts/python receipt_reader/chain_eval.py data/donut/test --only walmart -v
```

| 3 held-out Walmart receipts, 19 items | |
|---|---|
| Donut finds the line | 18 (95%) |
| Code read exactly | 7 (37%) |
| On Open Food Facts at all (true code), the ceiling | 7 (37%) |
| **Right product found, end to end** | **2 (11%)** |
| Wrong product found | 0 |

- **Open Food Facts coverage is the biggest limit.** The two public test receipts are 2017–2020 US Walmart, mostly non-food (pills, hardware, clothing), which OFF doesn't have. Both food items on our Walmart Canada receipt were found.
- **Misread codes lost 5 items that OFF has** (oatmeal, Kraft Singles, two Ocean Spray, ham). The LLM name-decoding fallback has to catch these, and more Walmart receipts should cut the misreads.
- **The app has to know the code format** (Walmart Canada vs US). CORD output has only item lines, not the header, so it must come from somewhere else (the user's region, or reading the header). `chain_eval.py` uses the file name for now (`FORMATS`).

## Next
1. **Label more Walmart receipts** (30 to 50, Walmart Canada especially) in `ground_truth.json` or [Label Studio](https://labelstud.io/) exported to `gt_parse`. Black out card numbers and the TC# first.
2. Retrain and compare on the same test receipts. Then measure on a bigger held-out set for the report (proposal: evaluation).
3. Run the model inside `POST /receipts`.

## Links
- Model: https://huggingface.co/naver-clova-ix/donut-base-finetuned-cord-v2
- Base: https://huggingface.co/naver-clova-ix/donut-base
- CORD v2: https://huggingface.co/datasets/naver-clova-ix/cord-v2
- Donut repo: https://github.com/clovaai/donut
