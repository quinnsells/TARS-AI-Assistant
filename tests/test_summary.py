"""Rolling summary: folds old turns past a threshold, keeps a verbatim tail, feeds context."""

from __future__ import annotations

import tempfile

import pytest

from tars.core.context import assemble_context
from tars.core.store import Store
from tars.core.summary import KEEP_VERBATIM, SUMMARIZE_THRESHOLD, maybe_summarize
from tars.core.types import TurnRequest


class FakeSummaryLLM:
	def __init__(self) -> None:
		self.calls = 0

	async def complete(self, messages, *, temperature=0.2):
		self.calls += 1
		return f"SUMMARY v{self.calls}"


def _store() -> Store:
	tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
	return Store(tmp.name)


@pytest.mark.asyncio
async def test_no_fold_under_threshold():
	store = _store()
	for i in range(6):
		await store.add_message("s", "user", f"hi {i}")
	llm = FakeSummaryLLM()
	await maybe_summarize("s", store, llm)
	assert llm.calls == 0
	summary, through = await store.get_summary("s")
	assert summary is None and through == 0


@pytest.mark.asyncio
async def test_folds_over_threshold_keeps_tail():
	store = _store()
	n = SUMMARIZE_THRESHOLD + 5
	for i in range(n):
		await store.add_message("s", "user", f"msg {i}")
	llm = FakeSummaryLLM()
	await maybe_summarize("s", store, llm)

	assert llm.calls == 1
	summary, through = await store.get_summary("s")
	assert summary == "SUMMARY v1"
	assert through == n - KEEP_VERBATIM  # ids are 1..n; folded all but the last KEEP
	tail = await store.messages_after("s", through)
	assert len(tail) == KEEP_VERBATIM


@pytest.mark.asyncio
async def test_assemble_context_injects_summary_and_tail():
	store = _store()
	await store.add_message("s", "user", "ancient turn")  # id 1 -> folded
	await store.add_message("s", "assistant", "kept reply")  # id 2 -> verbatim
	await store.set_summary("s", "PRIOR-SUMMARY", 1)
	await store.add_message("s", "user", "new question")  # id 3 -> verbatim

	req = TurnRequest(session_id="s", modality="text", content="new question")
	msgs = await assemble_context(req, store)
	contents = [m["content"] for m in msgs]

	assert any("PRIOR-SUMMARY" in c for c in contents)
	assert "ancient turn" not in contents  # folded into summary, not verbatim
	assert "kept reply" in contents
	assert "new question" in contents
