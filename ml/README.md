# ml/ — models we train

| Folder | Model | Used by |
|---|---|---|
| [receipt_reader/](receipt_reader/) | Donut (CORD v2) fine-tuned on our receipts | `POST /receipts` (ingestion) |
| [grocery_detector/](grocery_detector/) | YOLO fine-tuned on grocery boxes and our haul photos | Add loose items screen |
| *(stretch)* freshness classifier | fresh vs rotten produce | — |

## Setup (separate venv from `api/`)
```bash
cd ml
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt  # GPU: install torch from pytorch.org first
```

## Grocery detector in the web app
The Add loose items screen runs the detector on the phone (live boxes while you aim, then a still photo). Export it into `web/public/models/` (gitignored) with:
```bash
python grocery_detector/export_web.py                 # pretrained COCO yolo11n, to try it
python grocery_detector/export_web.py --weights weights/grocery_detector/run/weights/best.pt
```
Then restart `npm run dev`. Without an exported model the screen still takes photos but finds nothing. A new class needs a line in `LABELS` in `api/app/services/haul.py` and in `web/src/data/haulFoods.js` (a test checks they match), or it's ignored.

## Data and weights (not in git)
- `data/raw/`: original receipt and haul photos. Use names like `walmart_001.jpg` or `haul_001.jpg`.
- `data/labelled/`: Label Studio exports.
- `data/grocery/`: the YOLO dataset (images/ and labels/).
- `weights/`: trained checkpoints.

Both folders are gitignored. Share the files through the team Drive or Hugging Face Hub. **Before you share a receipt, crop or blur any card numbers or loyalty IDs on it.**

## Datasets
- CORD v2: https://huggingface.co/datasets/naver-clova-ix/cord-v2
- Roboflow Universe (search "grocery"): https://universe.roboflow.com/ (example: https://universe.roboflow.com/object-detection-using-yolov5-small-version/grocery-items-mbedj)
- Grocery Store Dataset (classification only): https://github.com/marcusklasson/GroceryStoreDataset
- Fresh vs rotten fruit: https://www.kaggle.com/datasets/sriramr/fruits-fresh-and-rotten-for-classification
