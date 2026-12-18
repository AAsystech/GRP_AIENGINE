"""Export the FastAPI OpenAPI contract as a stable JSON artifact."""

import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from grp_app.main import app  # noqa: E402 -- repository root must be added first

output = root / "contracts" / "openapi.json"
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"Wrote {output.relative_to(root)}")
