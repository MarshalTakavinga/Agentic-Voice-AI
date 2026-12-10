"""Write docs/openapi.json from the running app definition."""

import json
from pathlib import Path

from copilot.config import Settings
from copilot.main import create_app

ROOT = Path(__file__).resolve().parent.parent

if __name__ == "__main__":
    spec = create_app(Settings(env="test", log_level="WARNING")).openapi()
    out = ROOT / "docs" / "openapi.json"
    out.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out}")
