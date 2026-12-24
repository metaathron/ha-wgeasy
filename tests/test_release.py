"""Release packaging sanity checks."""

import json
import zipfile
from pathlib import Path

from scripts.build_zip import INTEGRATION, ROOT, build


def test_zip_layout(tmp_path):
    out = tmp_path / "wg_easy.zip"
    build(out)
    with zipfile.ZipFile(out) as archive:
        names = set(archive.namelist())
    assert "manifest.json" in names
    assert "__init__.py" in names
    assert not any(name.startswith("custom_components/") for name in names)


def test_hacs_json_matches_zip():
    hacs = json.loads((ROOT / "hacs.json").read_text("utf-8"))
    assert hacs["zip_release"] is True
    assert hacs["filename"] == "wg_easy.zip"


def test_manifest_has_required_keys():
    manifest = json.loads((INTEGRATION / "manifest.json").read_text("utf-8"))
    for key in ("domain", "name", "version", "documentation", "issue_tracker", "codeowners"):
        assert manifest[key]


def test_brand_icon_present():
    assert Path(INTEGRATION / "brand" / "icon.png").is_file()
