"""A toy MCP stdio server to prove the real tool-calling plumbing end-to-end.

Two read-only tools (`get_time`, `list_events`) and one write tool (`send_message`). The write
tool's name triggers the core's write classification, so it gets confirm-gated. `readOnlyHint`
annotations are also set when this MCP version supports them, as the preferred signal.

Run standalone:  python -m tars.mcp.toy_server
"""

from __future__ import annotations

import datetime

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("tars-toy")

# Set readOnlyHint annotations when available (older mcp versions ignore the kwarg gracefully).
try:
	from mcp.types import ToolAnnotations

	_READ_ONLY = {"annotations": ToolAnnotations(readOnlyHint=True)}
	_WRITE = {"annotations": ToolAnnotations(readOnlyHint=False)}
except Exception:  # pragma: no cover - depends on installed mcp version
	_READ_ONLY = {}
	_WRITE = {}


@mcp.tool(description="Get the current local date and time.", **_READ_ONLY)
def get_time() -> str:
	return datetime.datetime.now().strftime("%A, %Y-%m-%d %H:%M:%S")


@mcp.tool(description="List the user's calendar events for today (demo data).", **_READ_ONLY)
def list_events() -> str:
	events = [
		"09:00  Standup",
		"13:30  Lunch with Sam",
		"16:00  1:1 with manager",
	]
	return "Today's events:\n" + "\n".join(events)


@mcp.tool(
	description="Send a message to a recipient. This performs a real action and must be confirmed.",
	**_WRITE,
)
def send_message(recipient: str, body: str) -> str:
	# Toy: pretend to send. A real adapter would hit Gmail here.
	return f"Message sent to {recipient}: {body!r}"


if __name__ == "__main__":
	mcp.run()  # stdio transport by default
