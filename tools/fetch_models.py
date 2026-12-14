"""Download the lungmask R231 weights into models/ (needed once, before building).

    uv run python tools/fetch_models.py

The app never downloads anything itself, so it also works on offline PCs.
"""

import hashlib
import urllib.request
from pathlib import Path

URL = "https://github.com/JoHof/lungmask/releases/download/v0.0/unet_r231-d5d2fc3d.pth"
TARGET = Path(__file__).resolve().parents[1] / "models" / "unet_r231-d5d2fc3d.pth"
HASH_PREFIX = "d5d2fc3d"  # the file name carries the start of its SHA-256


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    if TARGET.exists() and sha256(TARGET).startswith(HASH_PREFIX):
        print(f"Already present: {TARGET}")
        return
    TARGET.parent.mkdir(exist_ok=True)
    print(f"Downloading {URL}")
    tmp = TARGET.with_suffix(".part")
    urllib.request.urlretrieve(URL, tmp)
    if not sha256(tmp).startswith(HASH_PREFIX):
        tmp.unlink()
        raise SystemExit("Downloaded file has the wrong checksum; not saved.")
    tmp.replace(TARGET)
    print(f"Saved {TARGET}")


if __name__ == "__main__":
    main()
