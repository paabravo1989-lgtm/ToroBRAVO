from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
DIST.mkdir(parents=True, exist_ok=True)

for filename in ("index.html", "styles.css", "app.js"):
    shutil.copy2(ROOT / filename, DIST / filename)

api_base_url = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
config = "window.TORO_BRAVO_CONFIG = " + json.dumps({"apiBaseUrl": api_base_url}) + ";\n"
(DIST / "config.js").write_text(config, encoding="utf-8")
print("Static dashboard built in", DIST)
