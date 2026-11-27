"""Upload the synthetic photos (synthetic.py) to their own Roboflow project, all in the train split.

    python grocery_detector/upload_synthetic.py             # ml/data/sources/pantry-pilot-synthetic
    python grocery_detector/upload_synthetic.py data/synthetic/pantry-pilot-synthetic-part*.zip

They go to SYNTHETIC_PROJECT in the API key's workspace (the same key and workspace as
download_datasets.py; Roboflow makes the project if it isn't there), never to our own
pantry-pilot-groceries: mixed in there, Roboflow's split could put them in valid or test, and
haul_test would no longer be only real photos.

Then in Roboflow: pantry-pilot-synthetic -> Versions -> Generate, with no augmentations and no
resize ("fit" if you must, never "stretch", which would squash the photos), so that
download_datasets.py has a version to download. merge_datasets.py puts them in train only.
"""

import argparse
import sys
import tempfile
import zipfile
from pathlib import Path

from download_datasets import SYNTHETIC_PROJECT, api_key
from merge_datasets import IMAGE_EXTS, SOURCES_DIR

DEFAULT = SOURCES_DIR / SYNTHETIC_PROJECT


def find_dataset(path: Path) -> Path:
    """The folder holding data.yaml and train/ (the given one, or one level down)."""
    for folder in (path, *sorted(p for p in path.iterdir() if p.is_dir())):
        if (folder / "data.yaml").exists() and (folder / "train" / "images").is_dir():
            return folder
    sys.exit(f"No data.yaml and train/images in {path}: run `synthetic.py compose` first.")


def upload(dataset: Path) -> None:
    images = [p for p in (dataset / "train" / "images").iterdir() if p.suffix.lower() in IMAGE_EXTS]
    labels = list((dataset / "train" / "labels").glob("*.txt"))
    if not images:
        sys.exit(f"No photos in {dataset / 'train' / 'images'}.")
    print(f"Uploading {len(images)} photos ({len(labels)} label files) to {SYNTHETIC_PROJECT}...")

    # Check certificates against the Windows/macOS store (see download_datasets.py).
    try:
        import truststore

        truststore.inject_into_ssl()
    except ImportError:
        pass

    from roboflow import Roboflow

    key = api_key()

    def safe(err: BaseException) -> str:
        # The roboflow library puts the key in its request URLs, so errors would print it.
        return str(err).replace(key, "<ROBOFLOW_API_KEY>")

    try:
        workspace = Roboflow(api_key=key).workspace()
        workspace.upload_dataset(
            str(dataset),
            SYNTHETIC_PROJECT,
            num_workers=8,
            project_type="object-detection",
            batch_name="synthetic",
            split="train",
        )
    except Exception as err:  # noqa: BLE001  never let a traceback print the key
        sys.exit(f"Upload failed: {safe(err)}")
    print(
        f"\nDone. In Roboflow, open {SYNTHETIC_PROJECT} -> Versions -> Generate (no augmentations, "
        "no stretch resize), then run download_datasets.py and merge_datasets.py."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("paths", nargs="*", type=Path, default=[DEFAULT], help="folders or .zips")
    args = parser.parse_args()
    for path in args.paths:
        if not path.exists():
            sys.exit(f"{path} doesn't exist.")
    for path in args.paths:
        if path.suffix.lower() == ".zip":
            with tempfile.TemporaryDirectory() as tmp:
                with zipfile.ZipFile(path) as archive:
                    archive.extractall(tmp)
                upload(find_dataset(Path(tmp)))
        else:
            upload(find_dataset(path))


if __name__ == "__main__":
    main()
