"""Durable cross-session memory — what TARS learns about the operator over time.

Two halves:
- recall: pull stored facts into each turn's context (currently all recent facts; semantic KNN
  via sqlite-vec is the upgrade path once the corpus is large).
- extract: after a turn responds, a cheap LLM pass asks "anything durable worth keeping?" and
  writes new facts. Runs fire-and-forget so it never adds to perceived latency.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .llm import LLMClient
from .store import Store

RECALL_LIMIT = 40
_VALID_KINDS = {"preference", "fact", "person", "routine"}

_EXTRACT_SYSTEM = """\
You extract DURABLE, long-term facts about the operator that are worth remembering in future
conversations: stable preferences, people who matter (name + relationship), routines, and
persistent personal facts. Do NOT extract transient details, one-off task content, questions,
or anything that won't still matter next week.

Return a STRICT JSON array of objects: {"kind": "preference"|"fact"|"person"|"routine",
"text": "<concise third-person fact, e.g. 'Prefers metric units'>"}. Write nothing else.
If there is nothing durable to remember, return exactly [].\
"""


async def recall(store: Store) -> list[dict[str, Any]]:
	return await store.recent_memories(limit=RECALL_LIMIT)


def format_for_context(memories: list[dict[str, Any]]) -> str | None:
	if not memories:
		return None
	lines = [f"- ({m['kind']}) {m['text']}" for m in memories]
	return "What you know about the operator (long-term memory):\n" + "\n".join(lines)


def _parse_array(raw: str) -> list[dict[str, Any]]:
	"""Pull the first JSON array out of a model response (tolerating code fences / prose)."""
	if not raw:
		return []
	m = re.search(r"\[.*\]", raw, re.DOTALL)
	if not m:
		return []
	try:
		data = json.loads(m.group(0))
	except json.JSONDecodeError:
		return []
	out = []
	if isinstance(data, list):
		for item in data:
			if isinstance(item, dict) and item.get("text"):
				kind = item.get("kind", "fact")
				kind = kind if kind in _VALID_KINDS else "fact"
				out.append({"kind": kind, "text": str(item["text"]).strip()})
	return out


async def extract_memories(
	user_text: str, assistant_text: str, store: Store, llm: LLMClient
) -> None:
	"""Fire-and-forget: store any new durable facts from this exchange. Swallows its own errors."""
	try:
		existing = await store.recent_memories(limit=200)
		seen = {m["text"].lower() for m in existing}
		existing_block = "\n".join(f"- {m['text']}" for m in existing) or "(none yet)"
		user = (
			f"Exchange:\nOperator: {user_text}\nTARS: {assistant_text}\n\n"
			f"Existing memories (do not duplicate these):\n{existing_block}\n\n"
			"New durable facts (JSON array):"
		)
		raw = await llm.complete(
			[
				{"role": "system", "content": _EXTRACT_SYSTEM},
				{"role": "user", "content": user},
			],
			temperature=0.1,
		)
		for item in _parse_array(raw):
			text = item["text"]
			if text and text.lower() not in seen:
				seen.add(text.lower())
				await store.add_memory(item["kind"], text)
	except Exception as exc:  # never let memory extraction break a turn
		print(f"[memory] extraction skipped: {exc}")
