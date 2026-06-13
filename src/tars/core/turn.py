"""The turn loop — one user turn, possibly several LLM hops for tools.

This is the text path (Milestone 1): it streams events out as an async generator. The voice
streaming pipeline (sentence chunker -> TTS) wraps this later; the loop's shape is unchanged.

Tool gating lives here because emitting `confirm_required` is part of the event stream: a write
tool yields a confirm event, then awaits a future that `POST /confirm` resolves out-of-band.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from .context import assemble_context
from .llm import LLMClient, ToolCall, ToolCallAccumulator
from .memory import extract_memories
from .store import Store
from .summary import maybe_summarize
from .tools import ToolRegistry, run_tool
from .types import (
	TurnRequest,
	confirm_required_event,
	done_event,
	token_event,
	tool_call_event,
	tool_result_event,
)

# Holds references to fire-and-forget summary tasks so they aren't garbage-collected mid-run.
_bg_tasks: set[asyncio.Task] = set()


class ConfirmGate:
	"""Pending write-action confirmations, keyed by id. Resolved by the adapter."""

	def __init__(self) -> None:
		self._pending: dict[str, asyncio.Future[bool]] = {}
		self._counter = 0

	def open(self) -> tuple[str, asyncio.Future[bool]]:
		self._counter += 1
		confirm_id = f"confirm-{self._counter}"
		fut: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
		self._pending[confirm_id] = fut
		return confirm_id, fut

	def resolve(self, confirm_id: str | None, approved: bool) -> bool:
		"""Resolve a pending confirmation.

		With `confirm_id=None`, resolves the single in-flight confirmation (the common case);
		returns False if zero or more than one are pending — disambiguate with an explicit id.
		"""
		if confirm_id is None:
			if len(self._pending) != 1:
				return False
			confirm_id = next(iter(self._pending))
		fut = self._pending.pop(confirm_id, None)
		if fut is not None and not fut.done():
			fut.set_result(approved)
			return True
		return False

	def pending(self) -> list[str]:
		return list(self._pending)


def _tool_message(call: ToolCall, result: dict[str, Any]) -> dict[str, Any]:
	if result["ok"]:
		content = str(result["result"])
	elif result.get("status") == "declined_by_user":
		content = "The user declined this action."
	else:
		content = f"Error: {result.get('error', 'unknown error')}"
	return {"role": "tool", "tool_call_id": call.id, "content": content}


async def run_turn(
	req: TurnRequest,
	llm: LLMClient,
	registry: ToolRegistry,
	store: Store,
	gate: ConfirmGate,
) -> AsyncIterator[dict[str, Any]]:
	await store.add_message(req.session_id, "user", req.content, req.modality)
	messages = await assemble_context(req, store)
	tools = registry.schemas() or None

	# Low temperature: this is a fact-grounded assistant, not a creative writer. Higher temps
	# make a local model fabricate (invented emails, fake senders). Deep stays tightest.
	temperature = 0.5 if req.effort == "fast" else 0.3

	final_text = ""
	while True:
		acc = ToolCallAccumulator()
		assistant_text = ""
		async for delta in llm.stream(messages, tools, temperature=temperature):
			if delta.tool_call is not None:
				acc.add(delta.tool_call)
				continue
			if delta.content:
				assistant_text += delta.content
				yield token_event(delta.content)

		calls = acc.finalize()
		if not calls:
			final_text = assistant_text
			break

		# Record the assistant's tool-call turn so the model sees its own request next hop.
		messages.append(
			{
				"role": "assistant",
				"content": assistant_text or None,
				"tool_calls": [
					{
						"id": c.id,
						"type": "function",
						"function": {"name": c.name, "arguments": json.dumps(c.args)},
					}
					for c in calls
				],
			}
		)

		for call in calls:
			yield tool_call_event(call.name, call.args)
			tool = registry.get(call.name)

			if tool is not None and tool.writes:
				confirm_id, fut = gate.open()
				yield confirm_required_event(confirm_id, tool.describe(call.args))
				approved = await fut
				if not approved:
					result = {"ok": False, "status": "declined_by_user"}
					yield tool_result_event(call.name, False)
					messages.append(_tool_message(call, result))
					continue

			result = await run_tool(tool, call.args)
			yield tool_result_event(call.name, result["ok"])
			messages.append(_tool_message(call, result))

	final_text = final_text.strip()
	await store.add_message(req.session_id, "assistant", final_text, req.modality)

	# Fire-and-forget background passes: fold old turns into the rolling summary, and extract any
	# durable facts about the operator. Detached so they never delay the response or hold the SSE
	# connection open; the set keeps references until they finish.
	for coro in (
		maybe_summarize(req.session_id, store, llm),
		extract_memories(req.content, final_text, store, llm),
	):
		task = asyncio.create_task(coro)
		_bg_tasks.add(task)
		task.add_done_callback(_bg_tasks.discard)

	yield done_event(final_text)
