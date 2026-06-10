# TARS

Local personal assistant — voice + text in front of one shared agent core. See `CLAUDE.md` for the
full architecture. This repo currently implements **Milestone 1 — the Brain**: the agent-core turn
loop (text path) wired through MCP to a toy tool server, with read-free / write-gated tool calling,
served by a local MLX model via [oMLX].

## Layout

```
src/tars/
  config.py          settings from env
  core/
    types.py         TurnRequest + SSE event constructors
    llm.py           async OpenAI-compatible streaming client (oMLX)
    tools.py         Tool, ToolRegistry, run_tool
    mcp_client.py    connects the core to MCP stdio servers
    context.py       prompt assembly (system + grounding + recent turns)
    store.py         SQLite store (messages / session_summary / memory)
    turn.py          the turn loop: stream tokens, dispatch tools, confirm-gate writes
  mcp/toy_server.py  toy MCP stdio server: get_time, list_events (read), send_message (write)
  server.py          FastAPI: POST /turn (SSE), POST /confirm
scripts/
  serve_model.sh     start the oMLX model server
  smoke_tool_call.py  measure tok/s + verify tool calling against oMLX
tests/               turn-loop + gating tests (no model required)
```

## Setup

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

## Run

1. **Serve the model** (downloads ~17 GB into `~/.omlx/models` on first run):

   ```sh
   ./scripts/serve_model.sh           # oMLX on :8000, capped at 32 GB
   ```

2. **Smoke-test the model** — tok/s + tool calling:

   ```sh
   python scripts/smoke_tool_call.py
   ```

3. **Run the agent core**:

   ```sh
   uvicorn tars.server:app --host 127.0.0.1 --port 8765
   ```

4. **Talk to it** (text path):

   ```sh
   curl -N -X POST localhost:8765/turn \
     -H 'content-type: application/json' \
     -d '{"session_id":"s1","modality":"text","content":"what time is it?"}'
   ```

   A write tool emits a `confirm_required` event; approve it:

   ```sh
   curl -X POST localhost:8765/confirm \
     -H 'content-type: application/json' \
     -d '{"id":"confirm-1","approved":true}'
   ```

## Test

```sh
pytest
```

[oMLX]: https://github.com/ — already installed on this machine at `~/.local/bin/omlx`.
