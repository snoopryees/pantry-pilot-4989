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
1. **Download the Roboflow datasets.** Put the API key of the team's Roboflow workspace (the one with `pantry-pilot-groceries`: that workspace → Settings → API Keys) in `ml/.env` as `ROBOFLOW_API_KEY=...` (gitignored), then:
   ```bash
   python grocery_detector/download_datasets.py
   ```
   Each dataset in its `DATASETS` list, plus our own project (`OWN_PROJECT`) and the synthetic photos (`pantry-pilot-synthetic`, when it's there), lands in `data/sources/<project>/`: the version `DATASETS` pins, else the latest. Pins keep out versions that change how photos look: `vegetables-detection-ryup0` is pinned to version 8 because versions 9 and 10 are greyscale. Run it again after a dataset gets a new version: it downloads only what changed. Our own project and the synthetic photos are optional: a key from a personal workspace, or our project before it has a generated version, gets the Universe datasets and a warning, and then the merge stops unless you pass `--allow-no-haul` (below).
   Optionally add COCO's everyday photos of banana, apple, orange, broccoli and carrot (kitchens and tables, closer to a haul photo than store shelves) with [coco_subset.py](grocery_detector/coco_subset.py). It downloads only the photos it picks into `data/sources/coco-food/`, skipping photos with prepared food or bowls (they hold produce COCO doesn't label, which would teach the model it's background) and capping each class at 1500 photos:
   ```bash
   python grocery_detector/coco_subset.py --dry-run   # counts only
   python grocery_detector/coco_subset.py             # ~3,800 photos
   ```
2. **Add our own haul photos** (they matter most) to the Roboflow project `pantry-pilot-groceries`. Photos the app shares land there too (`ROBOFLOW_PROJECT` in `api/.env`), in the "Pantry Pilot app" batch.
   - Box every food that's one of our classes, using the exact names in `data.yaml` (`banana`, `meat_tray`…): one box per bunch for bananas and grapes, per piece for other produce, per tray for meat. Leave packaged goods unboxed (they come in through receipts).
   - Put about a quarter of the photos in the **Test** split. `merge_datasets.py` holds those out of training as `haul_test`, the only test set that looks like what the app sees.
   - Then **Versions → Generate**, with no augmentations (Ultralytics adds its own) and resize set to "fit", never "stretch". Only photos in a version are downloaded.
   - Optionally add **synthetic photos**: [synthetic.py](grocery_detector/synthetic.py) cuts produce out of the downloaded photos (train splits only, on plain backgrounds) and lays it on drawn tables, worktops, placemats and tea towels, seen from above, with shadows and camera noise, and with exact boxes. They go to their own project, `pantry-pilot-synthetic`, and only ever into train, so every test score stays on real photos:
     ```bash
     python grocery_detector/synthetic.py cutouts            # then delete bad PNGs in data/synthetic/cutouts/ (see review_*.jpg)
     python grocery_detector/synthetic.py compose --count 1000
     python grocery_detector/upload_synthetic.py             # then Versions → Generate in pantry-pilot-synthetic
     ```
     Photos of your own empty table or counter in `data/synthetic/backgrounds/` make the scenes closer to the app's. Don't cut items out of haul photos that are in the Test split, or `haul_test` would score the model on items it trained on. Check that they help: train once with and once without, and compare `haul_test`.
3. **Merge them into one dataset.** Every source numbers its classes differently, so [merge_datasets.py](grocery_detector/merge_datasets.py) renames them onto `names:` in [grocery_detector/data.yaml](grocery_detector/data.yaml), turns polygons into boxes, drops duplicate photos (also the same photo in two sources) and keeps each source's own train/valid/test split. Roboflow splits before it augments, so its 2–3 augmented copies of a photo stay in one split; splitting them one by one would put near-copies in train and val and inflate the val score. Sources without split folders (COCO, our own exports) are split 70/20/10, and the synthetic photos go to train only:
   ```bash
   python grocery_detector/merge_datasets.py --inspect   # see every source's classes first
   python grocery_detector/merge_datasets.py             # writes data/grocery/
   ```
   Our project's Test photos go to `data/grocery/images/haul_test/` instead, with `data/grocery/haul_test.yaml` to score any model on them (`yolo val model=<best.pt> data=data/grocery/haul_test.yaml`); a copy of one in another dataset is dropped so it can't leak into training.
   Photos with a class it doesn't recognise are skipped (training on them without that box would teach the model the food is background), and so are photos of foods in `SKIP` (foods we don't learn that look like ones we do: gourds, beans, soybeans, coriander). For each class `--inspect` lists, add the suggested name to `names:` in data.yaml, or the source name to `SYNONYMS` (another name for a class we have), `SKIP` (a food we don't learn) or `DROP` (not food, e.g. packaged goods: their boxes go and the photo stays as a "no food here" example) in the script. `SOURCE_CLASSES` fixes a class one source uses differently: `vegetables-eyyop`'s "pepper" is a long green chilli (`chili_pepper`, not `bell_pepper`), and `vegetables-8p9jz`'s "orange" is green sweet limes, so those photos are skipped. Without our own project (`pantry-pilot-groceries`) the merge stops, because the model would never see a photo like the app's; `--allow-no-haul` builds anyway. A new class in data.yaml also needs a line in `LABELS` (`api/app/services/haul.py`) and `web/src/data/haulFoods.js`, or the app ignores it.
4. Train. On a laptop CPU this takes days, so use a GPU: **[grocery_detector/train_colab.ipynb](grocery_detector/train_colab.ipynb)** runs steps 1–4 on Google Colab's free T4 (upload it at colab.research.google.com → File → Upload notebook) and saves the dataset and checkpoints to your Google Drive. Its `USE_COCO` switch adds the COCO photos, `START_FROM` picks a fresh start (the default, after the dataset changes) or `"previous"` to carry on from your newest `best.pt` on Drive (let a run finish all its epochs before exporting it: the last 10 are where it sharpens), and cell 9 compares the new model with the one it started from, on our held-out haul photos and on the test split. The saved dataset on Drive is rebuilt by itself when a Roboflow dataset gets a new version. It needs two Colab secrets: `ROBOFLOW_API_KEY` and a read-only `GITHUB_TOKEN` (the repo is private). When the key can't see a version of `pantry-pilot-groceries`, it trains without our own photos, and cell 9 scores on the test split only. On a machine with its own GPU:
   ```bash
   python grocery_detector/train.py --epochs 50
   ```
   It starts from the pretrained `yolo26n.pt` and saves the best model to `weights/grocery_detector/run/weights/best.pt`, with `results.png` and a confusion matrix next to it.

### Put it in the app
The Add loose items screen runs the detector on the phone (live boxes while you aim, then a still photo). The exported model is **committed** (`web/public/models/grocery.onnx` and `grocery.labels.json`), so the deployed site serves it. To ship a newly trained one, from the repo root:
```bash
npm run update:detector -- "path/to/best.pt"
git commit -m "feat(ml): update the grocery detector (mAP50 0.80 -> 0.84)"
git push
```
It keeps a copy of the .pt in `ml/weights/grocery_detector/best.pt` (gitignored: share the .pt on the Drive), exports it with `export_web.py`, checks every class is one the app knows, and stages the two files. Railway rebuilds the web service on push, and installed apps pick the new model up on their next open. To try it locally first, restart `npm run dev` before committing.

`export_web.py` on its own still works (`python grocery_detector/export_web.py` exports the pretrained COCO yolo26n, to try it), but it doesn't check or stage anything. Without an exported model the screen still takes photos but finds nothing. An older YOLO11 `grocery.onnx` still works (the browser removes duplicate boxes for it), but export YOLO26 for the trained model. A new class needs a line in `LABELS` in `api/app/services/haul.py` and in `web/src/data/haulFoods.js` (a test checks they match), or it's ignored.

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
- Grocery detector training sets, all [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) (credit them wherever the model is shown). Downloaded by `grocery_detector/download_datasets.py`:
  - [Vegetables Detection](https://universe.roboflow.com/buatppb/vegetables-detection-ryup0) (version 8, the last in colour) by buatppb
  - [Grocery Detection](https://universe.roboflow.com/wei-tq4ff/grocery-detection-vud86) (version 1) by wei
  - [Vegetables](https://universe.roboflow.com/gnu-e7cmw/vegetables-eyyop) (version 5) by gnu
  - [Vegetables](https://universe.roboflow.com/college-h0vyq/vegetables-8p9jz) (version 3) by college
  - [Supermarket_Meat_Phase1](https://universe.roboflow.com/bondi-labs/supermarket_meat_phase1) (version 8) by Bondi Labs: meat packs from above, for `meat_tray`
  - Not used: [Grocery](https://universe.roboflow.com/aysegul-ceren-koc/grocery-a8xeb) is shelf photos of packaged goods (jam, coffee, canned corn and beans), which come in through receipts and would blur fresh corn and beans. [Produce Compilation](https://universe.roboflow.com/kanjana-saijan-mk4jj/produce-compilation) is frames of one promo video (robot grippers over a conveyor belt): little variety, and neighbouring frames end up in train and val.

  - Optional: [COCO 2017](https://cocodataset.org/) photos with our 5 COCO food classes, picked by `grocery_detector/coco_subset.py`. Annotations are CC BY 4.0; each photo keeps its own Flickr licence (some non-commercial), counted in `data/sources/coco-food/LICENCES.txt`.

  - Synthetic: `pantry-pilot-synthetic`, made by `grocery_detector/synthetic.py` from cutouts of the CC BY 4.0 sets above (credit them for it too). Train only.

  Packaged goods (branded milk, juice, eggs) lose their boxes. Photos of soybeans (12k tiny boxes would swamp every other class), beans, figs, gourds, coriander and sapodilla (no FoodKeeper data) are skipped. `merge_datasets.py --inspect` prints the boxes and photos per class; thin ones to top up with our own photos include `strawberry`, `pumpkin` and `meat_tray` (only Bondi Labs' meat packs).
- Grocery Store Dataset (classification only): https://github.com/marcusklasson/GroceryStoreDataset
- Fresh vs rotten fruit: https://www.kaggle.com/datasets/sriramr/fruits-fresh-and-rotten-for-classification
