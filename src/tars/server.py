"""FastAPI adapter surface for the agent core.

`POST /turn`    -> Server-Sent Events stream of turn events.
`POST /confirm` -> resolve a pending write-action confirmation.

This is the text adapter's backend; the voice adapter will call `run_turn` directly in-process.
"""

from __future__ import annotations

import contextlib
import json
import sys
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings, load_settings
from .core.llm import LLMClient
from .core.mcp_client import MCPConnection
from .core.store import Store
from .core.tools import ToolRegistry
from .core.turn import ConfirmGate, run_turn
from .core.types import TurnRequest, error_event

_WEB_DIR = Path(__file__).parent / "web"

# Friendly labels + the surfaces each provider exposes, for the telemetry panel.
_PROVIDER_META = {
	"apple": {"label": "APPLE", "surfaces": "Calendar · Reminders · Contacts"},
	"google": {"label": "GOOGLE", "surfaces": "Gmail · Calendar"},
	"m365": {"label": "MICROSOFT 365", "surfaces": "Outlook Mail"},
	"toy": {"label": "TOY", "surfaces": "Demo tools"},
}


@dataclass
class AppContext:
	settings: Settings
	http: httpx.AsyncClient
	store: Store
	llm: LLMClient
	registry: ToolRegistry
	mcps: list[MCPConnection]
	gate: ConfirmGate
	providers: dict[str, list[str]] = field(default_factory=dict)  # connected provider -> tools
	started_at: float = 0.0
	_brain: dict = field(default_factory=dict)  # cached model-server reachability check


# Provider name -> module run as an MCP stdio server (`python -m <module>`).
_MCP_MODULES = {
	"apple": "tars.mcp.apple_server",
	"google": "tars.mcp.google_server",
	"m365": "tars.mcp.m365_server",
	"toy": "tars.mcp.toy_server",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
	settings = load_settings()
	http = httpx.AsyncClient()
	store = Store(settings.db_path)
	llm = LLMClient(settings.omlx_base_url, settings.model, http, settings.omlx_api_key)

	registry = ToolRegistry()
	mcps: list[MCPConnection] = []
	providers: dict[str, list[str]] = {}
	for name in settings.mcp_servers:
		module = _MCP_MODULES.get(name)
		if module is None:
			print(f"[mcp] unknown server {name!r}; skipping")
			continue
		conn = MCPConnection(command=sys.executable, args=["-m", module])
		try:
			await conn.connect()
			tool_names = await conn.register_into(registry)
			mcps.append(conn)
			providers[name] = tool_names
			print(f"[mcp] connected {name!r} ({module}) -> {tool_names}")
		except Exception as exc:  # one provider failing must not take down the core
			print(f"[mcp] failed to start {name!r}: {exc}")
			with contextlib.suppress(Exception):
				await conn.close()

	app.state.ctx = AppContext(
		settings=settings,
		http=http,
		store=store,
		llm=llm,
		registry=registry,
		mcps=mcps,
		gate=ConfirmGate(),
		providers=providers,
		started_at=time.time(),
	)
	try:
		yield
	finally:
		for conn in mcps:
			with contextlib.suppress(Exception):
				await conn.close()
		await http.aclose()
		store.close()


app = FastAPI(title="TARS core", lifespan=lifespan)


@app.post("/turn")
async def turn(request: Request) -> StreamingResponse:
	body = await request.json()
	req = TurnRequest(
		session_id=body["session_id"],
		modality=body.get("modality", "text"),
		content=body["content"],
		effort=body.get("effort", "deep"),
	)
	ctx: AppContext = app.state.ctx

	async def event_stream():
		try:
			async for event in run_turn(req, ctx.llm, ctx.registry, ctx.store, ctx.gate):
				yield f"data: {json.dumps(event)}\n\n"
		except Exception as exc:
			yield f"data: {json.dumps(error_event(str(exc)))}\n\n"

	return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.post("/confirm")
async def confirm(request: Request) -> JSONResponse:
	body = await request.json()
	ctx: AppContext = app.state.ctx
	confirm_id = body.get("id")
	approved = bool(body.get("approved", True))

	# No id is the common case: resolve the single in-flight confirm. Refuse if it's ambiguous.
	pending = ctx.gate.pending()
	if confirm_id is None and len(pending) > 1:
		return JSONResponse(
			{
				"resolved": False,
				"error": "multiple confirmations pending; specify an id",
				"pending": pending,
			},
			status_code=409,
		)

	resolved = ctx.gate.resolve(confirm_id, approved)
	return JSONResponse({"resolved": resolved})


@app.get("/health")
async def health() -> JSONResponse:
	return JSONResponse({"ok": True})


async def _brain_online(ctx: AppContext) -> bool:
	"""Is the MLX model server reachable? Cached ~5s so /status can be polled cheaply."""
	now = time.time()
	cached = ctx._brain
	if cached and now - cached.get("at", 0) < 5.0:
		return cached["online"]
	online = False
	try:
		headers = (
			{"Authorization": f"Bearer {ctx.settings.omlx_api_key}"}
			if ctx.settings.omlx_api_key
			else {}
		)
		resp = await ctx.http.get(
			f"{ctx.settings.omlx_base_url.rstrip('/')}/models", headers=headers, timeout=1.5
		)
		online = resp.status_code == 200
	except Exception:
		online = False
	ctx._brain = {"at": now, "online": online}
	return online


@app.get("/status")
async def status() -> JSONResponse:
	"""Telemetry for the command center + SketchyBar: brain, providers, tool counts."""
	ctx: AppContext = app.state.ctx
	online = await _brain_online(ctx)
	providers = []
	for name in ctx.settings.mcp_servers:
		meta = _PROVIDER_META.get(name, {"label": name.upper(), "surfaces": ""})
		tools = ctx.providers.get(name)
		providers.append(
			{
				"name": name,
				"label": meta["label"],
				"surfaces": meta["surfaces"],
				"connected": tools is not None,
				"tools": tools or [],
			}
		)
	return JSONResponse(
		{
			"brain": {"online": online, "model": ctx.settings.model},
			"providers": providers,
			"tool_count": len(ctx.registry.schemas()),
			"pending_confirms": ctx.gate.pending(),
			"uptime_s": int(time.time() - ctx.started_at),
		}
	)


@app.get("/")
async def index() -> FileResponse:
	return FileResponse(_WEB_DIR / "index.html")


# Static assets (style.css, app.js, fonts). Mounted last so it can't shadow the API routes.
app.mount("/static", StaticFiles(directory=str(_WEB_DIR)), name="static")
