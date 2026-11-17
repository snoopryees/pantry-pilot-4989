"""Download the Roboflow Universe grocery datasets we train the detector on.

    python grocery_detector/download_datasets.py           # skips ones already downloaded
    python grocery_detector/download_datasets.py --force   # download them all again

Needs a free Roboflow API key (roboflow.com -> Settings -> API Keys), in ml/.env as
ROBOFLOW_API_KEY=... (gitignored) or set in the terminal. Each dataset's latest version lands in
ml/data/sources/<project>/ in YOLO format (gitignored). Then run merge_datasets.py.

To add a dataset, add its workspace and project from the Universe URL
(universe.roboflow.com/<workspace>/<project>) to DATASETS, and check its licence on that page.
"""

import argparse
import os
import sys
from pathlib import Path

ML_DIR = Path(__file__).resolve().parents[1]
SOURCES_DIR = ML_DIR / "data" / "sources"

# (workspace, project) from each Universe URL. All CC BY 4.0: credit them (ml/README.md).
# Not used: aysegul-ceren-koc/grocery-a8xeb is shelf photos of packaged goods (jam, coffee, canned
# corn and beans), which come in through receipts and would confuse fresh corn and beans.
DATASETS = [
    ("buatppb", "vegetables-detection-ryup0"),
    ("wei-tq4ff", "grocery-detection-vud86"),
    ("kanjana-saijan-mk4jj", "produce-compilation"),
    ("gnu-e7cmw", "vegetables-eyyop"),
    ("college-h0vyq", "vegetables-8p9jz"),
]

# Roboflow's YOLOv8 export: train/, valid/, test/ (each images/ + labels/) and a data.yaml.
# YOLO26 reads the same layout.
EXPORT_FORMAT = "yolov8"


def api_key() -> str:
    key = os.environ.get("ROBOFLOW_API_KEY", "")
    env_file = ML_DIR / ".env"
    if not key and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "ROBOFLOW_API_KEY":
                key = value.strip().strip('"').strip("'")
    if not key:
        sys.exit(
            "No Roboflow API key. Get one at roboflow.com -> Settings -> API Keys, then put\n"
            "ROBOFLOW_API_KEY=your-key in ml/.env (it's gitignored)."
        )
    return key


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="download again even if present")
    args = parser.parse_args()

    # Check certificates against the Windows/macOS store instead of Python's own list, so this
    # works behind antivirus HTTPS scanning (e.g. AVG Web Shield) that the OS already trusts.
    try:
        import truststore

        truststore.inject_into_ssl()
    except ImportError:
        pass

    from roboflow import Roboflow  # imported here so --help works without the package

    key = api_key()

    def safe(err: BaseException) -> str:
        # The roboflow library puts the key in its request URLs, so errors would print it.
        return str(err).replace(key, "<ROBOFLOW_API_KEY>")

    try:
        rf = Roboflow(api_key=key)
    except Exception as err:  # noqa: BLE001  never let a traceback print the key
        sys.exit(f"Couldn't sign in to Roboflow: {safe(err)}")

    failed = []
    for workspace, project_id in DATASETS:
        dest = SOURCES_DIR / project_id
        if (dest / "data.yaml").exists() and not args.force:
            print(f"✓ {project_id}: already downloaded (use --force to refresh)")
            continue
        try:
            project = rf.workspace(workspace).project(project_id)
            latest = max(project.versions(), key=lambda v: int(v.version))
            print(f"↓ {project_id}: version {latest.version}")
            latest.download(EXPORT_FORMAT, location=str(dest), overwrite=True)
        except Exception as err:  # noqa: BLE001  one bad dataset shouldn't stop the rest
            print(f"✗ {project_id}: {safe(err)}")
            failed.append(project_id)

    if failed:
        sys.exit(f"Couldn't download: {', '.join(failed)}")
    print("\nDone. Next: python grocery_detector/merge_datasets.py --inspect")


if __name__ == "__main__":
    main()
