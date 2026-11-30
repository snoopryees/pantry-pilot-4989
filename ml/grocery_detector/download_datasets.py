"""Download the Roboflow datasets we train the detector on: the Universe grocery sets and our own
labelled haul photos.

    python grocery_detector/download_datasets.py             # gets new versions, skips the rest
    python grocery_detector/download_datasets.py --force     # download them all again
    python grocery_detector/download_datasets.py --versions  # print the latest versions as JSON

Needs a Roboflow API key in ml/.env as ROBOFLOW_API_KEY=... (gitignored) or set in the terminal.
Any key gets the Universe datasets. Our own project, OWN_PROJECT, is private and is found through
the key's workspace, so only the team workspace's key (Roboflow -> that workspace -> Settings ->
API Keys) gets our photos. It's optional: with another key, or before the project has a version,
it's skipped with a warning (and merge_datasets.py stops unless --allow-no-haul). Each dataset
lands in ml/data/sources/<project>/ in YOLO format (gitignored): the version DATASETS pins, else
the latest. Then run merge_datasets.py.

Our own photos only download once they're in a version: in Roboflow, add the checked photos to
the dataset, then Versions -> Generate (no augmentations; resize "fit", never "stretch").
Photos in the version's Test split are held out of training (see merge_datasets.py). The
synthetic photos (grocery_detector/synthetic.py, uploaded with upload_synthetic.py) are another
project in the same workspace, downloaded when it's there.

To add a Universe dataset, add its workspace and project from the URL
(universe.roboflow.com/<workspace>/<project>) to DATASETS, and check its licence on that page.
Look at its version settings there too: pin the newest version without greyscale or other
preprocessing that changes how the photos look.
"""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

import yaml

ML_DIR = Path(__file__).resolve().parents[1]
SOURCES_DIR = ML_DIR / "data" / "sources"

# (workspace, project, version) from each Universe URL; version None takes the latest. All CC BY
# 4.0: credit them (ml/README.md).
# Not used: aysegul-ceren-koc/grocery-a8xeb is shelf photos of packaged goods (jam, coffee, canned
# corn and beans), which come in through receipts and would confuse fresh corn and beans; and
# kanjana-saijan-mk4jj/produce-compilation is frames of one promo video (robot grippers over a
# conveyor belt), with little variety and neighbouring frames in train and val.
DATASETS = [
    # v8 is the last version in colour: v9 and v10 turn every photo greyscale, and it's the only
    # source of lettuce, corn, spinach, mushroom, turnip, okra, peas and grapes.
    ("buatppb", "vegetables-detection-ryup0", 8),
    ("wei-tq4ff", "grocery-detection-vud86", None),
    ("gnu-e7cmw", "vegetables-eyyop", None),
    ("college-h0vyq", "vegetables-8p9jz", None),
    # Meat packs photographed from above, our only meat_tray photos. v8 has no augmentation.
    ("bondi-labs", "supermarket_meat_phase1", 8),
]

# The team's own project: haul photos we labelled, and the ones the app shares (ROBOFLOW_PROJECT
# in api/.env uploads to the same project). None as the workspace = the API key's own workspace.
OWN_PROJECT = "pantry-pilot-groceries"
SYNTHETIC_PROJECT = "pantry-pilot-synthetic"
# Our projects are used when the key can see a version of them: a failure is only a warning, so
# training still works from the Universe datasets alone.
OPTIONAL = {OWN_PROJECT, SYNTHETIC_PROJECT}
ALL = [*DATASETS, (None, OWN_PROJECT, None), (None, SYNTHETIC_PROJECT, None)]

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


def downloaded_version(dest: Path) -> int | None:
    """The version already in dest (Roboflow writes it into data.yaml), or None."""
    try:
        info = yaml.safe_load((dest / "data.yaml").read_text(encoding="utf-8"))
        return int(info["roboflow"]["version"])
    except (OSError, KeyError, TypeError, ValueError):
        return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="download again even if up to date")
    parser.add_argument(
        "--versions", action="store_true", help="print {project: latest version} as JSON only"
    )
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

    def latest(workspace: str | None, project_id: str, pinned: int | None = None):
        """The pinned version of a project, else its latest."""
        try:
            project = rf.workspace(workspace).project(project_id)
        except Exception as err:  # noqa: BLE001
            if workspace is None:
                raise RuntimeError(
                    "not in this API key's workspace. Use the key of the workspace that has it "
                    "(Roboflow -> that workspace -> Settings -> API Keys)"
                ) from err
            raise
        if pinned:
            return project.version(pinned)
        versions = project.versions()
        if not versions:
            raise RuntimeError("no versions yet. In Roboflow: Versions -> Generate")
        return max(versions, key=lambda v: int(v.version))

    def report_failure(project_id: str, err: BaseException) -> None:
        if project_id in OPTIONAL:
            print(f"Skipped {project_id} (optional): {safe(err)}", file=sys.stderr)
        else:
            print(f"FAILED {project_id}: {safe(err)}", file=sys.stderr)

    if args.versions:
        found = {}
        for workspace, project_id, pinned in ALL:
            try:
                found[project_id] = int(latest(workspace, project_id, pinned).version)
            except Exception as err:  # noqa: BLE001
                report_failure(project_id, err)
                found[project_id] = None
        print(json.dumps(found))  # last line of output: the notebook reads it
        return

    failed = []
    for workspace, project_id, pinned in ALL:
        dest = SOURCES_DIR / project_id
        try:
            version = latest(workspace, project_id, pinned)
            if downloaded_version(dest) == int(version.version) and not args.force:
                print(f"OK {project_id}: version {version.version} already downloaded")
                continue
            print(f"Downloading {project_id}: version {version.version}")
            # Start clean: unzipping over the old version would keep photos it no longer has,
            # and a photo moved from train to test would end up in both.
            shutil.rmtree(dest, ignore_errors=True)
            version.download(EXPORT_FORMAT, location=str(dest), overwrite=True)
        except Exception as err:  # noqa: BLE001  one bad dataset shouldn't stop the rest
            report_failure(project_id, err)
            if project_id not in OPTIONAL:
                failed.append(project_id)

    if failed:
        sys.exit(f"Couldn't download: {', '.join(failed)}")
    print("\nDone. Next: python grocery_detector/merge_datasets.py --inspect")


if __name__ == "__main__":
    main()
