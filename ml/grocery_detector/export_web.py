"""Export the grocery detector for the web app, which runs it on the phone with ONNX Runtime Web.

    python grocery_detector/export_web.py                     # pretrained COCO yolo26n (to try it)
    python grocery_detector/export_web.py --weights weights/grocery_detector/run/weights/best.pt

Writes web/public/models/grocery.onnx and grocery.labels.json (the class names, by index). Both
are committed so the deployed site serves them: to ship a retrained model, use
`npm run update:detector -- <best.pt>` from the repo root, which runs this, checks the classes and
stages the two files. Restart `npm run dev` after exporting. The pretrained model knows apple, banana, orange, broccoli
and carrot; our trained one adds the classes in data.yaml. The web app and API only keep labels
listed in web/src/data/haulFoods.js and LABELS in api/app/services/haul.py.

Only YOLO26 models work: the app reads YOLO26's end-to-end output, [1, 300, 6] (x1, y1, x2, y2,
score, class for each final box), which needs no NMS in the browser. Older models (YOLO11, YOLOv8)
can't produce it, so this script refuses them.
"""

import argparse
import json
import shutil
from pathlib import Path

import onnx
from ultralytics import YOLO

OUT_DIR = Path(__file__).resolve().parents[2] / "web" / "public" / "models"
END_TO_END_FIELDS = 6  # x1, y1, x2, y2, score, class: must match FIELDS in web/src/lib/yolo.js


def output_shape(onnx_path: Path) -> list[int]:
    output = onnx.load(str(onnx_path)).graph.output[0]
    return [d.dim_value for d in output.type.tensor_type.shape.dim]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--weights", default="yolo26n.pt", help="YOLO26 checkpoint to export")
    parser.add_argument("--imgsz", type=int, default=640, help="must match INPUT_SIZE in yolo.js")
    args = parser.parse_args()

    model = YOLO(args.weights)
    # nms=False asks YOLO26 for its end-to-end head ([1, 300, 6]). Leaving it out gives the raw
    # [1, 4 + classes, 8400] output instead, which the app doesn't read. A fixed size keeps the
    # model simple for the browser.
    onnx_path = Path(
        model.export(format="onnx", imgsz=args.imgsz, dynamic=False, simplify=True, nms=False)
    )

    shape = output_shape(onnx_path)
    if len(shape) != 3 or shape[2] != END_TO_END_FIELDS:
        raise SystemExit(
            f"{args.weights} exported with output {shape}, not YOLO26's end-to-end [1, 300, 6]. "
            "Train from a YOLO26 checkpoint (yolo26n.pt) and export that instead."
        )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy(onnx_path, OUT_DIR / "grocery.onnx")
    labels = [model.names[i] for i in range(len(model.names))]
    (OUT_DIR / "grocery.labels.json").write_text(json.dumps(labels), encoding="utf-8")
    print(f"Wrote {OUT_DIR / 'grocery.onnx'} ({len(labels)} classes, output {shape})")


if __name__ == "__main__":
    main()
