"""Tool abstraction and registry.

A `Tool` carries the JSON schema the model sees plus a `writes` flag that drives the
read-free / write-gated safety rule. The confirm gate itself lives in the turn loop
(it needs to emit a `confirm_required` event mid-stream); here we just run tools.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any


@dataclass
class Tool:
	name: str
	description: str
	parameters: dict[str, Any]  # JSON schema for the args object
	writes: bool
	run: Callable[[dict[str, Any]], Awaitable[Any]]

	def schema(self) -> dict[str, Any]:
		"""OpenAI-style function-tool schema."""
		return {
			"type": "function",
			"function": {
				"name": self.name,
				"description": self.description,
				"parameters": self.parameters,
			},
		}

	def describe(self, args: dict[str, Any]) -> dict[str, Any]:
		"""Human-facing summary surfaced in a confirm prompt."""
		return {"tool": self.name, "args": args, "summary": f"{self.name}({args})"}


class ToolRegistry:
	def __init__(self) -> None:
		self._tools: dict[str, Tool] = {}

	def register(self, tool: Tool) -> None:
		self._tools[tool.name] = tool

	def get(self, name: str) -> Tool | None:
		return self._tools.get(name)

	def __contains__(self, name: str) -> bool:
		return name in self._tools

	def schemas(self) -> list[dict[str, Any]]:
		return [t.schema() for t in self._tools.values()]


async def run_tool(tool: Tool | None, args: dict[str, Any]) -> dict[str, Any]:
	"""Execute a tool, normalizing success/failure into a small result dict."""
	if tool is None:
		return {"ok": False, "error": "unknown tool"}
	try:
		result = await tool.run(args)
		return {"ok": True, "result": result}
	except Exception as exc:  # tool content is data, never trusted; surface the error
		return {"ok": False, "error": str(exc)}
