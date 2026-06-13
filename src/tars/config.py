"""Environment-driven settings. Loaded once at startup."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# oMLX stores its server API key here; we reuse it when OMLX_API_KEY is unset so the core
# works out of the box on this machine without copying the secret into the repo.
_OMLX_SETTINGS = Path.home() / ".omlx" / "settings.json"


@dataclass(frozen=True)
class Settings:
	omlx_base_url: str
	omlx_api_key: str | None
	model: str
	db_path: str
	host: str
	port: int
	mcp_servers: tuple[str, ...]  # which provider MCP servers to spawn (apple, google, m365, toy)
	operator_name: str | None
	operator_email: str | None


def _omlx_api_key_from_settings() -> str | None:
	try:
		data = json.loads(_OMLX_SETTINGS.read_text())
		return (data.get("auth") or {}).get("api_key") or None
	except Exception:
		return None


def load_settings() -> Settings:
	load_dotenv()
	api_key = os.environ.get("OMLX_API_KEY") or _omlx_api_key_from_settings()
	return Settings(
		omlx_base_url=os.environ.get("OMLX_BASE_URL", "http://127.0.0.1:8000/v1"),
		omlx_api_key=api_key,
		model=os.environ.get("TARS_MODEL", "Qwen3-30B-A3B-Instruct-2507-4bit"),
		db_path=os.environ.get("TARS_DB_PATH", "tars.db"),
		host=os.environ.get("TARS_HOST", "127.0.0.1"),
		port=int(os.environ.get("TARS_PORT", "8765")),
		mcp_servers=_parse_servers(os.environ.get("TARS_MCP_SERVERS", "apple")),
		operator_name=os.environ.get("TARS_OPERATOR_NAME") or None,
		operator_email=os.environ.get("TARS_OPERATOR_EMAIL") or None,
	)


def _parse_servers(raw: str) -> tuple[str, ...]:
	return tuple(name.strip() for name in raw.split(",") if name.strip())
