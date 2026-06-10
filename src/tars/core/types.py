"""The turn protocol and the SSE event vocabulary both adapters speak.

Events match the protocol in CLAUDE.md. Each constructor returns a plain dict so the
server can JSON-encode it straight into an SSE `data:` line.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

Modality = Literal["voice", "text"]
Effort = Literal["fast", "deep"]


@dataclass
class TurnRequest:
	session_id: str  # shared by voice + text -> one conversation
	modality: Modality
	content: str  # transcript or typed text
	effort: Effort = "fast"  # voice -> fast (snappy); text -> deep (can reason)


def token_event(text: str) -> dict[str, Any]:
	return {"type": "token", "text": text}


def tool_call_event(name: str, args: dict[str, Any]) -> dict[str, Any]:
	return {"type": "tool_call", "name": name, "args": args}


def tool_result_event(name: str, ok: bool) -> dict[str, Any]:
	return {"type": "tool_result", "name": name, "ok": ok}


def confirm_required_event(confirm_id: str, action: dict[str, Any]) -> dict[str, Any]:
	return {"type": "confirm_required", "id": confirm_id, "action": action}


def done_event(text: str) -> dict[str, Any]:
	return {"type": "done", "text": text}


def error_event(message: str) -> dict[str, Any]:
	return {"type": "error", "message": message}
