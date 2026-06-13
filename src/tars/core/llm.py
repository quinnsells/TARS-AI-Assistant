"""Async client for the oMLX OpenAI-compatible endpoint.

Streams chat completions as `Delta`s — prose content and tool-call fragments interleaved.
Tool-call arguments arrive in pieces across chunks, so `ToolCallAccumulator` stitches them
back together by index before the turn loop dispatches them.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx


@dataclass
class ToolCall:
	id: str
	name: str
	args: dict[str, Any]


@dataclass
class Delta:
	content: str | None = None
	tool_call: dict[str, Any] | None = None


class ToolCallAccumulator:
	"""Accumulate streamed tool-call fragments (keyed by their `index`)."""

	def __init__(self) -> None:
		self._by_index: dict[int, dict[str, str]] = {}

	def add(self, fragment: dict[str, Any]) -> None:
		idx = fragment.get("index", 0)
		slot = self._by_index.setdefault(idx, {"id": "", "name": "", "args": ""})
		if fragment.get("id"):
			slot["id"] = fragment["id"]
		fn = fragment.get("function") or {}
		if fn.get("name"):
			slot["name"] += fn["name"]
		if fn.get("arguments"):
			slot["args"] += fn["arguments"]

	def finalize(self) -> list[ToolCall]:
		calls: list[ToolCall] = []
		for idx in sorted(self._by_index):
			slot = self._by_index[idx]
			if not slot["name"]:
				continue
			raw = slot["args"].strip()
			try:
				args = json.loads(raw) if raw else {}
			except json.JSONDecodeError:
				args = {}
			calls.append(ToolCall(id=slot["id"] or f"call_{idx}", name=slot["name"], args=args))
		return calls


class LLMClient:
	def __init__(
		self,
		base_url: str,
		model: str,
		client: httpx.AsyncClient,
		api_key: str | None = None,
	) -> None:
		self._base_url = base_url.rstrip("/")
		self._model = model
		self._client = client
		self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

	async def complete(self, messages: list[dict[str, Any]], *, temperature: float = 0.2) -> str:
		"""Non-streaming convenience: collect a full completion as text (no tools)."""
		parts: list[str] = []
		async for delta in self.stream(messages, None, temperature=temperature):
			if delta.content:
				parts.append(delta.content)
		return "".join(parts).strip()

	async def stream(
		self,
		messages: list[dict[str, Any]],
		tools: list[dict[str, Any]] | None = None,
		*,
		temperature: float = 0.7,
	) -> AsyncIterator[Delta]:
		payload: dict[str, Any] = {
			"model": self._model,
			"messages": messages,
			"stream": True,
			"temperature": temperature,
		}
		if tools:
			payload["tools"] = tools
		url = f"{self._base_url}/chat/completions"
		async with self._client.stream(
			"POST", url, json=payload, headers=self._headers, timeout=None
		) as resp:
			resp.raise_for_status()
			async for line in resp.aiter_lines():
				if not line or not line.startswith("data:"):
					continue
				data = line[len("data:") :].strip()
				if data == "[DONE]":
					break
				chunk = json.loads(data)
				choices = chunk.get("choices") or []
				if not choices:
					continue
				delta = choices[0].get("delta") or {}
				for fragment in delta.get("tool_calls") or []:
					yield Delta(tool_call=fragment)
				if delta.get("content"):
					yield Delta(content=delta["content"])
