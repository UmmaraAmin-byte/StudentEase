#!/bin/sh
# Regenerates the frontend's API types. Run it after changing an endpoint.
set -eu
cd "$(dirname "$0")/../backend"
uv run python -c "import json; from app.main import app; print(json.dumps(app.openapi(), indent=1))" > ../frontend/openapi.json
cd ../frontend && npm run --silent api-types
