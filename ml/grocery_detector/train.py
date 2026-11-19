"""Fine-tune YOLO26 to find loose groceries (produce, store-weighed meat) in top-view haul photos.

    python grocery_detector/train.py --epochs 50

Start from a Roboflow Universe grocery dataset that has bounding boxes, then add our labelled haul
photos. The Grocery Store Dataset has no boxes, so it can only help with classification. The best
checkpoint lands in ml/weights/grocery_detector/run/weights/best.pt; put it in the app with
export_web.py.
"""

import argparse
import os
from pathlib import Path

from ultralytics import YOLO

ML_DIR = Path(__file__).resolve().parents[1]


def main() -> None:
    # Ultralytics reads the dataset `path` in data.yaml relative to the current folder, so always
    # work from ml/, wherever the script was started.
    os.chdir(ML_DIR)
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="grocery_detector/data.yaml")
    # YOLO26 only: export_web.py and the web app read YOLO26's end-to-end output.
    parser.add_argument("--model", default="yolo26n.pt", help="pretrained checkpoint to start from")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--imgsz", type=int, default=640)
    # 16 fits a 16 GB Colab T4; use 8 on a 4 GB laptop GPU, or -1 to let Ultralytics pick.
    parser.add_argument("--batch", type=int, default=16)
    args = parser.parse_args()

    model = YOLO(args.model)
    model.train(
        data=args.data,
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        # Absolute on purpose: Ultralytics 8.4 nests a relative project under runs/detect/, which
        # misses the ml/weights folder (a Drive symlink on Colab).
        project=str(ML_DIR / "weights" / "grocery_detector"),
        name="run",
    )
    print(f"Saved to {model.trainer.save_dir}")
    # Keep the validation plots in the run folder too, not in Ultralytics' default runs/ folder.
    metrics = model.val(project=str(model.trainer.save_dir), name="val", exist_ok=True)
    print(f"mAP50-95: {metrics.box.map:.3f}  mAP50: {metrics.box.map50:.3f}")


if __name__ == "__main__":
    main()
