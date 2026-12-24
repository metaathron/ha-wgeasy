"""Build wg_easy.zip for the release (contents of the integration folder at the zip root)."""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INTEGRATION = ROOT / "custom_components" / "wg_easy"


def build(output: Path) -> None:
    version = json.loads((INTEGRATION / "manifest.json").read_text("utf-8"))["version"]
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(INTEGRATION.rglob("*")):
            if path.is_dir() or "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            archive.write(path, path.relative_to(INTEGRATION).as_posix())
    print(f"Built {output} (manifest version {version})")


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "wg_easy.zip"))
