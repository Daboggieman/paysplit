"""Export the OpenAPI specification to a committed file (openapi.json).

The LIVE spec is always at /openapi.json on a running server (APIFlask
generates it from the same schemas that validate requests). This script
snapshots it into the repo so reviewers can read the contract without
running anything:

    python -m scripts.export_openapi
"""

import json
from pathlib import Path

from app import create_app


def main() -> None:
    app = create_app()
    spec = app.spec  # APIFlask builds the OpenAPI dict from routes + schemas
    out = Path(__file__).resolve().parent.parent / "openapi.json"
    out.write_text(json.dumps(spec, indent=2))
    print(f"wrote {out} ({len(spec.get('paths', {}))} paths)")


if __name__ == "__main__":
    main()
