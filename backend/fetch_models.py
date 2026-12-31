"""Download the search model and check it. Run once: uv run python fetch_models.py"""

import hashlib
import sys
import urllib.request
from pathlib import Path

SOURCE = "https://huggingface.co/BAAI/bge-small-en-v1.5/resolve/main/"
FILES = {
    "onnx/model.onnx": "828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
}


def main() -> None:
    folder = Path(__file__).parent / "models"
    folder.mkdir(exist_ok=True)
    for name, expected in FILES.items():
        target = folder / Path(name).name
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
            continue
        with urllib.request.urlopen(SOURCE + name, timeout=120) as response:  # noqa: S310
            data = response.read()
        if hashlib.sha256(data).hexdigest() != expected:
            sys.exit(f"{name} is not the expected file, so it was not saved")
        target.write_bytes(data)
        print(f"Saved {target}")


if __name__ == "__main__":
    main()
