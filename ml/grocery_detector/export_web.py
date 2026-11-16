"""Export the grocery detector for the web app, which runs it on the phone with ONNX Runtime Web.

    python grocery_detector/export_web.py                     # pretrained COCO yolo11n (to try it)
    python grocery_detector/export_web.py --weights weights/grocery_detector/run/weights/best.pt

Writes web/public/models/grocery.onnx and grocery.labels.json (the class names, by index). Both
are gitignored like other weights, so share the .pt through the team Drive and export locally.
Restart `npm run dev` after exporting. The pretrained model knows apple, banana, orange, broccoli
and carrot; our trained one adds the classes in data.yaml. The web app and API only keep labels
listed in web/src/data/haulFoods.js and LABELS in api/app/services/haul.py.
"""

import argparse
import json
import shutil
from pathlib import Path

from ultralytics import YOLO

OUT_DIR = Path(__file__).resolve().parents[2] / "web" / "public" / "models"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--weights", default="yolo11n.pt", help="checkpoint to export")
    parser.add_argument("--imgsz", type=int, default=640, help="must match INPUT_SIZE in yolo.js")
    args = parser.parse_args()

    model = YOLO(args.weights)
    # Plain output ([1, 4 + classes, anchors]) and a fixed size, which is what web/src/lib/yolo.js
    # decodes. NMS runs in the browser.
    onnx_path = Path(model.export(format="onnx", imgsz=args.imgsz, dynamic=False, simplify=True))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy(onnx_path, OUT_DIR / "grocery.onnx")
    labels = [model.names[i] for i in range(len(model.names))]
    (OUT_DIR / "grocery.labels.json").write_text(json.dumps(labels), encoding="utf-8")
    print(f"Wrote {OUT_DIR / 'grocery.onnx'} ({len(labels)} classes)")


if __name__ == "__main__":
    main()
