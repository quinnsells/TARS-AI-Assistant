#!/usr/bin/env bash
# Start the oMLX OpenAI-compatible server. It discovers every model under --model-dir;
# clients pick one by model id (the subdirectory name, e.g. TARS_MODEL). Memory is capped
# to honor the project's 32 GB self-budget.
set -euo pipefail

PORT="${OMLX_PORT:-8000}"
MODEL_DIR="${OMLX_MODEL_DIR:-$HOME/.omlx/models}"

exec "$HOME/.local/bin/omlx" serve \
	--model-dir "$MODEL_DIR" \
	--max-model-memory 32GB \
	--host 127.0.0.1 \
	--port "$PORT"
