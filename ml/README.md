# ml/ — models we train

| Folder | Model | Used by |
|---|---|---|
| [receipt_reader/](receipt_reader/) | Donut (CORD v2) fine-tuned on our receipts | `POST /receipts` (ingestion) |
| [grocery_detector/](grocery_detector/) | YOLO26n fine-tuned on grocery boxes and our haul photos | Add loose items screen |
| *(stretch)* freshness classifier | fresh vs rotten produce | — |

## Setup (separate venv from `api/`)
```bash
cd ml
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt  # GPU: install torch from pytorch.org first
```

## Grocery detector (YOLO26)
The detector is **YOLO26n** (Ultralytics 8.4+). The app only reads YOLO26 models: it uses YOLO26's end-to-end output, which gives the final boxes directly, so the browser skips the NMS clean-up step. A YOLO11 or YOLOv8 model is refused by `export_web.py`, and the app won't load one.

### Train
1. Label haul photos with a box around every item (Roboflow or Label Studio), and export them in YOLO format into `data/grocery/` as `images/{train,val,test}` and `labels/{train,val,test}`.
2. Make `names:` in [grocery_detector/data.yaml](grocery_detector/data.yaml) match the dataset's class numbers.
3. Train (a GPU helps a lot; Google Colab's free T4 works):
   ```bash
   python grocery_detector/train.py --epochs 50
   ```
   It starts from the pretrained `yolo26n.pt` and saves the best model to `weights/grocery_detector/run/weights/best.pt`, with `results.png` and a confusion matrix next to it.

### Put it in the app
The Add loose items screen runs the detector on the phone (live boxes while you aim, then a still photo). Export it into `web/public/models/` (gitignored) with:
```bash
python grocery_detector/export_web.py                 # pretrained COCO yolo26n, to try it
python grocery_detector/export_web.py --weights weights/grocery_detector/run/weights/best.pt
```
Then restart `npm run dev`. Without an exported model the screen still takes photos but finds nothing. **After pulling the switch to YOLO26, run the export again:** an older YOLO11 `grocery.onnx` makes the screen say the detector isn't set up. A new class needs a line in `LABELS` in `api/app/services/haul.py` and in `web/src/data/haulFoods.js` (a test checks they match), or it's ignored.

The first run downloads `yolo26n.pt` from GitHub. If that fails with a certificate error (some campus or antivirus networks intercept HTTPS), download it on another network and put it in `ml/`.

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
