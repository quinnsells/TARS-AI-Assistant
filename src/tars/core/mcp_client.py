"""Bridge the agent core to MCP stdio servers.

Each connected server's tools are wrapped as `Tool`s and dropped into the registry, so the
turn loop treats MCP tools and local tools identically. Write-vs-read classification prefers
the MCP `readOnlyHint` annotation and falls back to a name heuristic, defaulting to *write*
(gated) when unsure — safer than running an unknown side effect unconfirmed.
"""

from __future__ import annotations

import contextlib
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .tools import Tool, ToolRegistry

_WRITE_PREFIXES = (
	"send",
	"create",
	"update",
	"delete",
	"modify",
	"write",
	"post",
	"remove",
	"set",
)


class MCPConnection:
	"""A live stdio connection to one MCP server."""

	def __init__(self, command: str, args: list[str]) -> None:
		self._params = StdioServerParameters(command=command, args=args)
		self._stack = contextlib.AsyncExitStack()
		self.session: ClientSession | None = None

	async def connect(self) -> MCPConnection:
		read, write = await self._stack.enter_async_context(stdio_client(self._params))
		self.session = await self._stack.enter_async_context(ClientSession(read, write))
		await self.session.initialize()
		return self

	async def close(self) -> None:
		await self._stack.aclose()

	async def register_into(self, registry: ToolRegistry) -> list[str]:
		assert self.session is not None, "connect() first"
		listing = await self.session.list_tools()
		names: list[str] = []
		for tool in listing.tools:
			registry.register(
				Tool(
					name=tool.name,
					description=tool.description or "",
					parameters=tool.inputSchema or {"type": "object", "properties": {}},
					writes=_is_write(tool),
					run=self._make_runner(tool.name),
				)
			)
			names.append(tool.name)
		return names

	def _make_runner(self, name: str):
		async def run(args: dict[str, Any]) -> str:
			assert self.session is not None
			result = await self.session.call_tool(name, args)
			parts = [c.text for c in result.content if getattr(c, "type", None) == "text"]
			text = "\n".join(parts)
			if result.isError:
				raise RuntimeError(text or "tool reported an error")
			return text

		return run


def _is_write(tool: Any) -> bool:
	annotations = getattr(tool, "annotations", None)
	read_only = getattr(annotations, "readOnlyHint", None) if annotations else None
	if read_only is not None:
		return not read_only
	name = tool.name.lower()
	return any(name.startswith(p) for p in _WRITE_PREFIXES)
