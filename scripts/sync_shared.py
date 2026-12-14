#!/usr/bin/env python3
"""Copy shared/ergoscan_api.py into every skill that has a scripts/ folder.

Each skill must work when copied alone, so it carries its own copy of the helper.
Edit shared/ergoscan_api.py, then run this script.
"""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "shared" / "ergoscan_api.py"

for scripts in sorted((ROOT / "skills").glob("*/scripts")):
    target = scripts / SOURCE.name
    if not target.exists() or target.read_bytes() != SOURCE.read_bytes():
        shutil.copyfile(SOURCE, target)
        print("updated", target.relative_to(ROOT))
