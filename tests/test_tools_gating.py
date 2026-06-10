"""Write-tool confirm gating: the loop must pause on a write and honor approve/deny."""

from __future__ import annotations

import asyncio
import tempfile

import pytest

from tars.core.llm import Delta
from tars.core.store import Store
from tars.core.tools import Tool, ToolRegistry
from tars.core.turn import ConfirmGate, run_turn
from tars.core.types import TurnRequest


class FakeLLM:
	def __init__(self, scripted):
		self._scripted = list(scripted)

	async def stream(self, messages, tools=None, **kwargs):
		turn = self._scripted.pop(0)
		for delta in turn:
			yield delta


def _store() -> Store:
	tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
	return Store(tmp.name)


def _write_call() -> Delta:
	return Delta(
		tool_call={
			"index": 0,
			"id": "c1",
			"function": {"name": "send_message", "arguments": '{"recipient":"sam","body":"hi"}'},
		}
	)


def _registry(ran: dict) -> ToolRegistry:
	async def run(args):
		ran["called"] = True
		return "sent"

	registry = ToolRegistry()
	registry.register(
		Tool(name="send_message", description="send", parameters={}, writes=True, run=run)
	)
	return registry


async def _run_until_confirm(events_out, gen):
	"""Drive the generator until it yields confirm_required, collecting events so far."""
	async for event in gen:
		events_out.append(event)
		if event["type"] == "confirm_required":
			return event["id"]
	return None


@pytest.mark.asyncio
async def test_write_tool_approved():
	ran = {}
	registry = _registry(ran)
	gate = ConfirmGate()
	llm = FakeLLM([[_write_call()], [Delta(content="Done.")]])
	req = TurnRequest(session_id="s", modality="text", content="message sam")

	gen = run_turn(req, llm, registry, _store(), gate)

	# Consume in a task so we can resolve the confirm mid-stream.
	collected: list[dict] = []

	async def consume():
		async for event in gen:
			collected.append(event)

	task = asyncio.create_task(consume())
	# Wait for the confirm to be registered, then approve it.
	for _ in range(100):
		await asyncio.sleep(0)
		confirm_events = [e for e in collected if e["type"] == "confirm_required"]
		if confirm_events:
			assert gate.resolve(confirm_events[0]["id"], True)
			break
	await task

	types = [e["type"] for e in collected]
	assert "confirm_required" in types
	assert ran.get("called") is True
	assert any(e["type"] == "tool_result" and e["ok"] for e in collected)
	assert collected[-1]["type"] == "done" and collected[-1]["text"] == "Done."


@pytest.mark.asyncio
async def test_write_tool_approved_without_id():
	"""The common case: a single in-flight confirm resolves with no id."""
	ran = {}
	registry = _registry(ran)
	gate = ConfirmGate()
	llm = FakeLLM([[_write_call()], [Delta(content="Done.")]])
	req = TurnRequest(session_id="s", modality="text", content="message sam")

	collected: list[dict] = []

	async def consume():
		async for event in run_turn(req, llm, registry, _store(), gate):
			collected.append(event)

	task = asyncio.create_task(consume())
	for _ in range(100):
		await asyncio.sleep(0)
		if any(e["type"] == "confirm_required" for e in collected):
			assert gate.resolve(None, True)  # no id -> resolves the lone pending confirm
			break
	await task

	assert ran.get("called") is True
	assert collected[-1]["type"] == "done" and collected[-1]["text"] == "Done."


@pytest.mark.asyncio
async def test_resolve_without_id_requires_exactly_one():
	"""No-id resolve works only when exactly one confirm is pending."""
	gate = ConfirmGate()
	assert gate.resolve(None, True) is False  # zero pending -> nothing to resolve

	id1, fut1 = gate.open()
	id2, fut2 = gate.open()
	assert sorted(gate.pending()) == sorted([id1, id2])
	assert gate.resolve(None, True) is False  # ambiguous: >1 pending

	assert gate.resolve(id1, True) is True  # explicit id disambiguates
	assert fut1.result() is True
	assert gate.pending() == [id2]

	assert gate.resolve(None, False) is True  # now exactly one -> no id needed
	assert fut2.result() is False


@pytest.mark.asyncio
async def test_write_tool_declined():
	ran = {}
	registry = _registry(ran)
	gate = ConfirmGate()
	llm = FakeLLM([[_write_call()], [Delta(content="Okay, cancelled.")]])
	req = TurnRequest(session_id="s", modality="text", content="message sam")

	collected: list[dict] = []

	async def consume():
		async for event in run_turn(req, llm, registry, _store(), gate):
			collected.append(event)

	task = asyncio.create_task(consume())
	for _ in range(100):
		await asyncio.sleep(0)
		confirm_events = [e for e in collected if e["type"] == "confirm_required"]
		if confirm_events:
			assert gate.resolve(confirm_events[0]["id"], False)
			break
	await task

	assert ran.get("called") is None  # declined -> tool never ran
	assert any(e["type"] == "tool_result" and not e["ok"] for e in collected)
	assert collected[-1]["type"] == "done"
