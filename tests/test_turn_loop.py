"""Turn-loop behavior with a fake LLM and a fake read tool (no model server needed)."""

from __future__ import annotations

import tempfile
from collections.abc import AsyncIterator

import pytest

from tars.core.llm import Delta
from tars.core.store import Store
from tars.core.tools import Tool, ToolRegistry
from tars.core.turn import ConfirmGate, run_turn
from tars.core.types import TurnRequest


class FakeLLM:
	"""Replays scripted completions; each call consumes one scripted turn (a list of Deltas)."""

	def __init__(self, scripted: list[list[Delta]]) -> None:
		self._scripted = list(scripted)

	async def stream(self, messages, tools=None, **kwargs) -> AsyncIterator[Delta]:
		turn = self._scripted.pop(0)
		for delta in turn:
			yield delta


def _store() -> Store:
	tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
	return Store(tmp.name)


def _tool_call_delta(index, call_id, name, arguments) -> Delta:
	return Delta(
		tool_call={
			"index": index,
			"id": call_id,
			"function": {"name": name, "arguments": arguments},
		}
	)


async def _drain(gen) -> list[dict]:
	return [event async for event in gen]


@pytest.mark.asyncio
async def test_plain_prose_turn():
	llm = FakeLLM([[Delta(content="Hello"), Delta(content=" there.")]])
	registry = ToolRegistry()
	store = _store()
	req = TurnRequest(session_id="s", modality="text", content="hi")

	events = await _drain(run_turn(req, llm, registry, store, ConfirmGate()))

	tokens = "".join(e["text"] for e in events if e["type"] == "token")
	done = [e for e in events if e["type"] == "done"]
	assert tokens == "Hello there."
	assert done and done[0]["text"] == "Hello there."
	# Both user and assistant turns are persisted.
	assert len(await store.recent_messages("s")) == 2


@pytest.mark.asyncio
async def test_read_tool_runs_without_confirm():
	calls = {"n": 0}

	async def run(args):
		calls["n"] += 1
		return "12:00"

	registry = ToolRegistry()
	registry.register(
		Tool(name="get_time", description="time", parameters={}, writes=False, run=run)
	)

	llm = FakeLLM(
		[
			[_tool_call_delta(0, "c1", "get_time", "{}")],
			[Delta(content="It is noon.")],
		]
	)
	req = TurnRequest(session_id="s", modality="text", content="time?")
	events = await _drain(run_turn(req, llm, registry, _store(), ConfirmGate()))

	types = [e["type"] for e in events]
	assert "tool_call" in types
	assert any(e["type"] == "tool_result" and e["ok"] for e in events)
	assert "confirm_required" not in types  # read tools run free
	assert calls["n"] == 1
	assert events[-1]["type"] == "done" and events[-1]["text"] == "It is noon."
