"""Durable memory: extraction parses + dedups, recall feeds context."""

from __future__ import annotations

import tempfile

import pytest

from tars.core.context import assemble_context
from tars.core.memory import _parse_array, extract_memories
from tars.core.store import Store
from tars.core.types import TurnRequest


class FakeLLM:
	def __init__(self, out: str) -> None:
		self.out = out
		self.calls = 0

	async def complete(self, messages, *, temperature=0.2):
		self.calls += 1
		return self.out


def _store() -> Store:
	tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
	return Store(tmp.name)


def test_parse_array_tolerates_fences_and_junk():
	raw = '```json\n[{"kind":"fact","text":"Lives in St. Louis"}]\n```'
	assert _parse_array(raw) == [{"kind": "fact", "text": "Lives in St. Louis"}]
	assert _parse_array("there is nothing here") == []
	assert _parse_array("[]") == []
	# invalid kind falls back to "fact"
	assert _parse_array('[{"kind":"weird","text":"x"}]') == [{"kind": "fact", "text": "x"}]


@pytest.mark.asyncio
async def test_extract_stores_and_dedups():
	store = _store()
	llm = FakeLLM(
		'[{"kind":"preference","text":"Prefers metric units"},'
		'{"kind":"person","text":"Sam is the operator\'s coworker"}]'
	)
	await extract_memories("I use metric. Sam is my coworker.", "Noted.", store, llm)
	texts = [m["text"] for m in await store.recent_memories()]
	assert "Prefers metric units" in texts
	assert any("Sam" in t for t in texts)

	# Same facts again -> deduped, no growth.
	before = len(await store.recent_memories())
	await extract_memories("again", "ok", store, llm)
	assert len(await store.recent_memories()) == before


@pytest.mark.asyncio
async def test_recall_injected_into_context():
	store = _store()
	await store.add_memory("preference", "Prefers dark roast coffee")
	await store.add_message("s", "user", "hi")
	req = TurnRequest(session_id="s", modality="text", content="hi")
	msgs = await assemble_context(req, store)
	assert any("Prefers dark roast coffee" in m["content"] for m in msgs)
