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
- **Codes are the weak spot:** the item is found but its code is exact on only 7 of 18 Walmart items, usually off by a digit or a dropped zero. The code is what Open Food Facts looks up, so this is the next thing to improve (more Walmart receipts; a misread code fails the check digit in `parse_receipt_code` rather than finding the wrong product).
- Costco (out of scope) reads poorly: 1 of 4 items, with one Costco receipt to train on.

## Next
1. **Label more Walmart receipts** (30 to 50, Walmart Canada especially) in `ground_truth.json` or [Label Studio](https://labelstud.io/) exported to `gt_parse`. Black out card numbers and the TC# first.
2. Retrain and compare on the same test receipts. Then measure on a bigger held-out set for the report (proposal: evaluation).
3. Run the model inside `POST /receipts`.

## Links
- Model: https://huggingface.co/naver-clova-ix/donut-base-finetuned-cord-v2
- Base: https://huggingface.co/naver-clova-ix/donut-base
- CORD v2: https://huggingface.co/datasets/naver-clova-ix/cord-v2
- Donut repo: https://github.com/clovaai/donut
