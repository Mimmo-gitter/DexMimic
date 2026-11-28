"""Export FastAPI's OpenAPI 3.1 schema to docs/openapi.yaml."""

from pathlib import Path

import yaml

from app.main import app


def export_openapi() -> Path:
    repo_root = Path(__file__).resolve().parents[2]
    output_path = repo_root / "docs" / "openapi.yaml"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    schema = app.openapi()
    with output_path.open("w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump(schema, f, sort_keys=False, allow_unicode=True)

    print(f"[export_openapi] Wrote OpenAPI {schema.get('openapi')} spec to {output_path}")
    return output_path


if __name__ == "__main__":
    export_openapi()
