"""Write the haul photos people checked in the app out as a YOLO dataset, for training the grocery
detector on real photos alongside the Roboflow sets.

    cd api
    python -m app.export_training                       # -> ml/data/feedback/
    python -m app.export_training --out ../ml/data/x    # somewhere else

It writes images/<id>.jpg and labels/<id>.txt (one "class cx cy w h" line per box, 0-1 of the
photo), numbering the classes like ml/grocery_detector/data.yaml, plus a data.yaml naming them. A
photo with no boxes gets an empty label file: YOLO trains on it as a photo with no food in it.
The folder is a YOLO dataset as Roboflow imports it, so it can also be uploaded to the team's
Roboflow project to check the boxes there (Roboflow skips photos it already has, including ones
the API sent itself when ROBOFLOW_API_KEY is set). Photos already exported are skipped, so it can
be run again after more photos come in. Reads the team database (DATABASE_URL in api/.env). The
photos stay out of git like all ml/ data.

Once the folder is uploaded to Roboflow and you've checked the photos are there, free the space
they take in the database (the boxes are kept):

    python -m app.export_training --forget-sent
"""

import argparse
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from app.db import SessionLocal, TrainingPhotoRow
from app.services.yolo_labels import class_ids, dataset_yaml, yolo_lines

__all__ = ["class_ids", "dataset_yaml", "export", "forget_sent", "yolo_lines"]

DEFAULT_OUT = Path(__file__).resolve().parents[2] / "ml" / "data" / "feedback"


def export(out: Path, ids: dict[str, int], session) -> tuple[int, int, set[str]]:
    """Returns (photos written, photos skipped because they were already there, missing labels)."""
    (out / "images").mkdir(parents=True, exist_ok=True)
    (out / "labels").mkdir(parents=True, exist_ok=True)
    (out / "data.yaml").write_text(dataset_yaml(ids), encoding="utf-8")
    written = skipped = 0
    missing: set[str] = set()
    rows = select(TrainingPhotoRow).where(TrainingPhotoRow.image.is_not(None))
    for row in session.scalars(rows.order_by(TrainingPhotoRow.created_at)):
        image = out / "images" / f"{row.id}.jpg"
        if image.exists():
            skipped += 1
            continue
        lines, unknown = yolo_lines(row.labels, ids)
        missing |= unknown
        image.write_bytes(row.image)
        (out / "labels" / f"{row.id}.txt").write_text(
            "".join(f"{line}\n" for line in lines), encoding="utf-8"
        )
        written += 1
    return written, skipped, missing


def forget_sent(out: Path, session) -> int:
    """Drop the photo (not its boxes) of every row exported to `out`, after that folder was
    uploaded to Roboflow. Returns how many were dropped."""
    exported = {p.stem for p in (out / "images").glob("*.jpg")}
    if not exported:
        return 0
    rows = session.scalars(
        select(TrainingPhotoRow).where(
            TrainingPhotoRow.id.in_(exported), TrainingPhotoRow.image.is_not(None)
        )
    ).all()
    now = datetime.now(UTC)
    for row in rows:
        row.image, row.sent_at = None, now
    session.commit()
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--forget-sent",
        action="store_true",
        help="after uploading the folder to Roboflow: drop those photos from the database",
    )
    args = parser.parse_args()
    if args.forget_sent:
        with SessionLocal() as session:
            dropped = forget_sent(args.out, session)
        print(f"Dropped {dropped} photos from the database; their boxes are kept.")
        return
    with SessionLocal() as session:
        written, skipped, missing = export(args.out, class_ids(), session)
    print(f"Wrote {written} photos to {args.out} ({skipped} already there).")
    if missing:
        print(f"Left out boxes for labels data.yaml doesn't have: {', '.join(sorted(missing))}")


if __name__ == "__main__":
    main()
