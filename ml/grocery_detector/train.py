"""Fine-tune a YOLO detector for loose groceries (produce, store-weighed meat) in top-view haul photos.

    python grocery_detector/train.py --data grocery_detector/data.yaml --epochs 50

Start from a Roboflow Universe grocery dataset that has bounding boxes, then add our labelled haul
photos. The Grocery Store Dataset has no boxes, so it can only help with classification.
"""

import argparse

from ultralytics import YOLO


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="grocery_detector/data.yaml")
    parser.add_argument("--model", default="yolo11n.pt", help="pretrained checkpoint to start from")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--imgsz", type=int, default=640)
    args = parser.parse_args()

    model = YOLO(args.model)
    model.train(
        data=args.data,
        epochs=args.epochs,
        imgsz=args.imgsz,
        project="weights/grocery_detector",
        name="run",
    )
    metrics = model.val()
    print(f"mAP50-95: {metrics.box.map:.3f}  mAP50: {metrics.box.map50:.3f}")


if __name__ == "__main__":
    main()
