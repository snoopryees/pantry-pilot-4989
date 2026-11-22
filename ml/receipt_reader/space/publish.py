"""Put the receipt reader on a Hugging Face Space (free CPU), so the deployed app can read receipts.

Log in once with a token that can write (huggingface.co → Settings → Access Tokens):
    hf auth login            (or set HF_TOKEN)

Then, from ml/ with its venv (pip install huggingface_hub if it's missing):
    python receipt_reader/space/publish.py --space you/pantry-receipt-reader \\
        --model-repo you/pantry-receipt-reader-weights --weights weights/receipt_reader_count

- --weights uploads that folder (model.safetensors, the processor files, task_prompt.txt) to
  --model-repo, a private model repo. Leave it out when the weights are already there.
- The Space is public, so the API can call it without a Hugging Face login, but it only reads
  receipts for callers that send its READER_TOKEN. The script makes one (or takes --reader-token),
  stores it as a Space secret and prints it: put it in the API's RECEIPT_READER_TOKEN.
- A private model repo needs a read-only token in the Space (--hf-read-token, a fine-grained token
  with read access to that repo). Don't use your write token for this.

Afterwards set RECEIPT_READER_URL=https://<owner>-<space-name>.hf.space on the API (Railway, or
api/.env), plus RECEIPT_READER_TOKEN. The Space takes a few minutes to build the first time.
"""

import argparse
import secrets
import shutil
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPACE_FILES = ["app.py", "Dockerfile", "requirements.txt", "README.md"]
READER = HERE.parent / "try_cord_v2.py"


def space_url(space: str) -> str:
    """'owner/Name_x' -> 'https://owner-name-x.hf.space', how Hugging Face names Space hosts."""
    owner, name = space.split("/")
    return f"https://{owner}-{name}".lower().replace("_", "-").replace(".", "-") + ".hf.space"


def build(folder: Path) -> None:
    for name in SPACE_FILES:
        shutil.copy2(HERE / name, folder / name)
    shutil.copy2(READER, folder / READER.name)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--space", required=True, help="owner/name of the Space")
    parser.add_argument("--model-repo", required=True, help="owner/name of the weights repo")
    parser.add_argument("--weights", type=Path, help="local weights folder to upload first")
    parser.add_argument("--reader-token", help="the Space's password (made up if left out)")
    parser.add_argument("--hf-read-token", help="read-only token, for a private weights repo")
    args = parser.parse_args()

    from huggingface_hub import HfApi

    api = HfApi()

    if args.weights:
        if not (args.weights / "model.safetensors").is_file():
            raise SystemExit(f"No model.safetensors in {args.weights}")
        api.create_repo(args.model_repo, repo_type="model", private=True, exist_ok=True)
        print(f"Uploading {args.weights} to {args.model_repo} (private)…")
        api.upload_folder(repo_id=args.model_repo, folder_path=args.weights, repo_type="model")

    api.create_repo(
        args.space, repo_type="space", space_sdk="docker", private=False, exist_ok=True
    )
    token = args.reader_token or secrets.token_urlsafe(32)
    api.add_space_secret(args.space, "READER_TOKEN", token)
    api.add_space_variable(args.space, "MODEL_REPO", args.model_repo)
    if args.hf_read_token:
        api.add_space_secret(args.space, "HF_TOKEN", args.hf_read_token)

    with tempfile.TemporaryDirectory() as tmp:
        build(Path(tmp))
        print(f"Uploading the Space to {args.space}…")
        api.upload_folder(repo_id=args.space, folder_path=tmp, repo_type="space")

    print("\nDone. Set these on the API (Railway → api → Variables, or api/.env):")
    print(f"  RECEIPT_READER_URL={space_url(args.space)}")
    print(f"  RECEIPT_READER_TOKEN={token}")
    if not args.hf_read_token:
        print("\nIf the weights repo is private, the Space can't download them yet: run again with")
        print("--hf-read-token <a read-only token for that repo>, or add HF_TOKEN in the Space.")


if __name__ == "__main__":
    main()
